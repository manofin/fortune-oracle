"""Public privacy disclosure must not access browser data."""
from pathlib import Path
import secrets
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
from fortune_web import create_app

KEYS = ("OPERATOR_NAME", "OPERATOR_BUSINESS_INFO", "PRIVACY_OFFICER",
        "PRIVACY_CONTACT", "HOSTING_INFO", "PRIVACY_EFFECTIVE_DATE")


def make_app(tmp_path, **config):
    return create_app(dict(TESTING=True, SECRET_KEY=secrets.token_hex(32),
                           WEB_STORE=str(tmp_path / "web.sqlite3"),
                           **{key: "" for key in KEYS}, **config))


@pytest.mark.parametrize("path", ["/privacy", "/privacy/"])
def test_public_page(tmp_path, monkeypatch, path):
    app = make_app(tmp_path)
    store = app.extensions["fortune_store"]
    def forbidden(*args, **kwargs):
        pytest.fail("Privacy page accessed session data")
    for name in ("find", "create", "record_event", "record_sample_event"):
        monkeypatch.setattr(store, name, forbidden)
    response = app.test_client().get(path, headers={"Cookie": "fortune_session=" + "a" * 64})
    assert response.status_code == 200
    assert "Set-Cookie" not in response.headers
    assert "script-src 'self'" in response.headers["Content-Security-Policy"]
    text = response.get_data(as_text=True)
    for heading in ("처리 목적", "처리 항목", "보유 기간", "파기", "제3자 제공",
                    "처리 위탁·국외 이전", "쿠키", "안전성 확보 조치", "정보주체 권리",
                    "자동화된 처리 안내", "이용 연령", "보호책임자·연락처", "권익침해 구제", "방침 변경"):
        assert heading in text
    assert text.count("미기재 — 운영 전 입력 예정") == 7
    with store.connect() as db:
        for table in ("web_sessions", "metric_receipts", "metric_counts"):
            assert db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0


def test_environment_and_escaping(tmp_path, monkeypatch):
    for key in KEYS:
        monkeypatch.setenv("FORTUNE_WEB_" + key, "2026-12-03" if key == KEYS[-1] else "<b>운영 정보</b>")
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(tmp_path / "web.sqlite3")})
    text = app.test_client().get("/privacy").get_data(as_text=True)
    assert text.count("&lt;b&gt;운영 정보&lt;/b&gt;") == 5
    assert "<b>운영 정보</b>" not in text
    assert "2026-12-03" in text
    assert "미기재" not in text


@pytest.mark.parametrize("value", ["2026-2-01", "2026-02-30", "20261203", "<script>", "invalid"])
def test_invalid_date(tmp_path, value):
    app = make_app(tmp_path)
    # Recreate with the invalid setting so startup validation is exercised.
    config = dict(app.config)
    config["PRIVACY_EFFECTIVE_DATE"] = value
    app = create_app(config)
    assert app.config["PRIVACY_EFFECTIVE_DATE"] == ""
    assert "미기재 — 운영 전 입력 예정" in app.test_client().get("/privacy").get_data(as_text=True)


def test_footer_links(tmp_path):
    client = make_app(tmp_path).test_client()
    for path in ("/", "/samples"):
        assert '<a href="/privacy">개인정보 처리방침</a>' in client.get(path).get_data(as_text=True)
