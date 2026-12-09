"""Compatibility invitations. All birth data and labels are fictional fixtures."""
import base64
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import secrets
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import urlsplit

import pytest

from test_fortune_oracle_web import PROFILE, app, session
from fortune_web import create_app, service, storage


INVITE = "/api/compat/invite"
INVALID_MESSAGE = "만료되었거나 취소된 초대 링크예요."
SENDER = {
    **PROFILE,
    "timezone": "Europe/Dublin",
    "birthplace_text": "가상 출생지",
    "latitude": 12.345678,
    "longitude": 45.678912,
    # Even a nickname containing birth data must be safe to share.
    "display_name": "가상 " + PROFILE["birth_date"],
}
PARTNER = {"birth_date": "1997-08-19", "birth_time": "07:45", "timezone": "America/New_York"}


def owner(app):
    app.config["BIRTH_LOCATION_ENABLED"] = True
    client = app.test_client()
    headers = session(client)
    assert client.put("/api/profile", json=SENDER, headers=headers).status_code == 200
    return client, headers


def create_invite(client, headers):
    response = client.post(INVITE, headers=headers, json={})
    assert response.status_code == 201
    assert set(response.json) == {"ok", "url"}
    assert response.json["ok"] is True
    url = response.json["url"]
    assert re.fullmatch(r"/invite/#[A-Za-z0-9_-]{32}", url)
    return urlsplit(url).fragment


def preview(client, token):
    return client.post(INVITE + "/preview", json={"token": token})


def read(client, token, partner=PARTNER):
    return client.post(INVITE + "/read", json={"token": token, "partner": partner})


def forbid_comparison(*args, **kwargs):
    pytest.fail("An invalid or inactive invitation must never reach the compatibility engine")


def assert_inactive(client, token):
    for response in (preview(client, token), read(client, token)):
        assert response.status_code == 404
        assert response.json["computed"] is False
        assert response.json["text"] == INVALID_MESSAGE


def test_anonymous_reading_exposes_no_raw_sender_data_and_writes_only_counter(app, monkeypatch):
    sender, headers = owner(app)
    before = sender.get("/api/session").json["profile"]
    # Keep the opaque URL deterministic in this PII substring test. Randomness
    # and rotation are exercised with the real generator in a separate test.
    fixed_token = base64.urlsafe_b64encode(bytes(range(24))).decode()
    monkeypatch.setattr(storage.secrets, "token_urlsafe", lambda _: fixed_token)
    token = create_invite(sender, headers)
    assert token == fixed_token
    store = app.extensions["fortune_store"]
    with store.connect() as db:
        # Model exactly the one allowed change without committing it. Compare
        # every table after handling both preview and read.
        assert db.execute("UPDATE compat_invites SET read_count = 1 WHERE read_count = 0").rowcount == 1
        expected_dump = list(db.iterdump())
        db.rollback()
    assert token not in "\n".join(expected_dump)

    original = service.build_compatibility
    charts = []

    def calculate(sender_profile, recipient_profile):
        assert sender_profile["birth_date"] == SENDER["birth_date"]
        assert recipient_profile["birth_date"] == PARTNER["birth_date"]
        result = original(sender_profile, recipient_profile)
        charts.extend(result["charts"])
        return result

    monkeypatch.setattr(service, "build_compatibility", calculate)
    recipient = app.test_client()
    landing = recipient.get("/invite/")
    metadata = preview(recipient, token)
    result = read(recipient, token)
    assert len(charts) == 2
    assert metadata.json == {"ok": True, "label": "초대한 분"}
    assert set(result.json) == {"ok", "computed", "text"}
    assert result.json["ok"] and result.json["computed"] and result.json["text"].strip()
    for response in (landing, metadata, result):
        assert response.status_code == 200
        assert "Set-Cookie" not in response.headers
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["Referrer-Policy"] == "no-referrer"

    sender_pillars = charts[0]["pillars"]
    assert set(sender_pillars) == {"year", "month", "day", "time"}
    private_values = (
        SENDER["birth_date"][:4], SENDER["birth_date"], SENDER["birth_time"], SENDER["timezone"],
        SENDER["display_name"], SENDER["birthplace_text"],
        str(SENDER["latitude"]), str(SENDER["longitude"]), *sender_pillars.values(),
    )
    landing_html = landing.get_data(as_text=True)
    responses = json.dumps([metadata.json, result.json], ensure_ascii=False)
    share_url = "/invite/#" + token
    for private in private_values:
        assert private not in share_url
        assert private not in landing_html
        assert private not in responses
    for private in (SENDER["gender"], *"".join(sender_pillars.values()),
                    "birth_date", "birth_time", "gender", "timezone", "birth_place", "pillars",
                    "charts", "day_master", "cross_relations", PARTNER["birth_date"], PARTNER["birth_time"]):
        assert private not in responses
    assert sender.get("/api/session").json["profile"] == before
    with store.connect() as db:
        assert list(db.iterdump()) == expected_dump
    raw = Path(app.config["WEB_STORE"]).read_bytes()
    for value in PARTNER.values():
        assert value.encode() not in raw


