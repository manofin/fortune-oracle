"""Failure boundaries and privacy of the first-party funnel, with no external calls."""
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

import pytest

from test_harujido_web import app, session, PROFILE
from harujido_web.metrics import metric_day
from harujido_web.storage import WebStore
import metrics_report
from metrics_report import read_counts, read_experiment


@pytest.mark.parametrize("payload", [
    None, [], "visit", {}, {"event": "visit", "view": "entry"},
    {"event": "anonymous_page_view", "view": "home"},
    {"event": "anonymous_page_view", "view": "new_year_2027_v1"},
    {"event": "profile_saved", "view": "entry"},
    {"event": "form_started", "view": "today"},
    {"event": "share_card_opened", "view": "compat"},
    {"event": "form_started", "view": "entry", "birth_date": "1990-05-17"},
    {"event": [], "view": "entry"}, {"event": "form_started", "view": {}},
    {"event": "가상 이름", "view": "entry"},
])
def test_event_rejects_unknown_properties_labels_and_server_events(app, payload):
    client = app.test_client(); headers = session(client)
    assert client.post("/api/events", json=payload, headers=headers).status_code == 400
    with app.extensions["harujido_store"].connect() as db:
        assert db.execute("SELECT count(*) FROM metric_counts").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM web_sessions").fetchone()[0] == 0


def test_event_needs_live_session_csrf_origin_and_profile_for_results(app):
    client = app.test_client()
    event = {"event": "reading_viewed", "view": "today"}
    assert client.post("/api/events", json=event).status_code == 401
    headers = session(client)
    assert client.post("/api/events", json=event).status_code == 403
    assert client.post("/api/events", json=event, headers={**headers, "Origin": "https://elsewhere.test"}).status_code == 403
    assert client.post("/api/events", json=event, headers=headers).status_code == 409
    cookie = client.get_cookie("harujido_session").value
    assert client.delete("/api/profile", headers=headers).status_code == 200
    client.set_cookie("harujido_session", cookie)
    assert client.post("/api/events", headers=headers, json=event).status_code == 401
    store = app.extensions["harujido_store"]
    assert not store.record_event(cookie, "2026-10-28", "reading_viewed", "today")
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM metric_receipts").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM web_sessions").fetchone()[0] == 0


def test_events_deduplicate_by_day_view_and_browser_and_do_not_store_content(app):
    clients = [app.test_client(), app.test_client()]
    for client in clients:
        headers = session(client)
        session(client)
        assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
        for _ in range(2):
            for view in ("today", "tomorrow"):
                assert client.post("/api/events", headers=headers, json={"event": "reading_viewed", "view": view}).status_code == 202
        assert client.delete("/api/profile", headers=headers).status_code == 200
    with app.extensions["harujido_store"].connect() as db:
        counts = {tuple(r[:3]): r[3] for r in db.execute("SELECT day, event, view, count FROM metric_counts")}
        assert counts == {("2026-10-28", "visit", "entry"): 2, ("2026-10-28", "profile_saved", "entry"): 2,
                          ("2026-10-28", "reading_viewed", "today"): 2, ("2026-10-28", "reading_viewed", "tomorrow"): 2}
        assert db.execute("SELECT count(*) FROM metric_receipts").fetchone()[0] == 0
    raw = Path(app.config["WEB_STORE"]).read_bytes()
    for value in (PROFILE["birth_date"], PROFILE["display_name"], "12:30"):
        assert value.encode() not in raw


def test_concurrent_retry_is_counted_once_and_expiry_cascades(tmp_path):
    store = WebStore(tmp_path / "metrics.sqlite3")
    token = store.create(86400)
    with ThreadPoolExecutor(max_workers=6) as workers:
        results = list(workers.map(lambda _: store.record_event(token, "2026-10-28", "visit", "entry"), range(12)))
    assert sum(results) == 1
    assert store.record_event(token, "2026-10-29", "visit", "entry")
    with store.connect() as db:
        db.execute("UPDATE web_sessions SET expires = 0")
    assert not store.record_event(token, "2026-10-30", "visit", "entry")
    assert store.purge_expired() == 1
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM metric_receipts").fetchone()[0] == 0
        assert db.execute("SELECT sum(count) FROM metric_counts").fetchone()[0] == 2


