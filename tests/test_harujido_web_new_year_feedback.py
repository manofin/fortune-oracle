"""/2027 not-interested feedback contracts: validation, mutual exclusion, privacy, retention, and CLI."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
from threading import Barrier, Event

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
import feedback_report
from harujido_web import create_app, feedback, metrics
from harujido_web.snapshots import backup, restore_aggregates
from harujido_web.storage import SCHEMA_VERSION, WebStore
from test_harujido_web import PUBLIC_PRIVACY_CONFIG, app, session
from test_harujido_web_service_and_storage import _create_operational_v0_db


API = "/api/feedback"
EVENTS = "/api/events"
ORIGIN = "http://localhost"
CAMPAIGN = "new_year_2027_v1"
SAMPLE_TEXT = "가격이 조금 부담돼요. 다른 달 구성도 궁금합니다."


def open_2027_preview(app, *, client=None):
    client = client or app.test_client()
    headers = {**session(client), "Origin": ORIGIN}
    response = client.post(
        EVENTS,
        headers=headers,
        json={"event": "product_sample_viewed", "view": CAMPAIGN},
    )
    assert response.status_code == 202
    return client, headers


def feedback_rows(app):
    with app.extensions["harujido_store"].connect() as db:
        return [dict(row) for row in db.execute("SELECT * FROM campaign_feedback ORDER BY rowid")]


def test_v1_to_v2_schema_migration_preserves_data_and_creates_feedback_table(tmp_path):
    db_path = tmp_path / "v1.sqlite3"
    token, _, profile = _create_operational_v0_db(db_path)
    with sqlite3.connect(db_path) as db:
        db.execute("PRAGMA user_version = 1")
    upgraded = WebStore(db_path)
    with upgraded.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION == 2
        cols = [row["name"] for row in db.execute("PRAGMA table_info(campaign_feedback)")]
        assert cols == ["day", "campaign", "text"]
        assert db.execute("SELECT count FROM metric_counts").fetchone()[0] == 3
    assert WebStore(db_path).find(token)["profile"] == profile


def test_feedback_validation_rejects_empty_over_500_control_chars_and_extra_fields(app):
    client, headers = open_2027_preview(app)

    # Non-JSON rejected with 415
    assert client.post(API, headers=headers, data="text=hello").status_code == 415

    # Missing/invalid session/CSRF/Origin rejected
    unauth = app.test_client()
    assert unauth.post(API, json={"campaign": CAMPAIGN, "text": SAMPLE_TEXT}).status_code == 401
    csrf_only = session(unauth)
    no_csrf = unauth.post(API, headers={"Origin": ORIGIN}, json={"campaign": CAMPAIGN, "text": SAMPLE_TEXT})
    assert no_csrf.status_code == 403 and no_csrf.json["error"] == "csrf_invalid"
    assert unauth.post(API, headers=csrf_only, json={"campaign": CAMPAIGN, "text": SAMPLE_TEXT}).status_code == 403
    assert unauth.post(
        API,
        headers={**csrf_only, "Origin": "https://other.example"},
        json={"campaign": CAMPAIGN, "text": SAMPLE_TEXT},
    ).status_code == 403

    for bad, expected_error in (
        ({}, "invalid_feedback"),
        ([], "invalid_feedback"),
        ({"campaign": "precise_topic_v1", "text": SAMPLE_TEXT}, "invalid_campaign"),
        ({"campaign": "unknown", "text": SAMPLE_TEXT}, "invalid_campaign"),
        ({"campaign": CAMPAIGN, "text": ""}, "empty_feedback"),
        ({"campaign": CAMPAIGN, "text": " \u200b\ufeff "}, "empty_feedback"),
        ({"campaign": CAMPAIGN, "text": "🌱" * 501}, "feedback_too_long"),
        ({"campaign": CAMPAIGN, "text": "   \n\t  "}, "empty_feedback"),
        ({"campaign": CAMPAIGN, "text": "가" * 501}, "feedback_too_long"),
        ({"campaign": CAMPAIGN, "text": "a" * 500 + " "}, "feedback_too_long"),
        ({"campaign": CAMPAIGN, "text": "hello\x00world"}, "invalid_feedback"),
        ({"campaign": CAMPAIGN, "text": "hello\x1b[31mred"}, "invalid_feedback"),
        ({"campaign": CAMPAIGN, "text": 123}, "invalid_feedback"),
        ({"campaign": CAMPAIGN, "text": SAMPLE_TEXT, "ip": "198.51.100.1"}, "invalid_feedback"),
        ({"campaign": CAMPAIGN, "text": SAMPLE_TEXT, "user_agent": "UA"}, "invalid_feedback"),
        ({"campaign": CAMPAIGN, "text": SAMPLE_TEXT, "email": "a@example.test"}, "invalid_feedback"),
    ):
        resp = client.post(API, headers=headers, json=bad)
        assert resp.status_code == 400, (bad, resp.status_code, resp.json)
        assert resp.json["error"] == expected_error
    assert feedback_rows(app) == []

    # Unpaired surrogate rejected cleanly at the boundary
    with pytest.raises(ValueError, match="invalid_feedback"):
        feedback.parse({"campaign": CAMPAIGN, "text": "bad\ud800text"})

    # Unicode code points, not UTF-8 bytes or UTF-16 code units.
    exact_500 = "가" * 499 + "🌱"
    resp = client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": exact_500})
    assert resp.status_code == 201 and resp.json == {"ok": True}
    assert feedback_rows(app) == [
        {"day": "2026-10-28", "campaign": CAMPAIGN, "text": exact_500}
    ]


def test_invisible_characters_alone_do_not_use_the_daily_feedback_attempt(app):
    client, headers = open_2027_preview(app)
    for text in ("\u3164", "\ufe0f", "\u2800", "\u115f\u1160\uffa0", " \u200d\u0301 "):
        response = client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": text})
        assert response.status_code == 400 and response.json["error"] == "empty_feedback"
    emoji = "👩‍💻❤️"
    assert client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": emoji}).status_code == 201
    assert [r["text"] for r in feedback_rows(app)] == [emoji]


@pytest.mark.parametrize("contact", (
    "someone@example.com", "답장은 some.one+tag@mail.example.co.kr로", "someone＠example．com", "someone @ example . com",
    "some\u200bone@exam\u200bple.com", "사람@예시.한국", "010-1234-5678", "01012345678", "010 1234 5678", "010.1234.5678",
    "(010) 1234-5678", "０１０－１２３４－５６７８", "010–1234–5678", "010\u200b12345678", "+82 10-1234-5678", "+821012345678",
    "82-10-1234-5678", "+82 (0)10 1234 5678", "02-123-4567", "031-123-4567", "070-1234-5678", "0507-1234-5678", "번호010-1234-5678이에요",
    "821012345678", "82.10.1234.5678", "010ㆍ1234ㆍ5678", "010・1234・5678", "user@vip.163.com", "test@mail.a.example.com",
    "someone @example.com", "02)123-4567", "0212345678", "+82-2-123-4567", "+82 31 123 4567", "0507.1234.5678",
    "02-12345678", "031-1234567", "070 12345678", "02 - 1234 - 5678", "011-123-4567", "someone@example. com",
    "02-1234-5678 쪽으로 연락 주세요", "02-1234-5678쪽으로 주세요", "답장은 someone @example.com으로 주세요",
))
def test_contact_details_are_never_stored_and_keep_the_daily_attempt(app, caplog, contact):
    client, headers = open_2027_preview(app)
    response = client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": f"가격이 부담돼요.\n{contact}"})
    assert response.status_code == 400 and response.json["error"] == "contact_in_feedback"
    assert "지우고 다시 보내 주세요" in response.json["text"]
    assert contact not in response.get_data(as_text=True) and contact not in caplog.text
    assert feedback_rows(app) == []
    assert client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": SAMPLE_TEXT}).status_code == 201
    assert [row["text"] for row in feedback_rows(app)] == [SAMPLE_TEXT]


@pytest.mark.parametrize("text", (
    SAMPLE_TEXT, "14,900원은 비싸고 9,900원이면 살게요", "2027-02-04부터 2028-02-03까지 다 보고 싶어요", "2027.01.02 2027.03.04",
    "10000~20000원 사이", "1992년 3월 8일 07:30", "19920308", "11쪽 12-13쪽 15쪽", "100% @_@ 좋아요", "인스타 @harujido 봤어요",
    "02 03 04월 자세히", "8,200,000원", "가격 10,000 2027 2028", "3.5점", "a@b",
    "01. 분량은 30쪽\n02. 5000-9000원이 적당해요", "생년월일 031225 1200 입력이 안 돼요", "인스타 @harujido. 가격은 좋아요",
    "인스타 @haru.jido 봤어요", "02. 2027-2028년 흐름", "0.5쪽 1000 2000", "82년생 10월 1000원 2000원",
    "02) 5000-9000원이 적당해요", "02.2027-2028년 흐름", "생년월일 010101 1200 입력이 안 돼요", "SNS @haru.jido 봤어요",
))
def test_prices_dates_and_handles_are_not_mistaken_for_contacts(text):
    assert feedback.parse({"campaign": CAMPAIGN, "text": text}) == text


def test_feedback_requires_preview_view_and_allows_without_profile_or_adult_check(app):
    client = app.test_client()
    headers = {**session(client), "Origin": ORIGIN}
    without_view = client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": SAMPLE_TEXT})
    assert without_view.status_code == 409 and without_view.json["error"] == "sample_not_viewed"
    assert feedback_rows(app) == []

    open_2027_preview(app, client=client)
    resp = client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": "  줄바꿈\r\n포함 의견  "})
    assert resp.status_code == 201 and resp.json == {"ok": True}
    assert feedback_rows(app) == [
        {"day": "2026-10-28", "campaign": CAMPAIGN, "text": "줄바꿈\n포함 의견"}
    ]
    sess = client.get("/api/session").json
    assert sess["profile"] is None
    assert sess["feedback"] == {"day": "2026-10-28", "campaigns": [CAMPAIGN]}
    assert set(sess["interest"]) == {"day", "premium_interest", "product_sample_interest"}
    assert "줄바꿈" not in json.dumps(sess, ensure_ascii=False)
    assert app.test_client().get("/api/session").json["feedback"]["campaigns"] == []
    forged = client.post(EVENTS, headers=headers, json={"event": feedback.RECEIPT, "view": CAMPAIGN})
    assert forged.status_code == 400 and forged.json["error"] == "invalid_event"


def test_feedback_daily_limit_per_session_and_kst_midnight_reset(app):
    app.config["NOW"] = datetime(2026, 11, 7, 14, 59, tzinfo=timezone.utc)  # 2026-11-07 23:59 KST
    client, headers = open_2027_preview(app)

    first = client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": "첫 번째 의견"})
    assert first.status_code == 201
    second = client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": "두 번째 의견"})
    assert second.status_code == 409 and second.json["error"] == "feedback_already_submitted"
    assert len(feedback_rows(app)) == 1

    # KST midnight rollover: 15:00Z is 2026-11-08 00:00 KST
    app.config["NOW"] = datetime(2026, 11, 7, 15, 0, tzinfo=timezone.utc)
    assert client.get("/api/session").json["feedback"] == {"day": "2026-11-08", "campaigns": []}
    store = app.extensions["harujido_store"]
    store.purge_expired(today="2026-11-08")
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM feedback_receipts").fetchone()[0] == 0
    assert client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": "다음 날 의견"}).json["error"] == "sample_not_viewed"
    open_2027_preview(app, client=client)
    next_day = client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": "다음 날 의견"})
    assert next_day.status_code == 201
    assert [(r["day"], r["text"]) for r in feedback_rows(app)] == [
        ("2026-11-07", "첫 번째 의견"),
        ("2026-11-08", "다음 날 의견"),
    ]


@pytest.mark.parametrize("target", [API, EVENTS])
def test_waiting_writer_rechecks_kst_day_after_midnight_cleanup(app, monkeypatch, target):
    app.config["NOW"] = datetime(2026, 11, 7, 14, 59, tzinfo=timezone.utc)
    client, headers = open_2027_preview(app)
    payload = {"campaign": CAMPAIGN, "text": SAMPLE_TEXT}
    assert client.post(API, headers=headers, json=payload).status_code == 201
    if target == EVENTS:
        payload = {"event": "product_sample_interest", "view": CAMPAIGN}
    store = app.extensions["harujido_store"]
    connect = store.connect
    waiting = Event()

    @contextmanager
    def watch_writer():
        with connect() as db:
            db.set_trace_callback(lambda sql: waiting.set() if sql == "BEGIN IMMEDIATE" else None)
            yield db

    monkeypatch.setattr(store, "connect", watch_writer)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with connect() as cleanup:
            cleanup.execute("BEGIN IMMEDIATE")
            pending = pool.submit(client.post, target, headers=headers, json=payload)
            assert waiting.wait(3)
            app.config["NOW"] = datetime(2026, 11, 7, 15, 0, tzinfo=timezone.utc)
            store._purge_expired(cleanup, "2026-11-08")
        response = pending.result(timeout=5)
    assert response.status_code == 409 and response.json["error"] == "sample_not_viewed"
    assert feedback_rows(app) == [{"day": "2026-11-07", "campaign": CAMPAIGN, "text": SAMPLE_TEXT}]
    with connect() as db:
        assert not db.execute("SELECT 1 FROM metric_counts WHERE event = 'product_sample_interest'").fetchone()


def test_interest_and_feedback_are_mutually_exclusive_in_both_orders(app):
    # A positive response prevents a subsequent submission.
    c1, h1 = open_2027_preview(app)
    assert c1.post(EVENTS, headers=h1, json={"event": "product_sample_interest", "view": CAMPAIGN}).status_code == 202
    blocked_fb = c1.post(API, headers=h1, json={"campaign": CAMPAIGN, "text": SAMPLE_TEXT})
    assert blocked_fb.status_code == 409 and blocked_fb.json["error"] == "interest_already_recorded"
    assert feedback_rows(app) == []

    # A submitted opinion prevents a positive response.
    c2, h2 = open_2027_preview(app)
    assert c2.post(API, headers=h2, json={"campaign": CAMPAIGN, "text": SAMPLE_TEXT}).status_code == 201
    blocked_int = c2.post(EVENTS, headers=h2, json={"event": "product_sample_interest", "view": CAMPAIGN})
    assert blocked_int.status_code == 409 and blocked_int.json["error"] == "feedback_already_submitted"

    # Verify only 1 interest count total (from c1)
    with app.extensions["harujido_store"].connect() as db:
        count = db.execute(
            "SELECT count FROM metric_counts WHERE event = 'product_sample_interest' AND view = ?",
            (CAMPAIGN,),
        ).fetchone()[0]
    assert count == 1


@pytest.mark.parametrize("kinds", [("feedback", "interest"), ("feedback", "feedback")])
def test_racing_responses_commit_one_choice_across_app_instances(app, kinds):
    client, headers = open_2027_preview(app)
    token = client.get_cookie("harujido_session").value
    apps = [app, create_app(app.config)]
    ready = Barrier(2, timeout=10)

    def fire(index):
        with apps[index].test_client() as worker:
            worker.set_cookie("harujido_session", token)
            ready.wait()
            if kinds[index] == "interest":
                return worker.post(EVENTS, headers=headers, json={
                    "event": "product_sample_interest", "view": CAMPAIGN}).status_code
            return worker.post(API, headers=headers, json={
                "campaign": CAMPAIGN, "text": f"동시 요청 {index}"}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(pool.map(fire, range(2)))
    assert outcomes in ([201, 409], [202, 409])
    assert len(feedback_rows(app)) == outcomes.count(201)
    with app.extensions["harujido_store"].connect() as db:
        assert db.execute("SELECT COUNT(*) FROM feedback_receipts").fetchone()[0] == outcomes.count(201)
        assert db.execute("SELECT COUNT(*) FROM metric_receipts WHERE event = 'product_sample_interest'"
                          ).fetchone()[0] == outcomes.count(202)
        assert db.execute("SELECT COALESCE(SUM(count), 0) FROM metric_counts WHERE event = ?",
                          ("product_sample_interest",)).fetchone()[0] == outcomes.count(202)


def test_failed_feedback_insert_rolls_back_receipt_and_never_echoes_text(app, caplog):
    client, headers = open_2027_preview(app)
    store = app.extensions["harujido_store"]
    with store.connect() as db:
        db.execute("""CREATE TRIGGER refuse_feedback BEFORE INSERT ON campaign_feedback
                      BEGIN SELECT RAISE(ABORT, 'synthetic private detail'); END""")
    response = client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": SAMPLE_TEXT})
    assert response.status_code == 503 and response.json["error"] == "feedback_unavailable"
    for marker in (SAMPLE_TEXT, "synthetic private detail"):
        assert marker not in caplog.text and marker not in str(response.json)
    assert feedback_rows(app) == [] and client.get("/api/session").json["feedback"]["campaigns"] == []
    with store.connect() as db:
        db.execute("DROP TRIGGER refuse_feedback")
    assert client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": SAMPLE_TEXT}).status_code == 201


def test_revoked_session_cannot_submit_feedback_after_authentication(app, monkeypatch):
    client, headers = open_2027_preview(app)
    store = app.extensions["harujido_store"]
    record = store.record_sample_event

    def delete_before_write(token, *args, **kwargs):
        store.delete(token)
        return record(token, *args, **kwargs)

    monkeypatch.setattr(store, "record_sample_event", delete_before_write)
    response = client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": SAMPLE_TEXT})
    assert response.status_code == 401 and response.json["error"] == "session_expired"
    assert feedback_rows(app) == []


def test_stored_feedback_contains_no_ip_user_agent_or_session_identifier(app):
    client, headers = open_2027_preview(app)
    token = client.get_cookie("harujido_session").value
    key = app.extensions["harujido_store"].key(token)
    remote_ip = "198.51.100.77"
    forwarded_ip = "203.0.113.55"
    ua = "SyntheticBrowser/9.9 (TestDevice)"

    resp = client.post(
        API,
        headers={**headers, "X-Forwarded-For": forwarded_ip, "User-Agent": ua},
        environ_overrides={"REMOTE_ADDR": remote_ip},
        json={"campaign": CAMPAIGN, "text": SAMPLE_TEXT},
    )
    assert resp.status_code == 201

    with app.extensions["harujido_store"].connect() as db:
        cols = [row["name"] for row in db.execute("PRAGMA table_info(campaign_feedback)")]
        assert cols == ["day", "campaign", "text"]
        rows = [dict(row) for row in db.execute("SELECT * FROM campaign_feedback")]
        assert rows == [{"day": "2026-10-28", "campaign": CAMPAIGN, "text": SAMPLE_TEXT}]
        assert not db.execute("PRAGMA foreign_key_list(campaign_feedback)").fetchall()
        assert not db.execute("SELECT 1 FROM metric_receipts WHERE event = ?", (feedback.RECEIPT,)).fetchone()
        assert [tuple(row) for row in db.execute("SELECT * FROM feedback_receipts")] == [(key, "2026-10-28", CAMPAIGN)]
        with pytest.raises(sqlite3.OperationalError, match="no such column"):
            db.execute("SELECT rowid FROM feedback_receipts")
    serialized = json.dumps(rows, ensure_ascii=False)
    for forbidden in (remote_ip, forwarded_ip, ua, token, key):
        assert forbidden not in serialized
    raw_db = Path(app.config["WEB_STORE"]).read_bytes()
    for forbidden_bytes in (remote_ip.encode(), forwarded_ip.encode(), ua.encode(), token.encode()):
        assert forbidden_bytes not in raw_db


def test_feedback_rate_limit_reuses_trusted_proxy_and_blocks_spam(tmp_path):
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": secrets.token_hex(32),
        "WEB_STORE": str(tmp_path / "limited.sqlite3"),
        "COOKIE_SECURE": False,
        "TRUSTED_PROXY_HOPS": 1,
        "FEEDBACK_RATE_LIMIT_REQUESTS": 2,
        "FEEDBACK_RATE_LIMIT_WINDOW": 600,
    })

    # Two distinct sessions from the same forwarded client IP share the peer feedback budget
    for attempt, expected in ((1, 201), (2, 201), (3, 429)):
        client, headers = open_2027_preview(app)
        resp = client.post(
            API,
            headers={**headers, "X-Forwarded-For": "198.51.100.10"},
            environ_overrides={"REMOTE_ADDR": "127.0.0.1"},
            json={"campaign": CAMPAIGN, "text": f"의견 {attempt}"},
        )
        assert resp.status_code == expected
        if expected == 429:
            assert resp.json["error"] == "rate_limited"
            assert int(resp.headers["Retry-After"]) >= 1

    # Different client IP behind trusted proxy has an independent budget
    other, other_headers = open_2027_preview(app)
    resp = other.post(
        API,
        headers={**other_headers, "X-Forwarded-For": "198.51.100.11"},
        environ_overrides={"REMOTE_ADDR": "127.0.0.1"},
        json={"campaign": CAMPAIGN, "text": "다른 IP 의견"},
    )
    assert resp.status_code == 201

    # Untrusted remote address cannot spoof X-Forwarded-For to bypass its own bucket
    for attempt, expected in ((1, 201), (2, 201), (3, 429)):
        untrusted, untrusted_headers = open_2027_preview(app)
        resp = untrusted.post(
            API,
            headers={**untrusted_headers, "X-Forwarded-For": f"198.51.100.{50 + attempt}"},
            environ_overrides={"REMOTE_ADDR": "203.0.113.99"},
            json={"campaign": CAMPAIGN, "text": f"비신뢰 프록시 {attempt}"},
        )
        assert resp.status_code == expected


def test_feedback_retention_180_days_and_session_deletion_isolation(app):
    store = app.extensions["harujido_store"]
    assert feedback.RETENTION_DAYS == 180
    today = "2026-10-28"
    keep_day = (datetime(2026, 10, 28) - timedelta(days=feedback.RETENTION_DAYS - 1)).date().isoformat()
    expire_day = (datetime(2026, 10, 28) - timedelta(days=feedback.RETENTION_DAYS)).date().isoformat()
    with store.connect() as db:
        db.executemany(
            "INSERT INTO campaign_feedback(day, campaign, text) VALUES (?, ?, ?)",
            [
                (expire_day, CAMPAIGN, "180일 만료 대상"),
                (keep_day, CAMPAIGN, "179일 유지 대상"),
            ],
        )

    store.purge_expired(today=today)
    assert [(r["day"], r["text"]) for r in feedback_rows(app)] == [(keep_day, "179일 유지 대상")]

    # Session deletion removes receipt but leaves identifier-free feedback row
    client, headers = open_2027_preview(app)
    assert client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": "삭제 후에도 남는 익명 의견"}).status_code == 201
    assert client.delete("/api/profile", headers=headers).status_code == 200
    with store.connect() as db:
        assert db.execute("SELECT count(*) FROM metric_receipts").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM feedback_receipts").fetchone()[0] == 0
    assert [(r["day"], r["text"]) for r in feedback_rows(app)] == [
        (keep_day, "179일 유지 대상"),
        ("2026-10-28", "삭제 후에도 남는 익명 의견"),
    ]


def test_privacy_and_terms_disclose_feedback_collection_and_180_day_retention(tmp_path):
    app = create_app({
        "TESTING": True,
        "SECRET_KEY": secrets.token_hex(32),
        "WEB_STORE": str(tmp_path / "web.sqlite3"),
        "PUBLIC_ORIGIN": "https://harujido.example.test",
        **PUBLIC_PRIVACY_CONFIG,
    })
    client = app.test_client()
    privacy_html = client.get("/privacy", base_url="https://harujido.example.test").get_data(as_text=True)
    terms_html = client.get("/terms", base_url="https://harujido.example.test").get_data(as_text=True)
    samples_html = client.get("/samples", base_url="https://harujido.example.test").get_data(as_text=True)
    assert "신년 리포트 의견은 제출일부터 180일간 별도로 보관합니다." in samples_html
    for phrase in ("관심 없음 의견", "캠페인 키", "180일", "IP", "User-Agent"):
        assert phrase in privacy_html
    assert "관심 없어요" in terms_html and "180일" in terms_html
    assert "14,900" not in privacy_html and "14,900" not in terms_html
    with app.extensions["harujido_store"].connect() as db:
        assert db.execute("SELECT count(*) FROM campaign_feedback").fetchone()[0] == 0


def test_operator_feedback_cli_reads_newest_first_without_mutating_db(app):
    store = app.extensions["harujido_store"]
    today = metrics.metric_day()
    with store.connect() as db:
        db.executemany("INSERT INTO campaign_feedback VALUES (?, ?, ?)", [
            ("2000-01-01", CAMPAIGN, "보관 기간 지난 의견"),
            (today, CAMPAIGN, "첫째 최신 의견"),
            (today, CAMPAIGN, "둘째\n줄바꿈\x1b[31m의견\u202e"),
            (today, "other", "다른 상품"),
            ("9999-12-31", CAMPAIGN, "미래 날짜"),
        ])
    before = store.path.read_bytes()
    script = Path(__file__).resolve().parents[1] / "web/feedback_report.py"
    command = [sys.executable, "-B", str(script), "--database", str(store.path)]
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    output = subprocess.check_output([*command, "--limit", "1", "--format", "json"], text=True, env=env)
    assert json.loads(output) == [{"day": today, "campaign": CAMPAIGN, "text": "둘째\n줄바꿈\x1b[31m의견\u202e"}]
    plain = subprocess.check_output([*command, "--days", "180"], text=True, env=env)
    assert "\x1b" not in plain and "\u202e" not in plain
    assert plain.index("둘째\n  줄바꿈") < plain.index("첫째")
    assert "보관 기간" not in plain and "다른 상품" not in plain and "미래 날짜" not in plain
    assert store.path.read_bytes() == before
    for args in (["--limit", "0"], ["--days", "181"]):
        bad = subprocess.run([*command, *args], capture_output=True, text=True)
        assert bad.returncode == 2 and bad.stdout == ""


def test_snapshots_backup_and_aggregate_restore_handle_v2_feedback_safely(app, tmp_path, snapshot_credentials, decrypt_snapshot):
    cert, key = snapshot_credentials
    client, headers = open_2027_preview(app)
    marker = "가상 스냅샷 피드백 본문"
    assert client.post(API, headers=headers, json={"campaign": CAMPAIGN, "text": marker}).status_code == 201

    snap = tmp_path / "v2.cms"
    restored = tmp_path / "restored-v2.sqlite3"
    assert backup(app.config["WEB_STORE"], snap, recipient_cert=cert)["ok"] is True
    decrypted = decrypt_snapshot(snap, key)
    assert [(r["campaign"], r["text"]) for r in feedback_report.read_feedback(decrypted, today="2026-10-28")] == [(CAMPAIGN, marker)]

    result = restore_aggregates(snap, restored, private_key=key)
    assert result == {
        "ok": True, "operation": "restore-aggregates", "aggregate_rows": 2,
        "sessions_restored": 0, "profiles_restored": 0, "receipts_restored": 0,
    }
    assert feedback_report.read_feedback(restored, today="2026-10-28") == []
    with WebStore(restored).connect() as db:
        assert db.execute("SELECT count(*) FROM feedback_receipts").fetchone()[0] == 0
    assert marker.encode() not in restored.read_bytes()
