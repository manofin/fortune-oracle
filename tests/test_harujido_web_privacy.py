"""Public privacy disclosure must not access browser data."""
from base64 import b64encode, urlsafe_b64encode
from hashlib import sha256
from pathlib import Path
import secrets
import sys
import traceback

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
from harujido_web import create_app
from test_harujido_web import PROFILE, PUBLIC_PRIVACY_CONFIG
from test_harujido_web_sharing import Metadata

KEYS = ("OPERATOR_NAME", "OPERATOR_BUSINESS_INFO", "PRIVACY_OFFICER",
        "PRIVACY_CONTACT", "HOSTING_INFO", "PRIVACY_EFFECTIVE_DATE")


def make_app(tmp_path, **config):
    return create_app(dict(TESTING=True, SECRET_KEY=secrets.token_hex(32),
                           WEB_STORE=str(tmp_path / "web.sqlite3"),
                           **{**dict.fromkeys((*KEYS, "MAIL_ORDER_NUMBER", "SUPPORT_PHONE"), ""), **config}))


@pytest.mark.parametrize("path", ["/privacy", "/privacy/"])
def test_public_page(tmp_path, monkeypatch, path):
    app = make_app(tmp_path)
    store = app.extensions["harujido_store"]
    def forbidden(*args, **kwargs):
        pytest.fail("Privacy page accessed session data")
    for name in ("find", "create", "record_event", "record_sample_event", "record_page_view"):
        monkeypatch.setattr(store, name, forbidden)
    response = app.test_client().get(path, headers={"Cookie": "harujido_session=" + "a" * 64})
    assert response.status_code == 200
    assert "Set-Cookie" not in response.headers
    assert "script-src 'self'" in response.headers["Content-Security-Policy"]
    text = response.get_data(as_text=True)
    assert "한국 날짜와 페이지별로 조회 횟수만 합산" in text
    assert "IP 주소나 쿠키 등 식별자를 저장하지 않으며" in text
    assert "알려진 검색 로봇은 제외" in text
    assert "브라우저 정보(User-Agent)는 저장하지 않습니다" in text
    for heading in ("처리 목적", "처리 항목", "보유 기간", "파기", "제3자 제공",
                    "처리 위탁·국외 이전", "쿠키", "안전성 확보 조치", "정보주체 권리",
                    "자동화된 처리 안내", "이용 연령", "보호책임자·연락처", "권익침해 구제", "방침 변경"):
        assert heading in text
    for retention in (
        "전자상거래법 시행령 제6조",
        "계약 또는 청약철회 기록은 5년",
        "대금결제 및 재화 등의 공급 기록은 5년",
        "소비자 불만 또는 분쟁처리 기록은 3년",
        "표시·광고 기록은 6개월",
    ):
        assert retention in text, retention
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


