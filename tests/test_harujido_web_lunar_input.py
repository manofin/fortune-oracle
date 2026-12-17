"""Local pre-submit previews and the 2027 keyword use the same Korean calendar."""
import json
from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess

from korean_lunar_calendar import KoreanLunarCalendar
import pytest

from test_harujido_web import PROFILE, app, session
from test_harujido_web_new_year import API, ORIGIN
from harujido_web import service

STATIC = Path(__file__).resolve().parents[1] / "web/harujido_web/static"


def lunar(day, leap=False):
    return {"birth_date": day, "birth_calendar": "lunar", "birth_leap_month": leap}


def test_korean_day_rollover_applies_to_both_calendars(monkeypatch):
    from hermes_ext.harujido import localization

    class Clock(datetime):
        @classmethod
        def now(cls, tz):
            return cls(2023, 3, 21, 16, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(localization, "datetime", Clock)
    assert service.validate_birth(lunar("2023-02-01", True))["birth_date"] == "2023-03-22"
    assert service.validate_birth({"birth_date": "2023-03-22"})["birth_date"] == "2023-03-22"
    for payload in (lunar("2023-02-02", True), {"birth_date": "2023-03-23"}):
        with pytest.raises(service.InvalidProfile, match="미래"):
            service.validate_birth(payload)


def test_public_table_is_identical_without_or_with_a_profile(app):
    app.config["CONCERN_PREVIEW_ENABLED"] = True
    client = app.test_client()

    def table(path):
        response = client.get(path)
        assert response.status_code == 200 and "Set-Cookie" not in response.headers
        return json.loads(re.search(r"data-months='([^']+)'", response.text)[1])

    reference = table("/")
    assert not client.get_cookie(app.config["COOKIE_NAME"])
    assert (reference["first"], reference["last"]) == ("1900-01-01", "2050-11-18")
    assert len(reference["years"]) == 151
    assert client.put("/api/profile", headers=session(client), json=PROFILE).status_code == 200
    for path in ("/", "/invite/", "/preview/concern", "/2027"):
        assert table(path) == reference


def test_client_conversion_matches_every_supported_month_and_day():
    # Use the shipped JS, including its interpretation of leap-month indices.
    # Freeze "today" after the end of the table so all supported years are checked.
    script = """
      global.window = {};
      global.document = {currentScript: {dataset: {months: require('fs').readFileSync(0, 'utf8')}}};
      require('./birth-calendar.js');
      const converted = [];
      for (let y = 1900; y <= 2050; y++) {
        for (let m = 1; m <= 12; m++) {
          for (const leap of [false, true]) {
            for (let d = 1; d <= 30; d++) {
              const iso = [y, m, d].map(v => String(v).padStart(2, '0')).join('-');
              const result = window.HarujidoBirthCalendar.preview(iso, leap, '2051-01-01');
              converted.push(result.error ? null : result.solar);
            }
          }
        }
      }
      process.stdout.write(JSON.stringify(converted));
    """
    output = subprocess.run(["node", "-e", script], input=json.dumps(service.lunar_preview_table()),
                            text=True, cwd=STATIC, capture_output=True, check=True, timeout=30)
    results = iter(json.loads(output.stdout))
    calendar = KoreanLunarCalendar()
    for year in range(1900, 2051):
        for month in range(1, 13):
            for leap in (False, True):
                for day in range(1, 31):
                    valid = calendar.setLunarDate(year, month, day, leap)
                    expected = calendar.SolarIsoFormat() if valid else None
                    assert next(results) == expected, (year, month, day, leap)
    assert list(results) == []


@pytest.mark.parametrize("date,leap,solar", [
    ("1987-08-23", False, "1987-10-15"),
    ("2017-05-01", True, "2017-06-24"),
    ("2023-02-30", False, "2023-03-21"),
    ("2023-02-01", True, "2023-03-22"),
])
def test_keyword_matches_legacy_solar_input_without_saving_or_echoing_dates(app, date, leap, solar):
    client = app.test_client()
    headers = {**session(client), "Origin": ORIGIN}
    assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
    before = client.get("/api/session").json
    response = client.post(API, headers=headers, json=lunar(date, leap))
    assert response.status_code == 200 and response.json["computed"]
    assert response.json == client.post(API, headers=headers, json={"birth_date": solar}).json
    assert response.json == client.post(API, headers=headers, json={
        "birth_date": solar, "birth_calendar": "solar", "birth_leap_month": False}).json
    assert client.get("/api/session").json == before
    with app.extensions["harujido_store"].connect() as db:
        dump = "\n".join(db.iterdump())
    for value in (date, solar):
        assert value not in dump and value not in response.text


@pytest.mark.parametrize("payload", [
    lunar("2050-11-19"), lunar("1899-12-30"), lunar("2024-02-01", True),
    lunar("2023-02-30", True), lunar("2023-01-30"), lunar("2020-04-01", "true"),
    {"birth_calendar": "lunar"}, {"birth_date": "1990-03-03", "birth_leap_month": True},
    {**lunar("1987-08-23"), "birth_date_input": "1987-08-23"},
    {**lunar("1987-08-23"), "birth_time": "13:30"},
])
def test_keyword_rejects_invalid_calendar_data_before_chart_calculation(app, monkeypatch, payload):
    def unexpected(*args, **kwargs):
        pytest.fail("Invalid calendar input reached the calculation engine")

    monkeypatch.setattr(service, "calculate_bazi_from_profile", unexpected)
    client = app.test_client()
    result = client.post(API, headers={**session(client), "Origin": ORIGIN}, json=payload)
    assert result.status_code == 400 and result.json["computed"] is False
    assert client.get("/api/session").json["profile"] is None


@pytest.mark.parametrize("path,engine", [
    ("/api/readings/date", "dated_reading"), ("/api/compat", "compatibility"),
    ("/api/readings/concern", "concern_preview"),
])
def test_reading_cannot_mix_a_stale_birth_label_with_another_profile(app, monkeypatch, path, engine):
    app.config["CONCERN_PREVIEW_ENABLED"] = True
    client = app.test_client()
    headers = session(client)
    saved = client.put("/api/profile", headers=headers, json=lunar("1987-08-23"))
    tag = "X-Harujido-State"
    original = {**headers, tag: saved.headers[tag]}
    changed = client.put("/api/profile", headers=headers, json={"birth_date": "1998-05-02"})
    current = {**headers, tag: changed.headers[tag]}
    calls = []
    store = app.extensions["harujido_store"]
    token = client.get_cookie(app.config["COOKIE_NAME"]).value

    def calculate(*args):
        calls.append(True)
        if len(calls) == 2:
            assert store.save(token, saved.json["profile"])
        if len(calls) == 3:
            store.delete(token)
        return {"ok": True, "computed": True, "text": "풀이"}

    monkeypatch.setattr(service, engine, calculate)
    stale = client.post(path, json={}, headers=original)
    assert stale.status_code == 409 and stale.json["error"] == "profile_changed" and not calls
    result = client.post(path, json={}, headers=current)
    assert result.status_code == 200 and result.json["computed"] and tag not in result.headers
    during = client.post(path, json={}, headers=current)
    assert during.status_code == 409 and during.json["error"] == "profile_changed"
    deleted = client.post(path, json={}, headers=original)
    assert deleted.status_code == 401 and deleted.json["error"] == "session_required"