def test_existing_database_upgrades_without_changing_profile(tmp_path):
    path = tmp_path / "old.sqlite3"
    token = secrets.token_hex(32)
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE web_sessions (id TEXT PRIMARY KEY, expires INTEGER NOT NULL, profile TEXT)")
        db.execute("INSERT INTO web_sessions VALUES (?, ?, ?)",
                   (WebStore.key(token), int(time.time()) + 86400, json.dumps(PROFILE, ensure_ascii=False)))
    new = WebStore(path)
    assert new.find(token)["profile"] == PROFILE
    assert new.record_event(token, "2026-10-28", "visit", "entry")
    assert token.encode() not in path.read_bytes()


def test_measurement_failure_does_not_block_registration(app, monkeypatch):
    def unavailable(*_args):
        raise sqlite3.OperationalError("synthetic metric failure")
    monkeypatch.setattr(app.extensions["harujido_store"], "record_event", unavailable)
    client = app.test_client(); headers = session(client)
    assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
    assert client.get("/api/session").json["profile"]["birth_date"] == PROFILE["birth_date"]


def test_page_views_keep_only_daily_counts_without_looking_up_a_browser(app, monkeypatch):
    store = app.extensions["harujido_store"]
    client = app.test_client()
    client.set_cookie(app.config["COOKIE_NAME"], "a" * 64)

    def unexpected(*args, **kwargs):
        pytest.fail("Page counting must not read or reserve a session")

    for method in ("find", "create", "reserve", "record_event"):
        monkeypatch.setattr(store, method, unexpected)
    for path in ("/", "/?search=PRIVATE_QUERY", "/2027", "/2027/?ref=share"):
        response = client.get(path, headers={"User-Agent": "PRIVATE_AGENT", "Referer": "https://example.test/PRIVATE_REF"},
                              environ_overrides={"REMOTE_ADDR": "192.0.2.18"})
        assert response.status_code == 200 and "Set-Cookie" not in response.headers
    app.config["NOW"] = datetime(2026, 10, 28, 15, 0, tzinfo=timezone.utc)
    assert client.get("/2027", headers={"Accept-Encoding": "gzip"}).status_code == 200
    for path in ("/", "/2027", "/2027/"):
        assert client.head(path).status_code == 200
        assert client.options(path).status_code == 200
        assert client.post(path).status_code == 405
    for path in ("/samples", "/privacy", "/terms", "/invite/", "/assets/app.js", "/healthz", "/missing"):
        client.get(path)
    with store.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert db.execute("SELECT count(*) FROM web_sessions").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM metric_receipts").fetchone()[0] == 0
        assert [tuple(row) for row in db.execute("SELECT * FROM metric_counts ORDER BY day, view")] == [
            ("2026-10-28", "anonymous_page_view", "home", 2),
            ("2026-10-28", "anonymous_page_view", "new_year_2027_v1", 2),
            ("2026-10-29", "anonymous_page_view", "new_year_2027_v1", 1),
        ]
    raw = store.path.read_bytes()
    for value in ("192.0.2.18", "PRIVATE_", "a" * 64, store.key("a" * 64), "ref=share"):
        assert value.encode() not in raw


def test_page_counts_are_independent_of_session_visits_and_deletion(app):
    client = app.test_client()
    client.get("/")
    auth = session(client)
    assert [row["event"] for row in read_counts(app.config["WEB_STORE"])] == ["anonymous_page_view"]
    assert client.put("/api/profile", headers=auth, json=PROFILE).status_code == 200
    for _ in range(2):
        assert client.get("/").status_code == 200
        assert session(client) == auth
    assert client.delete("/api/profile", headers=auth).status_code == 200
    assert {row["event"]: row["count"] for row in read_counts(app.config["WEB_STORE"])} == {
        "anonymous_page_view": 3, "visit": 1, "profile_saved": 1,
    }