@pytest.mark.parametrize(("key", "value"), [
    ("OPERATOR_BUSINESS_INFO", "상호, 대표자, 사업자등록번호, 주소"),
    ("OPERATOR_BUSINESS_INFO", " 상호 / 대표자 / 사업자 등록 번호 / 주소 "),
    ("OPERATOR_NAME", "가상\n운영자"),
    ("PRIVACY_OFFICER", "가상\r책임자"),
    ("HOSTING_INFO", "가상\x00호스팅"),
    ("HOSTING_INFO", "가상\x1f호스팅"),
    ("HOSTING_INFO", "가상\x7f호스팅"),
    ("HOSTING_INFO", "\u0080"),
    ("HOSTING_INFO", "가상\u0085호스팅"),
    ("HOSTING_INFO", "\u009f"),
    ("HOSTING_INFO", "가상\u2028호스팅"),
    ("HOSTING_INFO", "가상\u2029호스팅"),
    ("HOSTING_INFO", "가상HERMES_SETTING"),
    ("HOSTING_INFO", "가상SETTING=synthetic-test-value"),
    ("HOSTING_INFO", '가상 "호스팅'),
    ("HOSTING_INFO", ' "가상 호스팅" '),
    ("PRIVACY_OFFICER", "'가상 책임자'"),
    ("PRIVACY_OFFICER", "'가상 책임자"),
    ("PRIVACY_OFFICER", "가상 책임자'"),
    ("PRIVACY_OFFICER", "O'Brien (가상 '책임자)"),
    ("PRIVACY_OFFICER", "foo 'bar"),
    ("HOSTING_INFO", "broken 'quote"),
    ("HOSTING_INFO", "'broken"),
    ("HOSTING_INFO", "broken'"),
    ("HOSTING_INFO", "'wrapped'"),
    ("HOSTING_INFO", "a' b"),
    ("OPERATOR_NAME", "\u200b"),
    ("OPERATOR_NAME", " \ufeff "),
    ("PRIVACY_OFFICER", "미\u200b기재"),
    ("OPERATOR_BUSINESS_INFO", "상\u200b호, 대표자, 사업자등록번호, 주소"),
    ("HOSTING_INFO", "가상HARU\u200bJIDO_SETTING"),
    ("OPERATOR_NAME", "{{ operator_name }}"),
    ("PRIVACY_OFFICER", "미기재"),
    ("PRIVACY_OFFICER", "보호책임자 (운영 전 입력)"),
    ("PRIVACY_OFFICER", "입력 예정"),
    ("PRIVACY_OFFICER", "담당자 (TODO)"),
    ("PRIVACY_OFFICER", "담당자 (ＴＯＤＯ)"),
    ("PRIVACY_OFFICER", "담당자 (TBD)"),
    ("PRIVACY_OFFICER", "담당자 (FIXME)"),
    ("PRIVACY_OFFICER", "Placeholder"),
    ("PRIVACY_OFFICER", "changeme"),
    ("PRIVACY_CONTACT", "privacy@example.invalid"),
    ("PRIVACY_CONTACT", "문의 <privacy@harujido.INVALID>"),
    ("PRIVACY_CONTACT", "문의는 privacy@example.invalid로 보내주세요"),
    ("PRIVACY_CONTACT", "privacy@domain.invalid입니다."),
    ("PRIVACY_CONTACT", "privacy@domain\uff0einvalid"),
    ("PRIVACY_CONTACT", "contact@whoisprivacyservices.domains"),
    ("PRIVACY_CONTACT", "문의 <contact@relay.privacyprotect.org>"),
    ("PRIVACY_CONTACT", "test@도메인.contactprivacy.com"),
    ("PRIVACY_CONTACT", "test@WHOISGUARD。COM"),
    ("PRIVACY_CONTACT", "x@ＷＨＯＩＳＧＵＡＲＤ.com"),
    ("PRIVACY_CONTACT", "x@whoisguard.ｃｏｍ"),
    ("PRIVACY_CONTACT", "x@example.ｉｎｖａｌｉｄ"),
    ("PRIVACY_EFFECTIVE_DATE", "2026-02-30"),
    ("PRIVACY_EFFECTIVE_DATE", "2026-12-03\u2028"),
    ("PRIVACY_EFFECTIVE_DATE", "2026-12-03HARUJIDO_WEB_HOSTING_INFO=synthetic-test-value"),
])
def test_public_origin_rejects_malformed_privacy_setting(tmp_path, key, value):
    config = {**PUBLIC_PRIVACY_CONFIG, key: value}
    with pytest.raises(RuntimeError) as excinfo:
        make_app(tmp_path, PUBLIC_ORIGIN="https://harujido.example.test", **config)
    assert str(excinfo.value) == (
        "HARUJIDO_WEB_PUBLIC_ORIGIN requires valid, non-empty privacy settings: "
        f"HARUJIDO_WEB_{key}"
    )
    assert not (tmp_path / "web.sqlite3").exists()


