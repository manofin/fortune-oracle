"""Compatibility invitations. All birth data and labels are fictional fixtures."""
import base64
import json
from pathlib import Path
import re
import secrets
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

from test_fortune_oracle_web import PROFILE, app, session
from fortune_web import service, storage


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


def test_anonymous_reading_exposes_no_raw_sender_data_and_writes_nothing(app, monkeypatch):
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
        initial_dump = list(db.iterdump())
    assert token not in "\n".join(initial_dump)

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
        assert list(db.iterdump()) == initial_dump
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


def test_profile_deletion_during_calculation_discards_the_result(app, monkeypatch):
    sender, auth = owner(app)
    token = create_invite(sender, auth)
    original = service.build_compatibility

    def finish_after_deletion(profile, partner):
        result = original(profile, partner)
        assert result["ok"]
        assert sender.delete("/api/profile", headers=auth).status_code == 200
        return result

    monkeypatch.setattr(service, "build_compatibility", finish_after_deletion)
    response = read(app.test_client(), token)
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
    data = service.invite_compatibility(SENDER, {"partner": PARTNER})
    assert data["ok"] and data["computed"]
    assert private not in json.dumps(data, ensure_ascii=False)
    assert ("육합이 보였어요" in data["text"]) == ("육합" in relations)
    assert ("육충이 보였어요" in data["text"]) == ("육충" in relations)
    assert ("보이지 않았어요" in data["text"]) == (not relations)


def test_engine_failure_exposes_no_internal_details(monkeypatch):
    def failure(*args):
        raise RuntimeError(SENDER["birthplace_text"])

    monkeypatch.setattr(service, "build_compatibility", failure)
    data = service.invite_compatibility(SENDER, {"partner": PARTNER})
    assert data["computed"] is False
    assert data["error"] == "calculation_unavailable"
    assert SENDER["birthplace_text"] not in json.dumps(data, ensure_ascii=False)