@pytest.mark.parametrize("user_agent", [
    "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html) PRIVATE_UA",
    "Mozilla/5.0 (compatible; Yeti/1.1; +https://naver.me/spd) PRIVATE_UA",
    "Mozilla/5.0 (compatible; Blueno/1.0; +https://help.naver.com/service/5626/contents/19008) PRIVATE_UA",
    "Mozilla/5.0 (compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm) PRIVATE_UA",
    "kakaotalk-scrap/1.0 PRIVATE_UA",
    "facebookexternalhit/1.1; kakaotalk-scrap/1.0; +https://devtalk.kakao.com/t/scrap/33984 PRIVATE_UA",
    "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php) PRIVATE_UA",
    "Twitterbot/1.0 PRIVATE_UA",
    "Slackbot-LinkExpanding 1.0 (+https://api.slack.com/robots) PRIVATE_UA",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Applebot/0.1 PRIVATE_UA",
    "Mozilla/5.0 (compatible; Daumoa/4.0; +http://cs.daum.net/faq/15/4118.html) PRIVATE_UA",
    "Mozilla/5.0 (compatible; Daum-Preview/1.0; +https://cs.daum.net/faq/service/15/category/4118/detail/28961) PRIVATE_UA",
    "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; GPTBot/1.0 PRIVATE_UA",
    "GOOGLEBOT/2.1 PRIVATE_UA",
    "yeti/1.1 PRIVATE_UA",
])
def test_known_crawlers_and_link_previews_are_excluded_without_storing_user_agent(app, caplog, user_agent):
    app.config["STARS_ENABLED"] = True
    client = app.test_client()
    for path in ("/", "/2027", "/sundial", "/yut", "/stars"):
        response = client.get(path, headers={"User-Agent": user_agent})
        assert response.status_code == 200 and "Set-Cookie" not in response.headers
        assert "PRIVATE_UA" not in "".join(f"{k}: {v}" for k, v in response.headers.items())
    assert not read_counts(app.config["WEB_STORE"])
    assert "PRIVATE_UA" not in caplog.text
    assert b"PRIVATE_UA" not in Path(app.config["WEB_STORE"]).read_bytes()


@pytest.mark.parametrize("user_agent", [
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 KAKAOTALK 11.1.0 PRIVATE_UA",
    "Mozilla/5.0 (Linux; Android 14; SM-S928N Build/UP1A.231005.007; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/130.0.0.0 Mobile Safari/537.36;KAKAOTALK 2611100 PRIVATE_UA",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 NAVER(inapp; search; 2000; 12.10.1) PRIVATE_UA",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 [FBAN/FBIOS;FBAV/480.0.0.0] PRIVATE_UA",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Instagram 358.0.0.0.48 PRIVATE_UA",
    "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130.0.0.0 Mobile Safari/537.36 DaumApps/7.5.0 PRIVATE_UA",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36 PRIVATE_UA",
    "",
    None,
])
def test_real_and_in_app_browsers_keep_counting_without_storing_user_agent(app, caplog, monkeypatch, user_agent):
    app.config["STARS_ENABLED"] = True
    client = app.test_client()
    request_headers = {} if user_agent is None else {"User-Agent": user_agent}
    for path in ("/", "/2027", "/sundial", "/yut", "/stars"):
        response = client.get(path, headers=request_headers)
        assert response.status_code == 200 and "Set-Cookie" not in response.headers
        assert "PRIVATE_UA" not in "".join(f"{k}: {v}" for k, v in response.headers.items())
    assert {row["view"]: row["count"] for row in read_counts(app.config["WEB_STORE"])} == {
        "home": 1, "new_year_2027_v1": 1, "sundial_v1": 1, "yut_v1": 1, "stars_v1": 1,
    }
    assert "PRIVATE_UA" not in caplog.text
    assert b"PRIVATE_UA" not in Path(app.config["WEB_STORE"]).read_bytes()

    def unavailable(*args, **kwargs):
        raise sqlite3.OperationalError("synthetic failure")

    monkeypatch.setattr(app.extensions["harujido_store"], "_increment_count", unavailable)
    response = client.get("/2027", headers=request_headers)
    assert response.status_code == 200
    assert "PRIVATE_UA" not in "".join(f"{k}: {v}" for k, v in response.headers.items())
    assert "PRIVATE_UA" not in caplog.text


