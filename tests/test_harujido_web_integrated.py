"""Integrated natal HTTP boundary; synthetic inputs and isolated SQLite only."""
import gzip
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from test_harujido_web import app as base_app, session, PROFILE
from harujido_web import service


LOCATED = {**PROFILE, "birthplace_text": "가상 출생 도시", "latitude": 37.5665, "longitude": 126.9780}


@pytest.fixture
def app(base_app):
    # Only these opt-in contracts enable the reserved features. Free web tests
    # keep the application's default-off configuration.
    base_app.config.update(INTEGRATED_ENABLED=True, BIRTH_LOCATION_ENABLED=True)
    return base_app


def registered(app, profile=LOCATED):
    client = app.test_client()
    headers = session(client)
    assert client.put("/api/profile", headers=headers, json=profile).status_code == 200
    return client, headers


def test_integrated_reading_negotiates_gzip_without_caching(app, monkeypatch):
    client, _ = registered(app)
    monkeypatch.setattr(service, "integrated", lambda profile: {"computed": True, "text": "통합 성향"})
    path = "/api/readings/integrated"
    plain = client.get(path, headers={"Accept-Encoding": "gzip;q=0"})
    compressed = client.get(path, headers={"Accept-Encoding": "gzip"})
    assert "Content-Encoding" not in plain.headers
    assert compressed.headers["Content-Encoding"] == "gzip"
    assert "Accept-Encoding" in plain.vary and "Accept-Encoding" in compressed.vary
    assert compressed.headers["Cache-Control"] == "no-store"
    assert gzip.decompress(compressed.data) == plain.data


@pytest.mark.parametrize("location", [
    {"latitude": 1}, {"longitude": 1}, {"latitude": 1, "longitude": None},
    {"latitude": "37", "longitude": 127}, {"latitude": True, "longitude": 127},
    {"latitude": [], "longitude": 127}, {"latitude": 37, "longitude": {}},
    {"latitude": 90.0001, "longitude": 0}, {"latitude": -90.0001, "longitude": 0},
    {"latitude": 0, "longitude": 180.0001}, {"latitude": 0, "longitude": -180.0001},
    {"latitude": float("nan"), "longitude": 0},
    {"latitude": 0, "longitude": float("inf")},
    {"latitude": 10 ** 1000, "longitude": 0},
    {"birthplace_text": None}, {"birthplace_text": "x" * 81},
    {"birthplace_text": "city\nother"}, {"user_id": "other"},
])
def test_invalid_location_preserves_existing_profile(app, location):
    client, headers = registered(app)
    before = client.get("/api/session").json["profile"]
    response = client.put("/api/profile", headers=headers, json={**PROFILE, **location})
    assert response.status_code == 400
    assert client.get("/api/session").json["profile"] == before


@pytest.mark.parametrize("lat,lon", [(0, 0), (-90, -180), (90, 180), (37.5665, 126.978)])
def test_coordinates_and_unicode_roundtrip_and_explicit_removal(app, lat, lon):
    profile = {**LOCATED, "birthplace_text": "가상 도시 · São Paulo", "latitude": lat, "longitude": lon}
    client, headers = registered(app, profile)
    saved = client.get("/api/session").json["profile"]
    assert (saved["latitude"], saved["longitude"]) == (lat, lon)
    assert saved["birthplace_text"] == profile["birthplace_text"]
    assert json.loads(json.dumps(saved, ensure_ascii=False)) == saved
    client.put("/api/profile", headers=headers, json=PROFILE)
    saved = client.get("/api/session").json["profile"]
    assert not set(saved) & {"latitude", "longitude", "birthplace_text"}


@pytest.mark.parametrize("extra", [{}, {"latitude": None, "longitude": None}, {"birthplace_text": "서울"}])
def test_old_profile_and_city_label_never_guess_coordinates(app, extra):
    client, _ = registered(app, {**PROFILE, **extra})
    saved = client.get("/api/session").json["profile"]
    assert "latitude" not in saved and "longitude" not in saved


