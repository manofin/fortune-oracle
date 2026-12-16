"""Verified browser isolation, bounded unauthenticated work, and HTTP contracts."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from random import Random
import secrets
import sys

import pytest
from werkzeug.exceptions import TooManyRequests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
from harujido_web import create_app
from harujido_web.rate_limit import FixedWindowLimiter


@pytest.fixture
def limited_app(tmp_path):
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(tmp_path / "web.sqlite3"), "COOKIE_SECURE": False,
                      "RATE_LIMIT_REQUESTS": 2, "RATE_LIMIT_INGRESS_REQUESTS": 100})
    now = [0.0]
    for name in ("harujido_rate_limiter", "harujido_ingress_limiter"):
        app.extensions[name]._clock = lambda: now[0]
    app.extensions["test_clock"] = now
    return app


def test_sessions_behind_one_proxy_do_not_share_browser_budget(limited_app):
    first, second = limited_app.test_client(), limited_app.test_client()
    assert first.get("/api/session").status_code == 200
    assert second.get("/api/session").status_code == 200
    for _ in range(2):
        assert first.get("/api/session").status_code == 200
    blocked = first.get("/api/session")
    assert blocked.status_code == 429 and blocked.json["error"] == "rate_limited"
    assert blocked.headers["Retry-After"] == "60"
    assert blocked.headers["Cache-Control"] == "no-store"
    for _ in range(2):
        assert second.get("/api/session").status_code == 200
    assert second.get("/api/session").status_code == 429


def test_forged_cookies_and_forwarded_headers_do_not_create_new_budgets(limited_app):
    client = limited_app.test_client()
    for index, expected in enumerate((401, 401, 429)):
        client.set_cookie("harujido_session", secrets.token_hex(32))
        response = client.get("/api/chart", headers={"X-Forwarded-For": f"198.51.100.{index + 1}"})
        assert response.status_code == expected
    assert response.json["computed"] is False


def test_deleted_cookie_cannot_keep_a_verified_session_budget(limited_app):
    client = limited_app.test_client()
    assert client.get("/api/session").status_code == 200
    cookie = client.get_cookie("harujido_session").value
    limited_app.extensions["harujido_store"].delete(cookie)
    assert client.get("/api/chart").status_code == 401
    assert client.get("/api/chart").status_code == 429


def test_untrusted_forwarding_cannot_split_one_verified_session(limited_app):
    client = limited_app.test_client()
    assert client.get("/api/session").status_code == 200
    for index, expected in enumerate((200, 200, 429)):
        response = client.get("/api/session", headers={"X-Forwarded-For": f"192.0.2.{index + 1}"})
        assert response.status_code == expected


def test_retry_after_and_reset_follow_original_window(limited_app):
    client = limited_app.test_client()
    assert client.get("/api/session").status_code == 200
    for _ in range(2):
        assert client.get("/api/session").status_code == 200
    limited_app.extensions["test_clock"][0] = 59.5
    assert client.get("/api/session").headers["Retry-After"] == "1"
    limited_app.extensions["test_clock"][0] = 60.0
    assert client.get("/api/session").status_code == 200


def test_transport_ceiling_stops_database_lookups_before_access(limited_app, monkeypatch):
    ingress = limited_app.extensions["harujido_ingress_limiter"]
    ingress.requests = 3
    store = limited_app.extensions["harujido_store"]
    original_find, lookups = store.find, []
    def counted_find(value):
        lookups.append(True)
        return original_find(value)
    monkeypatch.setattr(store, "find", counted_find)
    client = limited_app.test_client()
    for _ in range(8):
        client.set_cookie("harujido_session", secrets.token_hex(32))
        response = client.get("/api/chart")
    assert response.status_code == 429
    assert len(lookups) == 3


def test_limiter_retains_no_raw_session_cookie(limited_app):
    client = limited_app.test_client()
    client.get("/api/session")
    cookie = client.get_cookie("harujido_session").value
    client.get("/api/session")
    keys = limited_app.extensions["harujido_rate_limiter"]._buckets
    assert ("session", limited_app.extensions["harujido_store"].key(cookie)) in keys
    assert all(cookie not in str(key) for key in keys)


def test_capacity_does_not_evict_live_budgets_and_expiry_frees_space():
    now = [0.0]
    limiter = FixedWindowLimiter(requests=2, capacity=1, clock=lambda: now[0])
    assert limiter.consume("first").error is None
    assert limiter.consume("second").error == "busy"
    assert limiter.consume("first").error is None
    assert limiter.consume("first").error == "rate_limited"
    now[0] = 60.0
    assert limiter.consume("second").error is None


def test_parallel_calls_cannot_exceed_one_budget():
    limiter = FixedWindowLimiter(requests=7, clock=lambda: 0.0)
    with ThreadPoolExecutor(max_workers=16) as pool:
        decisions = list(pool.map(lambda _: limiter.consume("same"), range(64)))
    assert sum(decision.error is None for decision in decisions) == 7
    assert sum(decision.error == "rate_limited" for decision in decisions) == 57


def test_generated_arrivals_match_independent_per_identity_windows():
    # Use the list of admitted arrival times as an oracle, including at exact rollover.
    # A declined call cannot extend the window or consume an admission in the next one.
    rng = Random(5783)
    identities = ("A", "B", "C", "D")
    now = 0
    for budget in (1, 3, 7):
        accepted = {identity: [] for identity in identities}
        window = 8
        limiter = FixedWindowLimiter(requests=budget, window=window,
                                     capacity=len(identities), clock=lambda: now)
        for _ in range(600):
            now += rng.choice((0, 0, 0, .25, 1, window, 2 * window))
            identity = rng.choice(identities)
            arrivals = accepted[identity]
            if arrivals and now >= arrivals[0] + window:
                arrivals.clear()
            decision = limiter.consume(identity)
            if len(arrivals) == budget:
                assert decision.error == "rate_limited"
                assert decision.retry_after - 1 < arrivals[0] + window - now <= decision.retry_after
            else:
                assert decision.error is None and decision.retry_after == 0
                arrivals.append(now)


@pytest.mark.parametrize("field", ["requests", "window", "capacity"])
@pytest.mark.parametrize("value", [0, -1, True, "120", 1.5])
def test_invalid_limiter_config_is_not_silently_coerced(field, value):
    with pytest.raises(ValueError):
        FixedWindowLimiter(**{field: value})


def test_framework_retry_header_survives_private_json_body(limited_app):
    @limited_app.get("/test-http-error")
    def reject():
        raise TooManyRequests(description="PRIVATE_ERROR_DETAIL", retry_after=17)
    response = limited_app.test_client().get("/test-http-error")
    assert response.status_code == 429 and response.headers["Retry-After"] == "17"
    assert response.is_json and response.json["error"] == "request_failed"
    assert "PRIVATE_ERROR_DETAIL" not in response.get_data(as_text=True)


@pytest.fixture
def proxy_config(tmp_path):
    return {"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
            "WEB_STORE": tmp_path / "web.sqlite3", "COOKIE_SECURE": False,
            "START_CLEANUP": False, "TRUSTED_PROXY_HOPS": 1, "QIMEN_ENABLED": True}


@pytest.mark.parametrize("remote", ["127.0.0.1", "::1", "::ffff:127.0.0.1"])
@pytest.mark.parametrize("method,path,expected", [
    ("GET", "/api/session", 200),
    ("POST", "/api/compat/invite/preview", 404),
    ("GET", "/api/qimen", 200),
    ("GET", "/api/chart", 401),
])
@pytest.mark.parametrize("budget", ["RATE_LIMIT_REQUESTS", "RATE_LIMIT_INGRESS_REQUESTS"])
def test_trusted_loopback_clients_have_independent_budgets(proxy_config, monkeypatch, remote, method, path, expected, budget):
    from harujido_web import service

    monkeypatch.setattr(service, "qimen_now", lambda *args, **kwargs: {"status": "ready"})
    app = create_app({**proxy_config, budget: 1})
    client = app.test_client(use_cookies=False)

    def request_from(ip):
        headers = {"X-Forwarded-For": ip}
        if path == "/api/chart":
            headers["Cookie"] = f"harujido_session={secrets.token_hex(32)}"
        payload = {"json": {"token": secrets.token_urlsafe(24)}} if method == "POST" else {}
        return client.open(path, method=method, headers=headers,
                           environ_overrides={"REMOTE_ADDR": remote}, **payload)

    assert request_from("198.51.100.10").status_code == expected
    assert request_from("198.51.100.10").status_code == 429
    assert request_from("198.51.100.11").status_code == expected
    assert request_from("198.51.100.11").status_code == 429


@pytest.mark.parametrize("remote,headers,hops,expected", [
    ("127.0.0.1", ["1.2.3.4, 5.6.7.8, 198.51.100.10"], 1, "198.51.100.10"),
    ("127.0.0.1", ["1.2.3.4", "5.6.7.8, 198.51.100.10"], 1, "198.51.100.10"),
    ("203.0.113.99", ["198.51.100.10"], 1, "203.0.113.99"),
    ("127.0.0.1", ["invalid"], 1, "127.0.0.1"),
    ("127.0.0.1", [""], 1, "127.0.0.1"),
    ("127.0.0.1", [], 1, "127.0.0.1"),
    ("127.0.0.1", ["198.51.100.10,\t "], 1, "127.0.0.1"),
    ("127.0.0.1", ["198.51.100.10:443"], 1, "127.0.0.1"),
    ("127.0.0.1", ["x" * 8192 + ",198.51.100.10"], 1, "127.0.0.1"),
    ("127.0.0.1", ["x" * 4096, "x" * 4096 + ",198.51.100.10"], 1, "127.0.0.1"),
    ("127.0.0.1", ["2001:0DB8:0001:0002:ABCD::1"], 1, "2001:db8:1:2::/64"),
    ("127.0.0.1", ["2001:db8:1:2::234"], 1, "2001:db8:1:2::/64"),
    ("127.0.0.1", ["::ffff:198.51.100.10"], 1, "198.51.100.10"),
    ("127.0.0.1", ["203.0.113.99, \t198.51.100.10, 127.0.0.1"], 2, "198.51.100.10"),
    ("127.0.0.1", ["198.51.100.10"], 2, "127.0.0.1"),
    ("fe80::1%eth0", ["198.51.100.10"], 1, "unknown"),
    ("127.0.0.1", ["2001:db8::%a"], 1, "127.0.0.1"),
    ("127.0.0.1", ["2001:db8::%b"], 1, "127.0.0.1"),
    ("127.0.0.1", ["::ffff:198.51.100.1%eth0"], 1, "127.0.0.1"),
    ("127.0.0.1", ["2001:db8::%\x00"], 1, "127.0.0.1"),
    ("invalid", ["198.51.100.10"], 1, "unknown"),
])
def test_forwarded_for_selects_expected_peer_bucket(proxy_config, remote, headers, hops, expected):
    app = create_app({**proxy_config, "TRUSTED_PROXY_HOPS": hops})
    response = app.test_client().get("/api/session", headers=[("X-Forwarded-For", value) for value in headers],
                                     environ_overrides={"REMOTE_ADDR": remote})
    assert response.status_code == 200
    for limiter in ("harujido_rate_limiter", "harujido_ingress_limiter"):
        assert set(app.extensions[limiter]._buckets) == {("peer", expected)}


def test_proxy_does_not_change_host_scheme_or_trusted_hosts(proxy_config):
    from flask import request

    app = create_app({**proxy_config, "TRUSTED_HOSTS": ["localhost"]})

    @app.get("/api/probe")
    def probe():
        return {"host": request.host, "secure": request.is_secure}

    headers = {"X-Forwarded-For": "198.51.100.10", "X-Forwarded-Host": "forwarded.example",
               "X-Forwarded-Proto": "https"}
    client = app.test_client()
    assert client.get("/api/probe", headers=headers).json == {"host": "localhost", "secure": False}
    headers["X-Forwarded-Host"] = "localhost"
    assert client.get("/api/probe", base_url="http://forwarded.example", headers=headers).status_code == 400


@pytest.mark.parametrize("value", ["-1", "9", "abc", " 1 ", "１", "1\nFOO=bar", "1FOO_BAR=x"])
def test_invalid_proxy_hops_environment_fails_before_opening_store(proxy_config, monkeypatch, value):
    proxy_config.pop("TRUSTED_PROXY_HOPS")
    monkeypatch.setenv("HARUJIDO_WEB_TRUSTED_PROXY_HOPS", value)
    with pytest.raises(RuntimeError, match="HARUJIDO_WEB_TRUSTED_PROXY_HOPS"):
        create_app(proxy_config)
    assert not proxy_config["WEB_STORE"].exists()


@pytest.mark.parametrize("value", [True, 1.5, -1, 9, "1", None])
def test_invalid_proxy_hops_override_fails_before_opening_store(proxy_config, value):
    with pytest.raises(RuntimeError, match="HARUJIDO_WEB_TRUSTED_PROXY_HOPS"):
        create_app({**proxy_config, "TRUSTED_PROXY_HOPS": value})
    assert not proxy_config["WEB_STORE"].exists()


@pytest.mark.parametrize("value", ["127.0.0.1", b"127.0.0.1", None, (), [True], [123],
                                  ["::1%loopback"], [" 127.0.0.1"], ["127.0.0.1:443"]])
def test_invalid_trusted_proxies_fail_before_opening_store(proxy_config, value):
    with pytest.raises(RuntimeError, match="TRUSTED_PROXIES"):
        create_app({**proxy_config, "TRUSTED_PROXIES": value})
    assert not proxy_config["WEB_STORE"].exists()


def test_proxy_hops_from_environment_and_mapped_proxy_config(proxy_config, monkeypatch):
    from ipaddress import IPv6Address

    proxy_config.pop("TRUSTED_PROXY_HOPS")
    monkeypatch.setenv("HARUJIDO_WEB_TRUSTED_PROXY_HOPS", "1")
    app = create_app({**proxy_config, "TRUSTED_PROXIES": [IPv6Address("::ffff:127.0.0.1")]})
    assert app.config["TRUSTED_PROXY_HOPS"] == 1
    assert app.test_client().get("/api/session", headers={"X-Forwarded-For": "198.51.100.10"}).status_code == 200
    assert set(app.extensions["harujido_rate_limiter"]._buckets) == {("peer", "198.51.100.10")}


def test_invalid_proxy_still_rejected_when_forwarding_is_disabled(proxy_config):
    with pytest.raises(RuntimeError, match="TRUSTED_PROXIES"):
        create_app({**proxy_config, "TRUSTED_PROXY_HOPS": 0, "TRUSTED_PROXIES": ["invalid"]})
    assert not proxy_config["WEB_STORE"].exists()