def test_page_counter_increments_atomically_for_concurrent_requests(app):
    def view(_):
        return app.test_client().get("/2027").status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert list(pool.map(view, range(24))) == [200] * 24
    assert read_counts(app.config["WEB_STORE"]) == [
        {"day": "2026-10-28", "event": "anonymous_page_view", "view": "new_year_2027_v1", "count": 24}]


def test_page_counter_failure_does_not_block_or_log_the_request(app, monkeypatch, caplog):
    def unavailable(*args, **kwargs):
        raise sqlite3.OperationalError("PRIVATE_DIAGNOSTIC")

    store = app.extensions["harujido_store"]
    monkeypatch.setattr(store, "_increment_count", unavailable)
    response = app.test_client().get("/2027?private=PRIVATE_QUERY")
    assert response.status_code == 200 and "Set-Cookie" not in response.headers
    assert "page measurement unavailable" in caplog.text
    assert "PRIVATE_" not in caplog.text + response.text
    assert not read_counts(app.config["WEB_STORE"])


def test_busy_database_keeps_home_available_then_accepts_the_next_page_view(app):
    store = app.extensions["harujido_store"]
    with ThreadPoolExecutor(max_workers=1) as pool:
        with store.connect() as writer:
            writer.execute("BEGIN IMMEDIATE")
            pending = pool.submit(app.test_client().get, "/")
            assert pending.result(timeout=2).status_code == 200
    assert not read_counts(store.path)
    assert app.test_client().get("/").status_code == 200
    assert read_counts(store.path) == [
        {"day": "2026-10-28", "event": "anonymous_page_view", "view": "home", "count": 1}]


def test_metric_day_rolls_over_in_reporting_zone_not_server_zone():
    assert metric_day(datetime(2026, 10, 28, 14, 59, tzinfo=timezone.utc)) == "2026-10-28"
    assert metric_day(datetime(2026, 10, 28, 15, 0, tzinfo=timezone.utc)) == "2026-10-29"


def test_report_reads_aggregates_only_without_mutating_the_database(tmp_path):
    path = tmp_path / "browser metrics.sqlite3"
    store = WebStore(path)
    token = store.create(86400); store.save(token, PROFILE)
    store.record_event(token, "2026-10-28", "visit", "entry")
    before = path.read_bytes()
    assert read_counts(path) == [{"day": "2026-10-28", "event": "visit", "view": "entry", "count": 1}]
    assert path.read_bytes() == before
    missing = tmp_path / "does-not-exist.sqlite3"
    with pytest.raises(sqlite3.OperationalError):
        read_counts(missing)
    assert not missing.exists()


