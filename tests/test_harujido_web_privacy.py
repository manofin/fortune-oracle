"""Public privacy disclosure must not access browser data."""
from pathlib import Path
import secrets
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
from harujido_web import create_app
from test_harujido_web import PUBLIC_PRIVACY_CONFIG

KEYS = ("OPERATOR_NAME", "OPERATOR_BUSINESS_INFO", "PRIVACY_OFFICER",
        "PRIVACY_CONTACT", "HOSTING_INFO", "PRIVACY_EFFECTIVE_DATE")


def make_app(tmp_path, **config):
    return create_app(dict(TESTING=True, SECRET_KEY=secrets.token_hex(32),
                           WEB_STORE=str(tmp_path / "web.sqlite3"),
                           **{**dict.fromkeys(KEYS, ""), **config}))


@pytest.mark.parametrize("path", ["/privacy", "/privacy/"])
def test_public_page(tmp_path, monkeypatch, path):
    app = make_app(tmp_path)
    store = app.extensions["harujido_store"]
    def forbidden(*args, **kwargs):
        pytest.fail("Privacy page accessed session data")
    for name in ("find", "create", "record_event", "record_sample_event"):
        monkeypatch.setattr(store, name, forbidden)
    response = app.test_client().get(path, headers={"Cookie": "harujido_session=" + "a" * 64})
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
    monkeypatch.setenv("HARUJIDO_WEB_PUBLIC_ORIGIN", "https://harujido.example.test")
    for key in KEYS:
        monkeypatch.setenv("HARUJIDO_WEB_" + key, "2026-12-03" if key == KEYS[-1] else "<b>운영 정보</b>")
    app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                      "WEB_STORE": str(tmp_path / "web.sqlite3")})
    response = app.test_client().get("/privacy", base_url="https://harujido.example.test")
    assert response.status_code == 200
    text = response.get_data(as_text=True)
    assert text.count("&lt;b&gt;운영 정보&lt;/b&gt;") == 5
    assert "<b>운영 정보</b>" not in text
    assert "2026-12-03" in text
    assert "미기재" not in text


@pytest.mark.parametrize("key", KEYS)
@pytest.mark.parametrize("value", ["", " \t"])
def test_public_origin_requires_each_operator_field(tmp_path, key, value):
    config = {**PUBLIC_PRIVACY_CONFIG, key: value}
    with pytest.raises(RuntimeError, match=f"HARUJIDO_WEB_PUBLIC_ORIGIN requires.*HARUJIDO_WEB_{key}"):
        make_app(tmp_path, PUBLIC_ORIGIN="https://harujido.example.test", **config)
    assert not (tmp_path / "web.sqlite3").exists()


def test_public_origin_rejects_invalid_effective_date(tmp_path):
    config = {**PUBLIC_PRIVACY_CONFIG, "PRIVACY_EFFECTIVE_DATE": "2026-02-30"}
    with pytest.raises(RuntimeError, match="HARUJIDO_WEB_PRIVACY_EFFECTIVE_DATE"):
        make_app(tmp_path, PUBLIC_ORIGIN="https://harujido.example.test", **config)


@pytest.mark.parametrize("retention_days", [90, 45])
def test_public_origin_accepts_all_operator_fields(tmp_path, retention_days):
    app = make_app(tmp_path, PUBLIC_ORIGIN="https://harujido.example.test",
                   SESSION_LIFETIME=retention_days * 86400, **PUBLIC_PRIVACY_CONFIG)
    response = app.test_client().get("/privacy", base_url="https://harujido.example.test")
    assert response.status_code == 200
    text = response.get_data(as_text=True)
    assert all(value in text for value in PUBLIC_PRIVACY_CONFIG.values())
    for phrase in ("초안입니다", "이번 초안은", "운영자는 실제 호스팅", "운영자가 확정해야",
                   "운영자가 확인하여", "다시 확인해야 합니다", "미기재"):
        assert phrase not in text
    assert ("회원가입과 계정이 없는 구조이므로, 브라우저 쿠키를 삭제하거나 분실하면 서버에서 "
            "이용자를 특정할 수 없어 별도 열람·정정·삭제 처리가 어렵습니다. "
            f"해당 세션과 저장 정보는 생성일로부터 {retention_days}일이 지나면 자동 파기됩니다.") in text
    for number in ("1833-6972", "118", "1301", "182"):
        assert f": {number} ·" in text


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