def test_report_requires_session_profile_and_cannot_select_another_owner(app, monkeypatch):
    seen = []
    def report(profile):
        seen.append(profile.copy())
        return {"ok": True, "computed": True, "kind": "integrated", "text": "synthetic report"}
    monkeypatch.setattr(service, "integrated", report)
    client = app.test_client()
    assert client.get("/api/readings/integrated").status_code == 401
    headers = session(client)
    assert client.get("/api/readings/integrated").status_code == 409
    assert not seen
    client.put("/api/profile", headers=headers, json=LOCATED)
    other, _ = registered(app, {**PROFILE, "birth_date": "1990-05-15"})
    response = client.get("/api/readings/integrated?user_id=other&birth_date=1990-05-15")
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    assert seen[0]["birth_date"] == LOCATED["birth_date"]
    other.get("/api/readings/integrated")
    assert seen[1]["birth_date"] == "1990-05-15"
    token = client.get_cookie("harujido_session").value
    client.delete("/api/profile", headers=headers)
    client.set_cookie("harujido_session", token)
    assert client.get("/api/readings/integrated").status_code == 401
    assert len(seen) == 2


def test_all_failed_report_has_no_success_status_and_exceptions_are_private(app, monkeypatch):
    client, _ = registered(app)
    monkeypatch.setattr(service, "integrated", lambda _: {"ok": False, "computed": False, "text": "계산 불가"})
    response = client.get("/api/readings/integrated")
    assert response.status_code == 503 and response.json["computed"] is False
    def broken(_):
        raise RuntimeError("secret-profile-marker /private/location")
    monkeypatch.setattr(service, "integrated", broken)
    response = client.get("/api/readings/integrated")
    assert response.status_code == 500 and response.json["computed"] is False
    assert "secret-profile-marker" not in response.text and "/private/location" not in response.text


def test_real_report_is_natal_provenanced_private_and_not_persisted(app):
    client, _ = registered(app)
    before = Path(app.config["WEB_STORE"]).read_bytes()
    response = client.get("/api/readings/integrated")
    assert response.status_code == 200
    report = response.json
    assert report["computed"] and report["scope"] == "natal" and report["schema_version"] == 1
    assert [m["method"] for m in report["methods"]] == ["bazi", "ziwei", "western", "vedic", "qimen"]
    from hermes_ext.harujido.reading_narrative import report_title
    assert report["title"] == report_title(report["methods"]) and report["used_count"] >= 2
    assert client.get("/api/qimen").status_code == 404
    ids = {e["id"] for e in report["evidence"]}
    claims = [c for t in report["themes"] for c in t["claims"]]
    assert claims and ids
    assert all(c["rule_id"] and c["time_scope"] == "natal" and c["evidence_ids"]
               and set(c["evidence_ids"]) <= ids for c in claims)
    body = json.dumps(report, ensure_ascii=False)
    for private in (PROFILE["birth_date"], LOCATED["birthplace_text"], "37.5665", "126.978"):
        assert private not in body
    name = PROFILE["display_name"]
    closings = {c["id"]: c["closing"] for c in report["chapters"]}
    scrubbed = json.loads(body)
    assert scrubbed["lead"].pop("kicker") == f"{name}님의 한 줄 요약"
    assert scrubbed["lead"].pop("analogy").startswith(f"{name}님의 ")
    fact = scrubbed["lead"].pop("personal_fact")
    assert "임오" in fact
    assert fact not in report["text"] and all(fact not in text for text in report["summary"])
    intro = scrubbed["chapters"][0]
    assert f"{name}님이 " in intro.pop("paragraphs")[0]
    assert f"{name}님이 " in intro.pop("paragraph_blocks")[0]["text"]
    assert f"{name}님의 " in scrubbed["chapters"][-1].pop("closing")
    assert name not in json.dumps(scrubbed, ensure_ascii=False)
    assert name not in report["text"] and "님" not in report["text"]
    assert all(name not in text and "님" not in text for text in report["summary"])
    assert closings["temperament"] and name not in closings["temperament"]
    assert json.loads(body) == report
    assert Path(app.config["WEB_STORE"]).read_bytes() == before