@pytest.fixture
def experiment_db(tmp_path):
    path = tmp_path / "daily counts.sqlite3"
    # An aggregate-only copy deliberately omits profiles, sessions and receipts.
    with sqlite3.connect(path) as db:
        db.execute("CREATE TABLE metric_counts (day, event, view, count, PRIMARY KEY(day, event, view))")
        db.executemany("INSERT INTO metric_counts VALUES (?, ?, ?, ?)", [
            ("2026-10-27", "visit", "entry", 999),
            ("2026-10-28", "visit", "entry", 150),
            ("2026-10-29", "visit", "entry", 50),
            ("2026-10-30", "reading_viewed", "today", 999),
            ("2026-10-28", "profile_saved", "entry", 110),
            ("2026-10-28", "reading_viewed", "today", 100),
            ("2026-10-28", "reading_viewed", "tomorrow", 10),
            ("2026-10-29", "reading_viewed", "today", 20),
            ("2026-10-28", "channel_visit", "threads", 12),
            ("2026-10-29", "channel_visit", "threads", 3),
            ("2026-10-29", "channel_visit", "friend", 1),
            ("2026-10-28", "product_sample_viewed", "precise_topic_v1", 99),
            ("2026-10-29", "product_sample_viewed", "precise_topic_v1", 1),
            ("2026-10-28", "product_sample_interest", "precise_topic_v1", 8),
            ("2026-10-29", "product_sample_interest", "precise_topic_v1", 2),
            ("2026-10-28", "product_sample_viewed", "single_question_v1", 60),
            ("2026-10-29", "product_sample_viewed", "single_question_v1", 39),
            ("2026-10-30", "product_sample_viewed", "single_question_v1", 1),
            ("2026-10-28", "product_sample_interest", "single_question_v1", 2),
            ("2026-10-29", "product_sample_interest", "single_question_v1", 4),
            ("2026-10-30", "product_sample_interest", "single_question_v1", 1),
            ("2026-10-29", "product_sample_interest", "self_manual_v1", 1),
            ("2026-10-28", "premium_interest", "career", 4),
            ("2026-10-29", "premium_interest", "career", 2),
            ("2026-10-29", "premium_interest", "ziwei", 1),
            ("2026-10-28", "form_started", "entry", 150),
        ])
    return path


def test_experiment_report_aggregates_inclusive_window_without_mutation(experiment_db):
    before = experiment_db.read_bytes()
    report = read_experiment(experiment_db, "2026-10-28", "2026-10-29", "60e5773")
    assert report["timezone"] == "Asia/Seoul"
    assert report["window"] == {"from_day": "2026-10-28", "to_day": "2026-10-29", "deployed_commit": "60e5773"}
    assert report["totals"] == {"visit": 200, "profile_saved": 110, "reading_viewed": 130}
    assert report["sample"] == {"minimum": 100, "reading_viewed_distinct_lower_bound": 100, "status": "하한 충족"}
    assert report["channel_visit"] == {"threads": 15, "friend": 1}
    assert report["product_sample_viewed"] == {"precise_topic_v1": 100, "single_question_v1": 99}
    assert report["product_sample_interest"] == {"precise_topic_v1": 10, "single_question_v1": 6, "self_manual_v1": 1}
    assert report["premium_interest"] == {"career": 6, "ziwei": 1}
    assert report["product_click_to_view"] == {
        "precise_topic_v1": {"interest": 10, "views": 100, "ratio": 0.1, "status": "탐색 지표"},
        "single_question_v1": {"interest": 6, "views": 99, "ratio": None, "status": "표본 부족"},
        "new_year_2027_v1": {"interest": 0, "views": 0, "ratio": None, "status": "표본 부족"},
        "self_manual_v1": {"interest": 1, "views": 0, "ratio": None, "status": "표본 부족"},
    }
    assert any("구매 전환율이 아님" in note for note in report["caveats"])
    assert any("동일 세션 기준 한계" in note for note in report["caveats"])
    assert experiment_db.read_bytes() == before