def test_rotation_and_revoke_are_scoped_to_the_owner(app, monkeypatch):
    sender, auth = owner(app)
    other, other_auth = owner(app)
    first = create_invite(sender, auth)
    second = create_invite(sender, auth)
    their_token = create_invite(other, other_auth)
    assert len({first, second, their_token}) == 3
    with app.extensions["fortune_store"].connect() as db:
        assert db.execute("SELECT COUNT(*) FROM compat_invites").fetchone()[0] == 2
    monkeypatch.setattr(service, "build_compatibility", forbid_comparison)
    guest = app.test_client()
    assert_inactive(guest, first)
    assert guest.delete(INVITE, json={"token": second}).status_code == 401
    assert other.delete(INVITE, headers=auth).status_code == 403
    assert other.delete(INVITE, json={"token": second}, headers=other_auth).status_code == 400
    assert other.delete(INVITE, headers=other_auth).status_code == 200
    assert_inactive(guest, their_token)
    assert preview(guest, second).status_code == 200
    assert sender.delete(INVITE, headers=auth).status_code == 200
    assert_inactive(guest, second)
    with app.extensions["fortune_store"].connect() as db:
        assert db.execute("SELECT COUNT(*) FROM compat_invites").fetchone()[0] == 0


def test_profile_deletion_revokes_invites_immediately_and_preserves_other_owner(app, monkeypatch):
    sender, auth = owner(app)
    other, other_auth = owner(app)
    token = create_invite(sender, auth)
    their_token = create_invite(other, other_auth)
    guest = app.test_client()
    assert preview(guest, token).status_code == 200
    assert sender.delete("/api/profile", headers=auth).status_code == 200
    monkeypatch.setattr(service, "build_compatibility", forbid_comparison)
    assert_inactive(guest, token)
    assert preview(guest, their_token).status_code == 200
    with app.extensions["fortune_store"].connect() as db:
        remaining = db.execute("SELECT token_hash FROM compat_invites").fetchall()
        assert [row[0] for row in remaining] == [storage.WebStore.key(their_token)]


def test_ttl_is_72_hours_from_creation_and_access_does_not_extend_it(app, monkeypatch):
    # Replace only the storage clock so rate limits use their normal clock.
    clock = [1_800_000_000]
    monkeypatch.setattr(storage, "time", SimpleNamespace(time=lambda: clock[0]))
    sender, auth = owner(app)
    token = create_invite(sender, auth)
    guest = app.test_client()
    clock[0] += 72 * 3600 - 1
    assert preview(guest, token).status_code == 200
    clock[0] += 1
    monkeypatch.setattr(service, "build_compatibility", forbid_comparison)
    assert_inactive(guest, token)
    app.extensions["fortune_store"].purge_expired()
    with app.extensions["fortune_store"].connect() as db:
        assert db.execute("SELECT COUNT(*) FROM compat_invites").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM web_sessions").fetchone()[0] == 1


@pytest.mark.parametrize("token", [None, [], "", "short", "!" * 32, secrets.token_urlsafe(24)],
                         ids=["null", "list", "empty", "short", "invalid-alphabet", "unknown"])
def test_unknown_and_malformed_tokens_never_compute(app, monkeypatch, token):
    monkeypatch.setattr(service, "build_compatibility", forbid_comparison)
    assert_inactive(app.test_client(), token)