def test_unknown_time_does_not_become_midnight_in_new_report(app):
    client, _ = registered(app, {**PROFILE, "birth_time": ""})
    response = client.get("/api/readings/integrated")
    report = response.json
    assert response.status_code == 200 and report["computed"]  # Bazi partial is usable
    methods = {m["method"]: m for m in report["methods"]}
    assert methods["bazi"]["used_in_reading"]
    assert all(not methods[m]["used_in_reading"] for m in ("ziwei", "western", "vedic", "qimen"))
    assert "출생시각을 몰라서" in methods["qimen"]["reason"]
    assert all(c["method"] == "bazi" for t in report["themes"] for c in t["claims"])
    assert "임오(壬午)일이고" in report["lead"]["personal_fact"]
    chart = client.get("/api/chart").json
    assert chart["dayun"]["cycles"] == [] and "출생시각" in chart["dayun"]["reason"]
    assert chart["time_frame"]["next_change_year"] is None and chart["time_frame"]["annual"]["clash_months"]


def test_unconfirmed_day_has_no_personal_fact():
    from hermes_ext.harujido.integrated_report import _personal_fact

    pillars = {"year": "戊辰", "month": "甲子", "time": "甲子"}
    assert _personal_fact(pillars, time_known=True) is None
    assert _personal_fact({**pillars, "day": "甲丑"}, time_known=True) is None


def test_same_day_pillar_uses_confirmed_month_to_distinguish_offline_readings(app, tmp_path, monkeypatch):
    monkeypatch.setenv("HARUJIDO_EPHEMERIS_PATH", str(tmp_path / "absent.bsp"))
    leads = []
    for birth_date, month, korean in (("1986-07-14", "乙未", "을미"), ("1986-09-12", "丁酉", "정유")):
        profile = {**LOCATED, "birth_date": birth_date, "birth_time": "", "gender": "female"}
        client, _ = registered(app, profile)
        response = client.get("/api/readings/integrated")
        assert response.status_code == 200
        report = response.json
        chart = client.get("/api/chart").json
        assert report["used_count"] == 1
        assert len(report["chapters"]) == 6
        assert [c["number"] for c in report["chapters"]] == [1, 2, 3, 4, 5, 6]
        assert [c["id"] for c in report["chapters"] if c["group"] == "themes"] == ["temperament", "relationships", "work"]
        assert [c["paragraph_blocks"][0]["headline"] for c in report["chapters"]
                if c["group"] == "themes"] == ["꾸준함"] * 3
        assert report["chapters"][0]["paragraphs"][0].startswith("세 장면에서 ")
        assert "돈과 시간은 계산 근거가 없어 뺐어요." in report["lead"]["analogy"]
        assert chart["pillars"]["day"] == "己未" and chart["pillars"]["month"] == month
        lead = report["lead"]
        fact = lead["personal_fact"]
        assert korean in fact and "기미(己未)" in fact and "흙을 뜻해요" in fact
        assert all(private not in fact for private in (birth_date, profile["display_name"]))
        assert fact not in report["text"] and all(fact not in text for text in report["summary"])
        leads.append(lead)
    assert leads[0]["conclusion"] == leads[1]["conclusion"]
    assert leads[0]["personal_fact"] != leads[1]["personal_fact"]


def test_shichen_term_crossing_defers_dayun_fields_and_uncertain_pillars(app):
    app.config["NOW"] = datetime(2026, 12, 7, 3, tzinfo=timezone.utc)
    profile = {**LOCATED, "birth_date": "1992-02-04", "gender": "female"}
    readings = []
    for time, precision in (("21:01", "exact"), ("22:00", "shichen"), ("22:59", "exact")):
        client, _ = registered(app, {**profile, "birth_time": time, "birth_time_precision": precision})
        chart = client.get("/api/chart")
        integrated = client.get("/api/readings/integrated")
        assert chart.status_code == integrated.status_code == 200
        assert client.get("/api/chart").data == chart.data
        readings.append((chart.json, integrated.json["lead"]["personal_fact"]))
    (before, before_fact), (crossing, crossing_fact), (after, after_fact) = readings
    assert [before["dayun"]["direction"], after["dayun"]["direction"]] == ["forward", "reverse"]
    assert before["dayun"]["cycles"] != after["dayun"]["cycles"]
    for exact in (before, after):
        assert "shichen_boundary_notice" not in exact
        assert exact["time_frame"]["next_change_year"] == 2032
        assert exact["premium_intro"]["status"] == "ready"
    assert crossing["dayun"]["direction"] == before["dayun"]["direction"]
    assert crossing["dayun"]["cycles"] == before["dayun"]["cycles"]
    assert crossing["dayun"]["start_date"] == "1992-02-08"
    assert crossing["shichen_boundary_notice"] in crossing["warnings"]
    assert crossing["time_frame"]["annual"] == before["time_frame"]["annual"] == after["time_frame"]["annual"]
    assert crossing["seun"] == before["seun"] == after["seun"]
    assert crossing["time_frame"]["next_change_year"] is None
    preview = crossing["premium_intro"]
    assert preview["status"] == "unavailable" and preview["paragraphs"] == []
    assert preview["reason"] == "시진 안에 절입이 있어 대운 미리보기를 보류했어요."
    assert "신미년 신축월" in before_fact and "임신년 임인월" in after_fact
    assert "경술(庚戌)일 정해시" in crossing_fact
    assert all(label not in crossing_fact for label in ("신미년", "임신년", "신축월", "임인월"))


