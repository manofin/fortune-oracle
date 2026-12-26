"""Exercise the deployment CLI against an isolated HTTP server with stubbed engines."""
from pathlib import Path
import secrets
import subprocess
import sys
from threading import Thread

from flask import request
import pytest
from werkzeug.serving import make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "web"), str(ROOT / "plugins")]
from harujido_web import create_app, service


@pytest.fixture
def deployment(tmp_path, monkeypatch):
    app = create_app({
        "TESTING": True, "SECRET_KEY": secrets.token_hex(32), "WEB_STORE": str(tmp_path / "test.sqlite3"),
        "PUBLIC_ORIGIN": "", "COOKIE_SECURE": False, "VERSION": "abc1234",
        "INTEGRATED_ENABLED": True, "BIRTH_LOCATION_ENABLED": True, "QIMEN_ENABLED": False,
    })
    calls = []
    result = {"ok": True, "computed": True}
    report = {**result, "used_count": 5, "methods": [
        {"method": name, "used_in_reading": True, "status": "ready"}
        for name in ("bazi", "ziwei", "western", "vedic", "qimen")
    ]}
    monkeypatch.setattr(service, "integrated", lambda profile: report)
    monkeypatch.setattr(service, "daily", lambda *args: result)
    monkeypatch.setattr(service, "chart", lambda *args: result)
    monkeypatch.setattr(service, "qimen_now", lambda *args, **kwargs: {"status": "ready"})

    @app.after_request
    def record(response):
        calls.append((request.method, request.path, response.status_code))
        return response

    with make_server("127.0.0.1", 0, app) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()

        def run(*args):
            return subprocess.run([
                sys.executable, "-I", "-S", str(ROOT / "scripts/smoke_harujido_web_deploy.py"),
                "--base-url", f"http://127.0.0.1:{server.server_port}/", *args,
            ], capture_output=True, text=True, timeout=15, env={"NO_PROXY": "127.0.0.1"})

        try:
            yield run, app, report, calls
        finally:
            server.shutdown()
            thread.join()


def test_all_five_ready_and_profile_deleted(deployment):
    run, app, _, calls = deployment
    result = run("--expected-version", "abc1234")
    assert result.returncode == 0, result.stderr
    assert calls == [
        ("GET", "/healthz", 200), ("GET", "/", 200), ("GET", "/samples", 200),
        ("GET", "/privacy", 200), ("GET", "/assets/manifest.webmanifest", 200),
        ("GET", "/assets/fonts.css", 200), ("GET", "/api/qimen", 404), ("GET", "/api/session", 200),
        ("PUT", "/api/profile", 200), ("GET", "/api/readings/integrated", 200),
        ("GET", "/api/readings/today", 200), ("GET", "/api/chart", 200),
        ("DELETE", "/api/profile", 200),
    ]
    with app.extensions["harujido_store"].connect() as db:
        assert db.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 0


@pytest.mark.parametrize("condition", ["unavailable", "missing", "partial", "unused"])
def test_one_bad_system_is_named_and_profile_deleted(deployment, condition):
    run, _, report, calls = deployment
    western = report["methods"][2]
    if condition == "unavailable":
        western.update(status="unavailable", used_in_reading=False)
        report["used_count"] = 4
    elif condition == "missing":
        report["methods"].remove(western)
    elif condition == "partial":
        western["status"] = "partial"
    else:
        western["used_in_reading"] = False
    result = run()
    assert result.returncode != 0 and "western" in result.stderr
    assert calls[-1] == ("DELETE", "/api/profile", 200)


def test_footer_character_outside_the_core_font_is_named_after_the_other_checks(deployment):
    run, app, _, calls = deployment
    app.config.update(OPERATOR_BUSINESS_INFO="가상상점 뷁뷁", MAIL_ORDER_NUMBER="2099-가상구-0001")
    result = run()
    assert result.returncode != 0 and "pretendard-core.woff2: 뷁\n" in result.stderr
    assert "가상상점" not in result.stderr
    assert calls[-1] == ("DELETE", "/api/profile", 200)


def test_wrong_version_stops_before_creating_a_session(deployment):
    run, _, _, calls = deployment
    result = run("--expected-version", "def5678")
    assert result.returncode != 0 and "version" in result.stderr
    assert calls == [("GET", "/healthz", 200)]


def test_count_must_agree_with_ready_methods(deployment):
    run, _, report, calls = deployment
    report["used_count"] = 4
    result = run()
    assert result.returncode != 0 and "used_count" in result.stderr
    assert calls[-1] == ("DELETE", "/api/profile", 200)


def test_all_failed_report_names_each_system_on_http_503(deployment):
    run, _, report, calls = deployment
    report.update(ok=False, computed=False, used_count=0)
    for row in report["methods"]:
        row.update(status="unavailable", used_in_reading=False)
    result = run()
    assert result.returncode != 0 and all(row["method"] in result.stderr for row in report["methods"])
    assert calls[-2:] == [("GET", "/api/readings/integrated", 503), ("DELETE", "/api/profile", 200)]


def test_public_qimen_requires_explicit_flag(deployment):
    run, app, _, _ = deployment
    app.config["QIMEN_ENABLED"] = True
    result = run()
    assert result.returncode != 0 and "/api/qimen" in result.stderr
    result = run("--expect-qimen")
    assert result.returncode == 0, result.stderr


def test_rejected_profile_still_deletes_session(deployment):
    run, app, _, calls = deployment
    app.config["BIRTH_LOCATION_ENABLED"] = False
    result = run()
    assert result.returncode != 0 and "PUT /api/profile" in result.stderr
    assert calls[-2:] == [("PUT", "/api/profile", 400), ("DELETE", "/api/profile", 200)]


def test_cleanup_failure_fails_an_otherwise_successful_run(deployment, monkeypatch):
    run, app, _, calls = deployment
    monkeypatch.setitem(app.view_functions, "delete_profile", lambda: ({"ok": False}, 503))
    result = run()
    assert result.returncode != 0 and "DELETE /api/profile" in result.stderr
    assert calls[-2:] == [("GET", "/api/chart", 200), ("DELETE", "/api/profile", 503)]