def test_invite_management_requires_profile_session_csrf_and_same_origin(app):
    client = app.test_client()
    assert client.post(INVITE, json={}).status_code == 401
    auth = session(client)
    assert client.post(INVITE, json={}, headers=auth).status_code == 409
    assert client.put("/api/profile", headers=auth, json=PROFILE).status_code == 200
    assert client.post(INVITE, json={}).status_code == 403
    foreign = {**auth, "Origin": "https://outside.example"}
    assert client.post(INVITE, json={}, headers=foreign).status_code == 403
    token = create_invite(client, auth)
    assert client.delete(INVITE, headers=foreign).status_code == 403
    assert preview(app.test_client(), token).status_code == 200


def test_recipient_invalid_input_and_cross_origin_never_compute(app, monkeypatch):
    sender, auth = owner(app)
    token = create_invite(sender, auth)
    guest = app.test_client()
    monkeypatch.setattr(service, "build_compatibility", forbid_comparison)
    assert read(guest, token, {**PARTNER, "birth_time": "PRIVATE_INVALID"}).status_code == 400
    assert read(guest, token, {**PARTNER, "display_name": "가상 이름"}).status_code == 400
    for endpoint, body in (("/preview", {"token": token}), ("/read", {"token": token, "partner": PARTNER})):
        assert guest.post(INVITE + endpoint, json=body, headers={"Origin": "https://outside.example"}).status_code == 403
        assert guest.post(INVITE + endpoint, data=body).status_code in (400, 404, 415)
    assert PARTNER["birth_date"].encode() not in Path(app.config["WEB_STORE"]).read_bytes()
    with app.extensions["fortune_store"].connect() as db:
        assert db.execute("SELECT read_count FROM compat_invites").fetchone()[0] == 0


def test_five_read_limit_survives_restart_and_resets_only_on_reissue(app, monkeypatch):
    sender, auth = owner(app)
    token = create_invite(sender, auth)
    guest = app.test_client()
    for count in range(5):
        if count == 4:
            guest = create_app(app.config).test_client()
        assert preview(guest, token).status_code == 200
        result = read(guest, token)
        assert result.status_code == 200 and result.json["computed"] is True

    with monkeypatch.context() as patch:
        patch.setattr(service, "build_compatibility", forbid_comparison)
        assert_inactive(guest, token)
        assert sender.get(INVITE).json["active"] is False

    replacement = create_invite(sender, auth)
    assert token != replacement and sender.get(INVITE).json["active"] is True
    assert_inactive(guest, token)
    for _ in range(5):
        assert read(guest, replacement).status_code == 200
    assert_inactive(guest, replacement)


def test_concurrent_recipients_share_five_atomic_reservations_across_app_instances(app, monkeypatch):
    sender, auth = owner(app)
    token = create_invite(sender, auth)
    instances = [app, create_app(app.config)]
    compare = Mock(return_value={"ok": True, "cross_relations": []})
    monkeypatch.setattr(service, "build_compatibility", compare)
    workers = 10
    start = Barrier(workers, timeout=10)

    def submit(index):
        guest = instances[index % len(instances)].test_client()
        start.wait()
        response = read(guest, token)
        if response.status_code == 200:
            assert response.json["computed"] is True
        else:
            assert response.json["computed"] is False and response.json["text"] == INVALID_MESSAGE
        return response.status_code

    with ThreadPoolExecutor(max_workers=workers) as pool:
        statuses = list(pool.map(submit, range(workers)))
    assert sorted(statuses) == [200] * 5 + [404] * (workers - 5)
    assert_inactive(app.test_client(), token)
    assert compare.call_count == 5