def test_startup_rejects_adjacent_env_key_in_privacy_contact(tmp_path, monkeypatch):
    monkeypatch.setenv("HARUJIDO_WEB_PUBLIC_ORIGIN", "https://harujido.example.test")
    monkeypatch.setenv("HARUJIDO_WEB_VERSION", "development\nHERMES_SETTING=synthetic")
    for key, value in PUBLIC_PRIVACY_CONFIG.items():
        monkeypatch.setenv(f"HARUJIDO_WEB_{key}", value)
    monkeypatch.setenv(
        "HARUJIDO_WEB_PRIVACY_CONTACT",
        'contact@relay.example.domainsHARUJIDO_WEB_HOSTING_INFO="iwinv-synthetic-test-value',
    )
    with pytest.raises(RuntimeError) as excinfo:
        create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                    "WEB_STORE": str(tmp_path / "web.sqlite3")})
    assert str(excinfo.value) == (
        "HARUJIDO_WEB_PUBLIC_ORIGIN requires valid, non-empty privacy settings: "
        "HARUJIDO_WEB_PRIVACY_CONTACT"
    )
    assert not (tmp_path / "web.sqlite3").exists()


def test_missing_origin_cannot_hide_multiline_environment_value(tmp_path, monkeypatch):
    monkeypatch.delenv("HARUJIDO_WEB_PUBLIC_ORIGIN", raising=False)
    monkeypatch.setenv("HARUJIDO_WEB_SECRET", secrets.token_hex(32))
    monkeypatch.setenv("HARUJIDO_WEB_STORE", str(tmp_path / "web.sqlite3"))
    canary = secrets.token_hex(32)
    # EnvironmentFile delivers the swallowed assignments as part of the contact value.
    monkeypatch.setenv(
        "HARUJIDO_WEB_PRIVACY_CONTACT",
        "contact@example.test\nHARUJIDO_WEB_PUBLIC_ORIGIN=https://harujido.example.test\n"
        f"HARUJIDO_WEB_SECRET={canary}",
    )
    with pytest.raises(RuntimeError) as excinfo:
        create_app({"TESTING": True})
    assert str(excinfo.value) == "Corrupted Harujido environment settings: HARUJIDO_WEB_PRIVACY_CONTACT"
    assert canary not in "".join(traceback.format_exception(excinfo.value))
    assert not (tmp_path / "web.sqlite3").exists()


@pytest.mark.parametrize(("key", "value"), [
    ("OPERATOR_NAME", "syntheticHERMES_SETTING"),
    ("OPERATOR_BUSINESS_INFO", "syntheticABC=value"),
    ("PRIVACY_OFFICER", "synthetic\u200bHARU\u200bJIDO_SETTING"),
    ("PRIVACY_CONTACT", "\ufeff'contact@example.test'"),
    ("PRIVACY_CONTACT", "contact@example.testＨＡＲＵＪＩＤＯ＿ＷＥＢ＿ＦＯＯ＝synthetic"),
    ("HOSTING_INFO", 'unclosed "quote'),
    ("PRIVACY_EFFECTIVE_DATE", "2026-12-03\u2028"),
    ("PRIVACY_EFFECTIVE_DATE", "2026-12-03HARUJIDO_WEB_HOSTING_INFO=synthetic"),
])
def test_local_startup_rejects_privacy_environment_artifacts(tmp_path, key, value):
    with pytest.raises(RuntimeError) as excinfo:
        make_app(tmp_path, PUBLIC_ORIGIN="", **{key: value})
    assert str(excinfo.value) == f"Corrupted Harujido environment settings: HARUJIDO_WEB_{key}"
    assert not (tmp_path / "web.sqlite3").exists()


