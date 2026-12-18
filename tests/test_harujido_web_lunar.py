"""Synthetic Korean-calendar dates; independent KASI references in docs/web-lunar-calendar.md."""
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "web"))
from harujido_web import service
from test_harujido_web import app, session, PROFILE


def test_legacy_profile_reads_as_solar(app):
    client = app.test_client()
    store = app.extensions["harujido_store"]
    token = store.create(86400)
    assert store.save(token, PROFILE)
    client.set_cookie("harujido_session", token)
    saved = client.get("/api/session").json["profile"]
    assert saved["birth_calendar"] == "solar"
    assert saved["birth_leap_month"] is False
    assert saved["birth_date_input"] == PROFILE["birth_date"]


def test_korean_lunar_leap_date_is_normalized_with_original_metadata():
    profile = service.validate_birth({"birth_date": "2023-02-01", "birth_calendar": "lunar",
                                      "birth_leap_month": True, "birth_time": "12:30",
                                      "timezone": "America/New_York"})
    assert profile["birth_date"] == "2023-03-22"
    assert profile["birth_date_input"] == "2023-02-01"
    assert profile["birth_calendar"] == "lunar"
    assert profile["birth_leap_month"] is True
    assert profile["birth_time"] == "12:30"
    assert profile["timezone"] == "America/New_York"


# Synthetic pairs from the KASI tables cited in docs/web-lunar-calendar.md.
REFERENCES = [
    ("1987-06-01", True, "1987-07-26"),
    ("1987-08-23", False, "1987-10-15"),
    ("2020-04-01", False, "2020-04-23"),
    ("2020-04-01", True, "2020-05-23"),
    ("2025-06-01", False, "2025-06-25"),
    ("2025-06-01", True, "2025-07-25"),
    ("2017-05-01", False, "2017-05-26"),
    ("2017-05-01", True, "2017-06-24"),
    ("2017-06-01", False, "2017-07-23"),
    ("2017-12-01", False, "2018-01-17"),
    ("2023-01-01", False, "2023-01-22"),
    ("2023-02-01", False, "2023-02-20"),
    ("2023-02-30", False, "2023-03-21"),
    ("2023-02-01", True, "2023-03-22"),
    ("2023-02-29", True, "2023-04-19"),
    ("2023-12-01", False, "2024-01-11"),
    ("2023-12-30", False, "2024-02-09"),
    ("2024-01-01", False, "2024-02-10"),
    ("2024-12-01", False, "2024-12-31"),
]


@pytest.mark.parametrize("lunar,leap,solar", REFERENCES)
@pytest.mark.parametrize("zone", ["Asia/Seoul", "America/New_York"])
def test_independent_references_and_identical_real_calculation(lunar, leap, solar, zone):
    common = {"birth_time": "12:30", "timezone": zone, "gender": "female"}
    a = service.validate_birth({**common, "birth_date": lunar, "birth_calendar": "lunar", "birth_leap_month": leap})
    b = service.validate_birth({**common, "birth_date": solar})
    assert a["birth_date"] == solar
    assert a["birth_year"] == int(solar[:4])
    chart = service.chart(a)
    assert chart["computed"]
    assert chart == service.chart(b)
    from datetime import datetime, timezone
    now = datetime(2026, 10, 28, 1, tzinfo=timezone.utc)
    assert service.daily(a, "today", now) == service.daily(b, "today", now)
    assert service.reading_window(a, now) == service.reading_window(b, now)


@pytest.mark.parametrize("change", [
    {"birth_date": "2023-02-30", "birth_leap_month": True},
    {"birth_date": "2023-01-30"}, {"birth_date": "2024-02-01", "birth_leap_month": True},
    {"birth_date": "2017-06-01", "birth_leap_month": True},
    {"birth_date": "2023-13-01"}, {"birth_date": "2023-00-01"},
    {"birth_date": "2023-02-00"}, {"birth_date": "2023-02-31"},
    {"birth_date": "1899-12-01"}, {"birth_date": "2050-11-19"},
    {"birth_date": "2051-01-01"}, {"birth_date": "２０２３-02-01"},
    {"birth_leap_month": "false"}, {"birth_leap_month": 1}, {"birth_leap_month": None},
    {"birth_calendar": "chinese"}, {"birth_calendar": None},
    {"birth_calendar": "solar", "birth_leap_month": True},
    {"birth_date_input": "2023-01-01"},
])
def test_invalid_lunar_does_not_replace_saved_profile(app, change):
    client = app.test_client(); headers = session(client)
    assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
    before = client.get("/api/session").json["profile"]
    payload = {"birth_date": "2023-02-01", "birth_calendar": "lunar", **change}
    assert client.put("/api/profile", headers=headers, json=payload).status_code == 400
    assert client.get("/api/session").json["profile"] == before
    assert client.post("/api/compat", headers=headers, json={"partner": payload}).status_code == 400