@pytest.mark.parametrize("position,profiles,labels,next_years,same_verdict", [
    ("time", (("1988-12-30", "00:30"), ("1988-12-30", "02:30")), ("갑자시", "을축시"), (2036, 2036), True),
    ("year", (("1978-12-23", "08:30"), ("1968-12-15", "08:30")), ("무오년", "무신년"), (2034, 2031), True),
    ("year", (("1978-12-23", "12:30"), ("1968-12-15", "12:30")), ("무오년", "무신년"), (2034, 2031), False),
])
def test_one_different_confirmed_pillar_distinguishes_profiles_with_same_top_poles(
    app, tmp_path, monkeypatch, position, profiles, labels, next_years, same_verdict,
):
    monkeypatch.setenv("HARUJIDO_EPHEMERIS_PATH", str(tmp_path / "absent.bsp"))
    app.config["NOW"] = datetime(2026, 12, 7, 3, tzinfo=timezone.utc)
    results = []
    for (birth_date, birth_time), label in zip(profiles, labels, strict=True):
        profile = {**LOCATED, "birth_date": birth_date, "birth_time": birth_time, "gender": "female",
                   "birth_calendar": "solar", "latitude": 37.57, "longitude": 126.98, "use_true_solar_time": False}
        client, _ = registered(app, profile)
        response = client.get("/api/readings/integrated")
        chart = client.get("/api/chart")
        assert response.status_code == chart.status_code == 200
        report = response.json
        assert report["used_count"] == 2
        fact = report["lead"]["personal_fact"]
        assert label in fact and "기미(己未)일" in fact and "흙을 뜻해요" in fact
        assert all(private not in fact for private in (birth_date, birth_time, profile["display_name"]))
        assert fact not in report["text"] and all(fact not in text for text in report["summary"])
        top_poles = []
        for c in report["chapters"]:
            if c["group"] == "themes":
                b = c["paragraph_blocks"][0]
                # In a two-system fixture one single vote and one split have no majority.
                raw_pole = b["top_pole"]
                if b["mode"] == "divided":
                    assert raw_pole is None and b["headline"] == "여러 방향"
                    claims = next(t["claims"] for t in report["themes"] if t["id"] == c["id"])
                    singles = {card["system"] for card in c["paragraph_blocks"] if card["role"] == "evidence"}
                    method, = ("bazi" if system == "saju" else system for system in singles)
                    raw_pole, = {claim["pole"] for claim in claims if claim["method"] == method}
                top_poles.append((raw_pole, b["headline"]))
                if b["top_pole"] is not None:
                    assert b["top_count"] * 2 > b["system_count"]
                    assert b["headline"] != "갈림" and not b["headline"].endswith(" 쪽")
                    assert not b["reading"].endswith("편에 가까워요.")
                elif b["mode"] == "tie":
                    assert b["headline"] == "갈림"
                    options = b["tie_options"]
                    named = b["reading"] if len(options) == 2 else b["basis_line"]
                    assert all(opt["label"] in named for opt in options)
        results.append((report["lead"], top_poles, chart.json["pillars"], chart.json["time_frame"]))

    (left, left_poles, left_pillars, left_frame), (right, right_poles, right_pillars, right_frame) = results
    assert [pole for pole, _ in left_poles] == [pole for pole, _ in right_poles]
    assert (left_poles == right_poles) is same_verdict
    assert (left["conclusion"] == right["conclusion"]) is same_verdict
    assert left["personal_fact"] != right["personal_fact"]
    assert [key for key in left_pillars if left_pillars[key] != right_pillars[key]] == [position]
    assert left_frame["annual"] == right_frame["annual"]
    assert (left_frame["next_change_year"], right_frame["next_change_year"]) == next_years
    if next_years[0] == next_years[1]:
        assert left_frame == right_frame