@pytest.mark.parametrize(("key", "suffix"), [
    ("HARUJIDO_WEB_SECRET", "HERMES_SETTING=synthetic"),
    ("HARUJIDO_WEB_SECRET", "FOO_BAR=val"),
    ("HARUJIDO_WEB_SECRET", "HARUJIDO_WEB_FOO="),
    ("HARUJIDO_WEB_SECRET", "\nFOO_BAR="),
    ("HARUJIDO_WEB_STORE", "\nsynthetic"),
    ("HARUJIDO_WEB_STORE", "FOO_BAR="),
    ("HARUJIDO_WEB_VERSION", "FOO_BAR="),
    ("HARUJIDO_WEB_VERSION", "HARUJIDO_WEB_PUBLIC_ORIGIN"),
    ("HARUJIDO_WEB_VERSION", "\u0080"),
    ("HARUJIDO_WEB_VERSION", "\u009f"),
    ("HARUJIDO_WEB_INTEGRATED_ENABLED", "\nsynthetic"),
    ("HARUJIDO_WEB_BIRTH_LOCATION_ENABLED", "\rsynthetic"),
    ("HARUJIDO_WEB_QIMEN_ENABLED", "\u0085synthetic"),
    ("HARUJIDO_WEB_CONCERN_PREVIEW_ENABLED", "OTHER_SETTING=synthetic"),
    ("HARUJIDO_WEB_CONCERN_PREVIEW_ENABLED", "FOO_BAR="),
    ("HARUJIDO_DEEP_MODEL_LABEL", "OTHER_SETTING=synthetic"),
    ("HARUJIDO_DEEP_MODEL_LABEL", "FOO_BAR="),
])
def test_local_startup_checks_raw_environment_settings(tmp_path, monkeypatch, key, suffix):
    monkeypatch.delenv("HARUJIDO_WEB_PUBLIC_ORIGIN", raising=False)
    defaults = {"HARUJIDO_WEB_SECRET": secrets.token_hex(32),
                "HARUJIDO_WEB_STORE": str(tmp_path / "web.sqlite3"),
                "HARUJIDO_WEB_VERSION": "build-23"}
    for env_key, value in defaults.items():
        monkeypatch.setenv(env_key, value)
    value = defaults.get(key, "1") + suffix
    monkeypatch.setenv(key, value)
    with pytest.raises(RuntimeError) as excinfo:
        create_app({"TESTING": True})
    assert str(excinfo.value) == f"Corrupted Harujido environment settings: {key}"
    assert not (tmp_path / "web.sqlite3").exists()
    if key == "HARUJIDO_WEB_STORE":
        assert not Path(value).exists()


def test_local_startup_checks_pathlike_store_before_creating_it(tmp_path):
    store = tmp_path / "HERMES_SETTING=synthetic" / "web.sqlite3"
    with pytest.raises(RuntimeError) as excinfo:
        create_app({"TESTING": True, "PUBLIC_ORIGIN": "", "SECRET_KEY": secrets.token_hex(32),
                    "WEB_STORE": store})
    assert str(excinfo.value) == "Corrupted Harujido environment settings: HARUJIDO_WEB_STORE"
    assert not store.exists()


def test_local_startup_accepts_padded_secret_path_and_explicit_overrides(tmp_path, monkeypatch):
    monkeypatch.setenv("HARUJIDO_WEB_SECRET", b64encode(secrets.token_bytes(32)).decode("ascii"))
    monkeypatch.setenv("HARUJIDO_WEB_STORE", "corrupted\nstore")
    monkeypatch.setenv("HARUJIDO_WEB_QIMEN_ENABLED", "corrupted\nflag")
    monkeypatch.setenv("HARUJIDO_DEEP_MODEL_LABEL", "corrupted\nlabel")
    store = tmp_path / "hermes" / "HERMES_DATA" / "web.sqlite3"
    app = create_app({"TESTING": True, "PUBLIC_ORIGIN": "", "WEB_STORE": store,
                      "QIMEN_ENABLED": False, "HARUJIDO_DEEP_MODEL_LABEL": "development"})
    assert app.config["SECRET_KEY"].endswith("=")
    assert app.config["QIMEN_ENABLED"] is False
    assert store.is_file()