def test_cli_reports_page_totals_and_interest_per_2027_get_separately(experiment_db):
    with sqlite3.connect(experiment_db) as db:
        db.executemany("INSERT INTO metric_counts VALUES (?, ?, ?, ?)", [
            ("2026-10-27", "anonymous_page_view", "new_year_2027_v1", 900),
            ("2026-10-28", "anonymous_page_view", "home", 400),
            ("2026-10-28", "anonymous_page_view", "new_year_2027_v1", 90),
            ("2026-10-29", "anonymous_page_view", "new_year_2027_v1", 30),
            ("2026-10-28", "product_sample_interest", "new_year_2027_v1", 3),
            ("2026-10-29", "product_sample_interest", "new_year_2027_v1", 3),
            ("2026-10-29", "product_sample_viewed", "new_year_2027_v1", 100),
            ("2026-10-30", "product_sample_interest", "new_year_2027_v1", 7),
        ])
    before = experiment_db.read_bytes()
    command = [sys.executable, "-B", metrics_report.__file__, "--database", str(experiment_db)]
    daily = json.loads(subprocess.check_output(command))
    assert daily["counts"] == read_counts(experiment_db)
    assert "anonymous_page_view" in daily["unit"] and "GET" in daily["unit"]
    report = json.loads(subprocess.check_output(command + [
        "--from-day", "2026-10-28", "--to-day", "2026-10-29", "--deployed-commit", "abcdef1"]))
    assert report["anonymous_page_view"] == {"home": 400, "new_year_2027_v1": 120}
    assert report["totals"]["visit"] == 200
    assert report["new_year_interest_per_page_view"] == 0.05
    assert report["product_click_to_view"]["new_year_2027_v1"]["ratio"] == 0.06
    assert any("visit" in text and "배포 전" in text for text in report["caveats"])
    assert any("배포일" in text for text in report["caveats"])
    no_views = read_experiment(experiment_db, "2026-10-30", "2026-10-30", "abcdef1")
    assert no_views["anonymous_page_view"] == {"home": 0, "new_year_2027_v1": 0}
    assert no_views["new_year_interest_per_page_view"] is None
    assert experiment_db.read_bytes() == before


def test_experiment_does_not_divide_predeployment_interest_by_later_page_views(experiment_db):
    with sqlite3.connect(experiment_db) as db:
        db.executemany("INSERT INTO metric_counts VALUES (?, ?, ?, ?)", [
            ("2026-10-28", "product_sample_interest", "new_year_2027_v1", 5),
            ("2026-10-28", "anonymous_page_view", "home", 300),
            ("2026-10-29", "product_sample_interest", "new_year_2027_v1", 6),
            ("2026-10-29", "anonymous_page_view", "new_year_2027_v1", 120),
            ("2026-10-30", "anonymous_page_view", "new_year_2027_v1", 8),
        ])
    mixed = read_experiment(experiment_db, "2026-10-28", "2026-10-29", "abcdef1")
    assert mixed["product_sample_interest"]["new_year_2027_v1"] == 11
    assert mixed["anonymous_page_view"]["new_year_2027_v1"] == 120
    assert mixed["new_year_interest_per_page_view"] is None
    assert any("관심 기록이 있지만" in note for note in mixed["caveats"])
    assert read_experiment(experiment_db, "2026-10-29", "2026-10-29", "abcdef1")["new_year_interest_per_page_view"] == 0.05
    assert read_experiment(experiment_db, "2026-10-30", "2026-10-30", "abcdef1")["new_year_interest_per_page_view"] == 0


def test_experiment_sample_uses_largest_reading_bucket_and_handles_empty_window(experiment_db):
    with sqlite3.connect(experiment_db) as db:
        db.execute("UPDATE metric_counts SET count = 99 WHERE event = 'reading_viewed' AND count = 100")
    report = read_experiment(experiment_db, "2026-10-28", "2026-10-29", "60e5773")
    assert report["totals"]["reading_viewed"] == 129
    assert report["sample"] == {"minimum": 100, "reading_viewed_distinct_lower_bound": 99, "status": "표본 부족"}

    empty = read_experiment(experiment_db, "2026-10-31", "2026-10-31", "60e5773")
    assert empty["totals"] == {"visit": 0, "profile_saved": 0, "reading_viewed": 0}
    assert empty["sample"]["reading_viewed_distinct_lower_bound"] == 0
    assert empty["sample"]["status"] == "표본 부족"
    assert empty["product_click_to_view"] == {
        "precise_topic_v1": {"interest": 0, "views": 0, "ratio": None, "status": "표본 부족"},
        "single_question_v1": {"interest": 0, "views": 0, "ratio": None, "status": "표본 부족"},
        "new_year_2027_v1": {"interest": 0, "views": 0, "ratio": None, "status": "표본 부족"},
    }