def test_equal_real_chapter_conclusions_yield_different_facts_and_time_frames(app, tmp_path, monkeypatch):
    # Exercise the offline pair in core CI. The browser check also covers a
    # different matching pair with DE440s and all five methods enabled.
    monkeypatch.setenv("HARUJIDO_EPHEMERIS_PATH", str(tmp_path / "absent.bsp"))
    app.config["NOW"] = datetime(2026, 12, 7, 3, tzinfo=timezone.utc)
    profiles = [
        {**LOCATED, "gender": "female", "latitude": 37.57, "longitude": 126.98,
         "birth_date": date, "birth_time": time}
        for date, time in (("1982-04-18", "21:57"), ("1985-10-29", "11:27"))
    ]
    leads, frames = [], []
    for profile, pillar, korean in zip(profiles, ("辛未", "辛丑"), ("신미", "신축"), strict=True):
        client, _ = registered(app, profile)
        report = client.get("/api/readings/integrated").json
        chart = client.get("/api/chart").json
        assert report["used_count"] == 2
        assert [c["paragraph_blocks"][0]["headline"] for c in report["chapters"]
                if c["group"] == "themes"] == ["여러 방향", "여러 방향", "여러 방향", "갈림"]
        assert report["lead"]["pole"] is None and "평소엔" not in report["lead"]["conclusion"]
        assert chart["pillars"]["day"] == pillar and korean in report["lead"]["personal_fact"]
        assert report["lead"]["personal_fact"] not in report["text"] and "time_frame" not in report
        leads.append(report["lead"])
        frames.append(chart["time_frame"])
    assert leads[0]["conclusion"] == leads[1]["conclusion"]
    assert leads[0]["personal_fact"] != leads[1]["personal_fact"]
    assert frames[0]["next_change_year"] != frames[1]["next_change_year"]
    assert frames[0]["annual"]["clash_months"] != frames[1]["annual"]["clash_months"]
    assert frames[0]["annual"]["harmony_months"] != frames[1]["annual"]["harmony_months"]


def test_solar_day_change_reaches_daily_and_integrated_without_private_clock(app):
    profile = {**PROFILE, "birth_time": "00:10", "solar_longitude": 126.98, "use_true_solar_time": True}
    client, _ = registered(app, profile)
    chart = client.get("/api/chart").json
    clock = chart["solar_time_correction"]
    day = chart["pillars"]["day"]
    assert clock["pillar_changes"]["day"]["after"] == day

    daily = client.get("/api/readings/today").json
    assert daily["reading"]["day_master"] == day[0]
    assert daily["reading"]["birth_time_basis"]["true_solar_time"] is True

    report = client.get("/api/readings/integrated").json
    bazi = next(method for method in report["methods"] if method["method"] == "bazi")
    assert "경도와 균시차로 보정한 진태양시" in bazi["calculation_basis"]
    evidence = {row["id"]: row["value"] for row in report["evidence"]}
    assert evidence["bazi.day_0"].startswith(day[0]) and evidence["bazi.day_1"].startswith(day[1])
    assert day in report["lead"]["personal_fact"]
    from harujido_web.time_frame import annual_contacts
    assert chart["time_frame"]["annual"] == annual_contacts(day)
    assert chart["time_frame"]["annual"] != annual_contacts(clock["pillar_changes"]["day"]["before"])
    # The integrated share card renders this report verbatim.
    for private in (profile["birth_time"], profile["birth_date"], str(profile["solar_longitude"]), clock["true_solar_time"]):
        assert private not in report["text"]


def test_integrated_metric_is_fixed_label_and_share_label_remains_restricted(app):
    client, headers = registered(app)
    event = {"event": "reading_viewed", "view": "integrated"}
    assert client.post("/api/events", headers=headers, json=event).status_code == 202
    assert client.post("/api/events", headers=headers, json={**event, "text": "report"}).status_code == 400
    assert client.post("/api/events", headers=headers,
                       json={"event": "share_handoff", "view": "integrated"}).status_code == 400