@pytest.mark.parametrize("encoder", [b64encode, urlsafe_b64encode], ids=["standard", "urlsafe"])
@pytest.mark.parametrize(("digest_length", "padding"), [(32, "="), (31, "==")])
def test_local_startup_accepts_base64_secret(tmp_path, monkeypatch, encoder, digest_length, padding):
    digest = sha256(b"48").digest()[:digest_length]
    secret = encoder(digest).decode("ascii")
    assert len(secret) - len(secret.rstrip("=")) == len(padding)
    if encoder is urlsafe_b64encode:
        assert "_" in secret
    monkeypatch.setenv("HARUJIDO_WEB_SECRET", secret)
    app = create_app({"TESTING": True, "PUBLIC_ORIGIN": "", "WEB_STORE": tmp_path / "web.sqlite3"})
    assert app.config["SECRET_KEY"] == secret
    assert app.test_client().get("/api/session").status_code == 200


@pytest.mark.parametrize("value", [
    "a" * 32 + "FOO_BAR=",
    "a" * 64 + "FOO_BAR=",
    "a" * 31 + "FOO_BAR==",
    "a" * 31 + "+FOO_BAQ=",
    "a" * 33 + "FOO_BAR=",
    "a" * 31 + " FOO_BAR=",
    "a" * 31 + "=FOO_BAR=",
    "a" * 31 + ".FOO_BAR=",
    "a" * 25 + "HERMES_FOO=",
    "a" * 32 + "HERMES_PREFIX",
])
def test_local_startup_rejects_corrupted_secret(tmp_path, monkeypatch, value):
    monkeypatch.setenv("HARUJIDO_WEB_SECRET", value)
    with pytest.raises(RuntimeError) as excinfo:
        create_app({"TESTING": True, "PUBLIC_ORIGIN": "", "WEB_STORE": tmp_path / "web.sqlite3"})
    assert str(excinfo.value) == "Corrupted Harujido environment settings: HARUJIDO_WEB_SECRET"
    assert not (tmp_path / "web.sqlite3").exists()


def test_local_startup_rejects_secret_with_swallowed_line_continuation(tmp_path, monkeypatch):
    # EnvironmentFile joins an unquoted backslash-newline before passing the value to the app.
    env_key = "HARUJIDO_WEB_SECRET"
    env_file = f"{env_key}=" + "a" * 32 + "\\\nFOO_BAR=\n"
    key, value = env_file.replace("\\\n", "").rstrip("\n").split("=", 1)
    monkeypatch.setenv(key, value)
    with pytest.raises(RuntimeError) as excinfo:
        create_app({"TESTING": True, "PUBLIC_ORIGIN": "", "WEB_STORE": tmp_path / "web.sqlite3"})
    assert str(excinfo.value) == "Corrupted Harujido environment settings: HARUJIDO_WEB_SECRET"
    assert not (tmp_path / "web.sqlite3").exists()


def test_local_startup_accepts_non_base64_secret(tmp_path):
    signing_phrase = "synthetic.key:local-development-only"
    app = create_app({"TESTING": True, "PUBLIC_ORIGIN": "", "WEB_STORE": tmp_path / "web.sqlite3",
                      "SECRET_KEY": signing_phrase})
    assert app.test_client().get("/api/session").status_code == 200