def test_persistence_edit_and_partner_equivalence(app):
    client = app.test_client(); headers = session(client)
    payload = {**PROFILE, "birth_date": "2017-05-01", "birth_calendar": "lunar", "birth_leap_month": True}
    saved = client.put("/api/profile", headers=headers, json=payload).json["profile"]
    assert saved["birth_date"] == "2017-06-24"
    assert client.get("/api/session").json["profile"] == saved
    edit = {key: saved[key] for key in service.FIELDS | service.CALENDAR_FIELDS}
    edit.update(birth_date=saved["birth_date_input"], display_name="가상 수정")
    assert client.put("/api/profile", headers=headers, json=edit).json["profile"]["birth_date"] == "2017-06-24"
    lunar = {key: value for key, value in payload.items() if key != "display_name"}
    solar = {**lunar, "birth_date": "2017-06-24", "birth_calendar": "solar", "birth_leap_month": False}
    a = client.post("/api/compat", headers=headers, json={"partner": lunar})
    b = client.post("/api/compat", headers=headers, json={"partner": solar})
    assert a.status_code == b.status_code == 200 and a.json["computed"]
    assert a.json == b.json
    assert client.put("/api/profile", headers=headers, json=solar).json["profile"]["birth_date_input"] == "2017-06-24"


def test_converted_solar_day_drives_dst_validation():
    # KASI 2024 month 2 begins March 10: US spring DST gap.
    for calendar, day in [("lunar", "2024-02-01"), ("solar", "2024-03-10")]:
        with pytest.raises(service.InvalidProfile):
            service.validate_birth({"birth_calendar": calendar, "birth_date": day,
                                    "birth_time": "02:30", "timezone": "America/New_York"})


def test_lunar_upper_limit_is_not_silently_extended(monkeypatch):
    from datetime import date
    monkeypatch.setattr(service, "_birth_today", lambda: date(2051, 1, 1))
    p = service.validate_birth({"birth_calendar": "lunar", "birth_date": "2050-11-18"})
    assert p["birth_date"] == "2050-12-31"
    with pytest.raises(service.InvalidProfile):
        service.validate_birth({"birth_calendar": "lunar", "birth_date": "2050-11-19"})


def test_lunar_lower_limit_and_unknown_time():
    p = service.validate_birth({"birth_calendar": "lunar", "birth_date": "1900-01-01"})
    assert p["birth_date_input"] == "1900-01-01" and p["birth_time"] == ""
    assert service.chart(p)["computed"]


@pytest.mark.parametrize("partner", [False, True], ids=["profile", "partner"])
def test_solar_lower_limit(partner):
    def validate(day):
        data = {"birth_calendar": "solar", "birth_date": day}
        return service.validate_compat_partner({"partner": data}) if partner else service.validate_birth(data)

    with pytest.raises(service.InvalidProfile, match="지원하는 양력 범위는 1900년부터 2100년까지입니다") as error:
        validate("1899-12-31")
    assert error.value.field == "birth_date"
    assert validate("1900-01-01")["birth_date"] == "1900-01-01"


@pytest.mark.parametrize("calendar,day,leap,reason", [
    ("solar", "2026-02-30", False, "실제 달력"),
    ("solar", "1799-12-31", False, "양력 범위"),
    ("solar", "2100-12-31", False, "미래"),
    ("lunar", "2050-11-19", False, "음력 범위"),
    ("lunar", "2024-02-01", True, "윤달이 아닙니다"),
    ("lunar", "2023-02-30", True, "음력 월에 존재"),
])
def test_birth_date_feedback_identifies_correction(calendar, day, leap, reason):
    with pytest.raises(service.InvalidProfile, match=reason) as error:
        service.validate_birth({"birth_calendar": calendar, "birth_date": day, "birth_leap_month": leap})
    assert error.value.field == "birth_date"