@pytest.mark.parametrize("window", [
    ("2026-02-29", "2026-10-29", "60e5773"),
    ("20261028", "2026-10-29", "60e5773"),
    ("2026-10-30", "2026-10-29", "60e5773"),
    ("2026-10-28", "2026-10-29", "main"),
])
def test_experiment_report_rejects_invalid_window(experiment_db, window):
    with pytest.raises(ValueError):
        read_experiment(experiment_db, *window)


def test_report_distinguishes_sessionless_invite_reads_from_unique_sessions(experiment_db):
    with sqlite3.connect(experiment_db) as db:
        db.executemany("INSERT INTO metric_counts VALUES (?, ?, ?, ?)", [
            ("2026-10-28", "invite_friend_read", "invite", 1),
            ("2026-10-28", "invite_read", "invite", 2),
        ])
    output = subprocess.check_output([sys.executable, "-B", metrics_report.__file__, "--database", str(experiment_db)])
    report = json.loads(output)
    assert "except invite_read, which counts completed compatibility readings per day" in report["unit"]
    assert report["counts"] == read_counts(experiment_db)


def test_report_cli_preserves_legacy_json_and_requires_complete_experiment_window(experiment_db):
    command = [sys.executable, "-B", metrics_report.__file__, "--database", str(experiment_db)]
    legacy = subprocess.run(command, capture_output=True, text=True, check=True)
    assert legacy.stdout == json.dumps({
        "timezone": "Asia/Seoul", "unit": "unique browser sessions per day/event/view",
        "counts": read_counts(experiment_db),
    }, ensure_ascii=False, indent=2) + "\n"
    window = ["--from-day", "2026-10-28", "--to-day", "2026-10-29", "--deployed-commit", "60e5773"]
    incomplete = subprocess.run(command + window[:2], capture_output=True, text=True)
    assert incomplete.returncode == 2
    assert "must be supplied together" in incomplete.stderr
    experiment = subprocess.run(command + window, capture_output=True, text=True, check=True)
    assert json.loads(experiment.stdout) == read_experiment(experiment_db, *window[1::2])


@pytest.mark.parametrize(("to_day", "precise", "single_question"), [
    ("2026-10-28", {"interest": 8, "views": 99, "ratio": None, "status": "표본 부족"},
     {"interest": 2, "views": 60, "ratio": None, "status": "표본 부족"}),
    ("2026-10-30", {"interest": 10, "views": 100, "ratio": 0.1, "status": "탐색 지표"},
     {"interest": 7, "views": 100, "ratio": 0.07, "status": "탐색 지표"}),
])
def test_experiment_cli_gates_each_product_at_100_views(experiment_db, to_day, precise, single_question):
    result = subprocess.run([
        sys.executable, "-B", metrics_report.__file__, "--database", str(experiment_db),
        "--from-day", "2026-10-28", "--to-day", to_day, "--deployed-commit", "60e5773",
    ], capture_output=True, text=True, check=True)
    products = json.loads(result.stdout)["product_click_to_view"]
    assert list(products)[:2] == ["precise_topic_v1", "single_question_v1"]
    assert products["precise_topic_v1"] == precise
    assert products["single_question_v1"] == single_question


def test_the_fifth_topic_is_accepted_without_dropping_the_earlier_labels_or_samples():
    from harujido_web import metrics
    for theme in ("relationships", "resources", "career", "study", "question"):
        assert metrics.parse_event({"event": "premium_interest", "view": theme}) == ("premium_interest", theme)
    # The year offer has its own label alongside the two unpriced samples.
    assert metrics.PRODUCT_SAMPLES == {"precise_topic_v1", "single_question_v1", "new_year_2027_v1"}
    with pytest.raises(ValueError):
        metrics.parse_event({"event": "product_sample_interest", "view": "question"})