@pytest.mark.parametrize("origin", [
    "https://harujido.example.invalid",
    "https://harujido.INVALID./",
    "https://harujido.example.com",
    '"https://harujido.example.test"',
    "'https://harujido.example.test'",
    'https://harujido.example.test"',
    "https://haru\njido.example.test",
    "https://harujido.example.test/\r",
    "\x00https://harujido.example.test",
    "https://harujido.example.test\u0085",
    "https://harujido.example.test\u2028/",
    "https://harujido.example.test\u2029",
    "https://harujido.example.testHARUJIDO_WEB_HOSTING_INFO=synthetic-test-value",
    "https://harujido.example.testHERMES_SETTING",
    "https://harujido.example.testSETTING=synthetic-test-value",
    "https://[synthetic-test-value]",
    "https://harujido.example.test:bad",
    "https://harujido.example.test:99999",
    "https://sample。INVALID.",
    "https://sample.INVALID。",
    "https://sample\uff0eINVALID\uff61",
    "https://sample%2eINVALID",
    "https://sample.INVALID\\foo",
    "https://sample.INVALID\u200b",
    "https://harujido.example.test:0",
    "https://harujido.example.test:",
    "https://harujido.example.test//",
    "https://harujido.example..test",
    "https://harujido.-example.test",
    "https://harujido_exam.test",
    "https://@harujido.example.test",
    "https://harujido.example.test\x80",
    "https://harujido.example.test\u00a0",
    "https://harujido.example.test\ue000",
    "https://faß.test",
    "https://ẞ.test",
    "https://βόλος.test",
    "https://İ.test",
    "https://K.test",
    "https://sample。test",
    "https://n\u0303.test",
    "https://xn--abc.test",
    "https://xn--r6j.test",
    "https://xn--a-wbb.test",
    "https://xn--ph7c.test",
    "https://xn--7ba.test",
    "https://xn--mi7cgnbok0d.test",
    "https://xn--zn7c.test",
    "https://xn--a-egb.test",
    "https://127.1",
    "https://0177.0.0.1",
    "https://2130706433",
    "https://0x7f000001",
    "https://0x",
    "https://[::1]",
    "https://[2001:0db8::1]:8443",
    None,
    "/",
])
def test_public_origin_rejects_malformed_origin(tmp_path, origin):
    with pytest.raises(RuntimeError) as excinfo:
        make_app(tmp_path, PUBLIC_ORIGIN=origin, **PUBLIC_PRIVACY_CONFIG)
    assert str(excinfo.value) == "HARUJIDO_WEB_PUBLIC_ORIGIN must be an HTTPS origin without a path"
    assert not (tmp_path / "web.sqlite3").exists()


@pytest.mark.parametrize(("configured_origin", "browser_origin"), [
    ("https://하루지도.example.test:65535/", "https://xn--hq1bm1hv7qf3k.example.test:65535"),
    ("https://하루지도.xn--fa-hia.test", "https://xn--hq1bm1hv7qf3k.xn--fa-hia.test"),
    ("https://xn--fa-hia.test", "https://xn--fa-hia.test"),
    ("https://xn--hq1bm1hv7qf3k.test", "https://xn--hq1bm1hv7qf3k.test"),
    ("https://xn--nxasmq6b.test", "https://xn--nxasmq6b.test"),
    ("https://xn--nxasmm1c.test", "https://xn--nxasmm1c.test"),
    ("https://xn--bcher-kva.test", "https://xn--bcher-kva.test"),
    ("https://127.0.0.1", "https://127.0.0.1"),
    ("https://127.0.0.1.", "https://127.0.0.1"),
    ("https://harujido.test:443", "https://harujido.test"),
    ("https://HARUJIDO.test", "https://harujido.test"),
])
def test_public_origin_matches_browser_for_mutations(tmp_path, configured_origin, browser_origin):
    app = make_app(tmp_path, PUBLIC_ORIGIN=configured_origin, **PUBLIC_PRIVACY_CONFIG)
    client = app.test_client()
    session = client.get("/api/session", base_url=browser_origin)
    assert session.status_code == 200
    headers = {"Origin": browser_origin, "X-CSRF-Token": session.json["csrf"]}
    profile = client.put("/api/profile", base_url=browser_origin, headers=headers, json=PROFILE)
    assert profile.status_code == 200
    event = client.post("/api/events", base_url=browser_origin, headers=headers,
                        json={"event": "product_sample_viewed", "view": "precise_topic_v1"})
    assert event.status_code == 202
    assert app.config["PUBLIC_ORIGIN"] == browser_origin
    for path in ("/", "/privacy", "/samples", "/terms"):
        page = client.get(path + "?ref=synthetic", base_url=browser_origin)
        assert page.status_code == 200
        metadata = Metadata(page.text)
        assert metadata.canonical == metadata.meta["og:url"] == browser_origin + path
        assert metadata.meta["og:image"].startswith(browser_origin + "/assets/share/harujido-og.png?v=")
        if path == "/":
            assert f'data-public-origin="{browser_origin}"' in page.text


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
            f"해당 세션과 세션에 연결된 정보는 생성일로부터 {retention_days}일이 지나면 자동 파기됩니다.") in text
    for number in ("1833-6972", "118", "1301", "182"):
        assert f": {number} ·" in text