def test_migrating_pre_counter_db_keeps_owner_and_invalidates_unmetered_links(app, monkeypatch):
    sender, auth = owner(app)
    old_token = secrets.token_urlsafe(24)
    store = app.extensions["fortune_store"]
    with store.connect() as db:
        db.execute("DROP TABLE compat_invites")
        db.execute("""CREATE TABLE compat_invites (
            token_hash TEXT PRIMARY KEY,
            session_id TEXT NOT NULL UNIQUE REFERENCES web_sessions(id) ON DELETE CASCADE,
            expires_at INTEGER NOT NULL)""")
        db.execute("""INSERT INTO compat_invites(token_hash, session_id, expires_at)
            SELECT ?, id, expires FROM web_sessions""", (store.key(old_token),))

    upgraded = create_app(app.config)
    guest = upgraded.test_client()
    monkeypatch.setattr(service, "build_compatibility", forbid_comparison)
    assert_inactive(guest, old_token)
    same_owner = upgraded.test_client()
    same_owner.set_cookie("fortune_session", sender.get_cookie("fortune_session").value)
    assert same_owner.get("/api/session").json["profile"]["birth_date"] == SENDER["birth_date"]
    replacement = create_invite(same_owner, auth)
    assert preview(create_app(app.config).test_client(), replacement).status_code == 200


def test_revoke_while_reader_waits_for_a_calculation_slot_never_computes(app, monkeypatch):
    sender, auth = owner(app)
    token = create_invite(sender, auth)
    slots = app.extensions["fortune_calculations"]
    acquire = slots.acquire

    def revoke_then_admit(*args, **kwargs):
        assert sender.delete(INVITE, headers=auth).status_code == 200
        return acquire(*args, **kwargs)

    monkeypatch.setattr(slots, "acquire", revoke_then_admit)
    monkeypatch.setattr(service, "build_compatibility", forbid_comparison)
    result = read(app.test_client(), token)
    assert result.status_code == 404 and result.json["text"] == INVALID_MESSAGE


@pytest.mark.parametrize("invalidate", ["delete", "rotate", "expire"])
def test_fifth_read_rechecks_revocation_and_ttl_before_returning(app, monkeypatch, invalidate):
    clock = [1_800_000_000]
    monkeypatch.setattr(storage, "time", SimpleNamespace(time=lambda: clock[0]))
    sender, auth = owner(app)
    token = create_invite(sender, auth)
    guest = app.test_client()
    synthetic_result = {"ok": True, "cross_relations": []}
    monkeypatch.setattr(service, "build_compatibility", lambda *_: synthetic_result)
    for _ in range(4):
        assert read(guest, token).status_code == 200

    def invalidate_before_finish(*_):
        assert preview(guest, token).status_code == 404
        if invalidate == "delete":
            assert sender.delete("/api/profile", headers=auth).status_code == 200
        elif invalidate == "rotate":
            assert create_invite(sender, auth) != token
        else:
            clock[0] += 72 * 3600
        return synthetic_result

    monkeypatch.setattr(service, "build_compatibility", invalidate_before_finish)
    response = read(guest, token)
    assert response.status_code == 404
    assert response.json["computed"] is False
    assert response.json["text"] == INVALID_MESSAGE


@pytest.mark.parametrize("relations", [[], ["육합"], ["육충"], ["육합", "육충"]])
def test_invite_reading_uses_only_calculated_relations(monkeypatch, relations):
    private = "PRIVATE_ENGINE_DETAIL"
    monkeypatch.setattr(service, "build_compatibility", lambda *args: {
        "ok": True, "charts": [{"pillars": private}], "text": private,
        "cross_relations": [{"relation": item, "branches": [private]} for item in relations],
    })
    data = service.invite_compatibility(SENDER, service.validate_compat_partner({"partner": PARTNER}))
    assert data["ok"] and data["computed"]
    assert private not in json.dumps(data, ensure_ascii=False)
    assert ("육합이 보였어요" in data["text"]) == ("육합" in relations)
    assert ("육충이 보였어요" in data["text"]) == ("육충" in relations)
    assert ("보이지 않았어요" in data["text"]) == (not relations)


def test_engine_failure_exposes_no_internal_details(monkeypatch):
    def failure(*args):
        raise RuntimeError(SENDER["birthplace_text"])

    monkeypatch.setattr(service, "build_compatibility", failure)
    data = service.invite_compatibility(SENDER, service.validate_compat_partner({"partner": PARTNER}))
    assert data["computed"] is False
    assert data["error"] == "calculation_unavailable"
    assert SENDER["birthplace_text"] not in json.dumps(data, ensure_ascii=False)