def test_public_origin_accepts_filled_labels_and_apostrophes(tmp_path):
    business_info = "상호: (주)가상상사, 대표자: 김가상, 사업자등록번호: 123-45-67890, 주소: 서울특별시 중구 예시로 1"
    config = {**PUBLIC_PRIVACY_CONFIG, "OPERATOR_BUSINESS_INFO": business_info,
              "PRIVACY_OFFICER": "O'Brien", "HOSTING_INFO": 'Todorov "Test Cloud" (가상 호스팅)'}
    app = make_app(tmp_path, PUBLIC_ORIGIN="https://harujido.example.test/", **config)
    response = app.test_client().get("/privacy", base_url="https://harujido.example.test")
    assert response.status_code == 200
    assert business_info in response.get_data(as_text=True)
    assert "O&#39;Brien" in response.get_data(as_text=True)


@pytest.mark.parametrize("hosting_info", ["Cloud 'Services' (Seoul)", "Todorov 'Test Clouds' (가상 호스팅)"])
def test_public_privacy_accepts_balanced_single_quotes(tmp_path, hosting_info):
    config = {**PUBLIC_PRIVACY_CONFIG, "HOSTING_INFO": hosting_info}
    app = make_app(tmp_path, PUBLIC_ORIGIN="https://harujido.example.test", **config)
    response = app.test_client().get("/privacy", base_url="https://harujido.example.test")
    assert response.status_code == 200
    assert hosting_info.replace("'", "&#39;") in response.text


def test_empty_public_origin_allows_local_development(tmp_path):
    app = make_app(tmp_path, PUBLIC_ORIGIN="", OPERATOR_NAME="TODO", PRIVACY_EFFECTIVE_DATE="2026-02-30")
    assert app.config["PRIVACY_EFFECTIVE_DATE"] == ""
    assert app.test_client().get("/privacy").status_code == 200
    assert (tmp_path / "web.sqlite3").exists()


@pytest.mark.parametrize("contact", ["privacy@example.invalidated", "privacy@example.invalid.com"])
def test_public_privacy_accepts_real_suffixes_and_possessives(tmp_path, contact):
    config = {**PUBLIC_PRIVACY_CONFIG, "OPERATOR_NAME": "James' Books",
              "OPERATOR_BUSINESS_INFO": "10 St James' Street, London", "PRIVACY_CONTACT": contact}
    app = make_app(tmp_path, PUBLIC_ORIGIN="https://하루지도.example.test:65535/", **config)
    host = "하루지도.example.test".encode("idna").decode("ascii")
    response = app.test_client().get("/privacy", base_url=f"https://{host}:65535")
    assert response.status_code == 200
    assert "James&#39; Books" in response.text
    assert "10 St James&#39; Street, London" in response.text
    assert contact in response.text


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
    client = make_app(tmp_path, CONCERN_PREVIEW_ENABLED=True).test_client()
    for path in ("/", "/2027", "/samples", "/privacy", "/invite/", "/preview/concern"):
        html = client.get(path).get_data(as_text=True)
        assert '<a href="/terms">이용약관</a>' in html, path
        assert '<a href="/terms#refund">취소·환불 규정</a>' in html, path
        assert '<a href="/terms#business">사업자 정보</a>' in html, path
        assert '<a href="/privacy">개인정보 처리방침</a>' in html, path


def test_privacy_footer_displays_business_line_with_support_phone(tmp_path):
    app = make_app(
        tmp_path,
        PUBLIC_ORIGIN="https://harujido.example.test",
        **PUBLIC_PRIVACY_CONFIG,
        MAIL_ORDER_NUMBER="2099-가상구-0001",
        SUPPORT_PHONE="02-0000-0000",
    )
    html = app.test_client().get("/privacy", base_url="https://harujido.example.test").get_data(as_text=True)
    assert 'class="footer-business"' in html
    assert "통신판매업 신고번호 2099-가상구-0001" in html
    assert "대표전화 02-0000-0000" in html
