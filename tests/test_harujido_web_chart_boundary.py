"""Check the complete serialized free chart, including leaks under unrelated keys."""
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone
import json
import random

import pytest

from test_harujido_web import PROFILE, app, session
from harujido_web import chart_boundary, service
from hermes_ext.harujido.natal_markers import evaluate_natal_markers


def objects(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from objects(child)


def markers_with_private_fields(markers):
    markers["interpretation"] = "private-marker-interpretation"
    markers["coverage"]["paid_reading"] = "private-marker-reading"
    for rule in markers["rules"]:
        rule["reflection"] = "private-marker-reflection"
        rule["target_glyph"] = "private-marker-target"
        for evidence in rule["evidence"]:
            evidence["secret_note"] = {"detail": "private-marker-note"}
            evidence["target_kind"] = "private-marker-kind"
    return markers


def add_generated_private_fields(report, rng):
    for obj in list(objects(report)):
        obj[f"future_private_{rng.getrandbits(64):016x}"] = {
            "reading": f"PRIVATE_GENERATED_{rng.getrandbits(64):016x}",
            "children": [rng.randrange(1000), {"private_note": "PRIVATE_GENERATED_CHILD"}],
        }


@pytest.mark.parametrize("kind", ["dayun", "seun"])
def test_generated_free_period_projection_ignores_private_fields_and_row_order(kind):
    # e2aa838: removing fields in the browser cannot protect the HTTP JSON.
    # All 12 selected indices plus no selection, with 8 generated permutations
    # and unknown fields on every object. No engine or projection allowlist is
    # used to decide which period is allowed: it must be the selected index.
    rng = random.Random(0xE2AA838)
    project = getattr(chart_boundary, "free_" + kind)
    rows_key, index_key = ("cycles", "current_index") if kind == "dayun" else ("months", "current_month_index")
    for selected in (None, *range(12)):
        rows = [{"index": i, "is_current": i == selected, "start_year": 2000 + 10 * i,
                 "pillar": "甲子", "pillar_korean": "갑자", "label": f"월 {i + 1}"}
                for i in range(12)]
        clean = {"status": "ready", rows_key: rows, index_key: selected,
                 "start_date": "2000-01-01", "direction_label": "순행", "start_age": 6,
                 "seun": {"year": 2026, "pillar": "丙午", "pillar_korean": "병오"}}
        expected = project(clean)
        assert [row["index"] for row in expected[rows_key]] == ([] if selected is None else [selected])
        for _ in range(8):
            changed = deepcopy(clean)
            rng.shuffle(changed[rows_key])
            add_generated_private_fields(changed, rng)
            before = deepcopy(changed)
            actual = project(changed)
            assert actual == expected
            assert changed == before
            assert "PRIVATE_GENERATED" not in json.dumps(actual)


@pytest.mark.parametrize("empty", [False, True])
def test_generated_ming_projection_cannot_leak_borrowed_or_other_palace_readings(empty):
    # 5ad9ad9: empty Ming prose used to quote stars borrowed from a paid palace.
    # Put Ming in every possible row position and vary every private reading;
    # the free result must depend only on its own main stars and public fields.
    rng = random.Random(0x5AD9AD9)
    own_stars = [] if empty else [{"korean": "자미", "hanja": "紫微", "brightness": "",
                                  "brightness_label": "", "sihua": ""}]
    ming = {"id": "ming", "is_empty": empty, "main_stars": own_stars,
            "borrowed_stars": [], "reading": "합성 명궁 원문"}
    expected = chart_boundary.free_ziwei({"status": "ready", "palaces": [ming]})
    for position in range(12):
        for _ in range(8):
            others = [{"id": f"palace-{i}", "main_stars": [{"korean": "PRIVATE_GENERATED_STAR"}],
                       "reading": "PRIVATE_GENERATED_OTHER"} for i in range(11)]
            rng.shuffle(others)
            source = deepcopy(ming)
            source.update(reading=f"PRIVATE_GENERATED_READING_{rng.getrandbits(64)}",
                          borrowed_stars=[{"korean": "PRIVATE_GENERATED_BORROWED"}],
                          borrowing_note="PRIVATE_GENERATED_NOTE", opposite_palace_name="PRIVATE_GENERATED_PALACE")
            others.insert(position, source)
            report = {"status": "ready", "palaces": others, "limits": ["PRIVATE_GENERATED_LIMIT"]}
            add_generated_private_fields(report, rng)
            before = deepcopy(report)
            actual = chart_boundary.free_ziwei(report)
            assert actual == expected
            assert report == before
            assert "PRIVATE_GENERATED" not in json.dumps(actual)
            assert len(actual["palaces"]) == 1
            assert actual["palaces"][0]["main_stars"] == own_stars


def test_free_natal_markers_projects_all_v4_rule_and_evidence_fields():
    # These synthetic pillars exercise every rule with evidence and also cover
    # missing and invalid pillars.
    charts = (
        dict(year="壬申", month="癸酉", day="庚戌", time="辛巳"),
        dict(year="壬辰", month="丙午", day="乙亥", time="甲子"),
        dict(year="庚寅", month="癸酉", day="乙未", time="庚申"),
        dict(year="丙辰", month="辛未", day="壬午", time="癸酉"),
        dict(year="甲子", month="invalid"),
    )
    rules_with_evidence = set()
    for pillars in charts:
        expected = evaluate_natal_markers(pillars)
        private = markers_with_private_fields(deepcopy(expected))
        assert chart_boundary.free_natal_markers(private) == expected
        rules_with_evidence.update(rule["id"] for rule in expected["rules"] if rule["evidence"])
    assert len(rules_with_evidence) == 34


@pytest.mark.parametrize("birth_time", [PROFILE["birth_time"], ""], ids=["with-time", "unknown-time"])
def test_free_chart_natal_markers_http_boundary(app, monkeypatch, birth_time):
    client = app.test_client()
    headers = session(client)
    profile = {**PROFILE, "birth_time": birth_time}
    assert client.put("/api/profile", headers=headers, json=profile).status_code == 200

    response = client.get("/api/chart", headers=headers)
    assert response.status_code == 200 and response.is_json
    chart = response.get_json()
    expected = evaluate_natal_markers(chart["pillars"])
    assert expected["rule_version"] == "natal-markers-v4"
    assert chart["natal_markers"] == expected

    reading = service.build_natal_marker_reading(expected)
    assert chart["natal_marker_reading"] == chart_boundary.free_natal_marker_reading(reading) == reading
    assert all(set(item) == {"id", "title", "label", "pillar_label", "reading"}
               for group in reading["groups"] for item in group["items"])
    detected = {r["id"] for r in expected["rules"] if r["status"] == "detected"}
    aliases = {"dohwa_year_triad", "dohwa_day_triad", "dohwa_broad_branches", "spirit_yeonsal"}
    card_ids = [item["id"] for group in reading["groups"] for item in group["items"]]
    assert set(card_ids) == (detected - aliases) | ({"dohwa"} if detected & aliases else set())
    if not birth_time:
        assert "시주" in reading["summary"]["parts"]["pillar_focus"]
        assert all("시주" not in item["pillar_label"] for group in reading["groups"] for item in group["items"])
    private = deepcopy(reading)
    for obj in list(objects(private)):
        obj["future_detail"] = "private-marker-future"
    hooks = []

    def build_with_private_fields(markers):
        hooks.append("reading")
        return private

    monkeypatch.setattr(service, "build_natal_marker_reading", build_with_private_fields)

    def evaluate_with_private_fields(pillars):
        hooks.append("markers")
        return markers_with_private_fields(evaluate_natal_markers(pillars))

    monkeypatch.setattr(service, "evaluate_natal_markers", evaluate_with_private_fields)
    app.extensions["harujido_reading_cache"].clear()
    response = client.get("/api/chart", headers=headers)
    assert hooks == ["markers", "reading"]
    assert response.status_code == 200 and response.is_json
    assert response.get_json()["natal_markers"] == expected
    assert "private-marker-" not in response.text


@pytest.mark.parametrize("birth_time", [PROFILE["birth_time"], ""], ids=["with-time", "unknown-time"])
def test_free_natal_relations_http_boundary_and_private_field_stripping(app, monkeypatch, birth_time):
    from hermes_ext.harujido.natal_relations import evaluate_natal_relations

    client = app.test_client()
    headers = session(client)
    assert client.put("/api/profile", headers=headers, json={**PROFILE, "birth_time": birth_time}).status_code == 200

    response = client.get("/api/chart", headers=headers)
    assert response.status_code == 200 and response.is_json
    chart = response.get_json()
    expected = evaluate_natal_relations(chart["pillars"])
    assert expected["rule_version"] == "natal-relations-v1"
    assert chart["natal_relations"] == expected

    def evaluate_with_private_fields(pillars):
        dirty = evaluate_natal_relations(pillars)
        dirty["future_detail"] = "private-relation-top"
        dirty["coverage"]["future_note"] = "private-relation-coverage"
        for item in dirty["items"]:
            item["future_reading"] = "private-relation-item"
        return dirty

    monkeypatch.setattr(service, "evaluate_natal_relations", evaluate_with_private_fields)
    app.extensions["harujido_reading_cache"].clear()
    response = client.get("/api/chart", headers=headers)
    assert response.status_code == 200 and response.is_json
    assert response.get_json()["natal_relations"] == expected
    assert "private-relation-" not in response.text


def test_natal_marker_reading_title_validation_and_projection():
    from harujido_web import app as web_app

    base_item = {"id": "noble_amrok", "label": "암록", "pillar_label": "일터·사회 자리(월주)", "reading": "일터에서는 기록을 찾나요?"}
    payload = {
        "schema_version": 1,
        "rule_version": "natal-marker-reading-v1",
        "summary": {"headline": "제목", "text": "설명",
                    "parts": {"bucket_lead": "a", "pillar_focus": "b", "action_closing": "c"}},
        "groups": [{"id": "nobles", "title": "귀인", "items": [
            {**base_item, "title": "막힐 때 지난 기록부터 찾기"},
            {**base_item, "title": None},
            {**base_item, "title": {"bad": 1}},
            {**base_item, "title": "   "},
            {**base_item},
        ]}],
    }
    projected = chart_boundary.free_natal_marker_reading(payload)
    items = projected["groups"][0]["items"]
    assert items[0]["title"] == "막힐 때 지난 기록부터 찾기"
    assert all("title" not in row for row in items[1:])
    assert web_app._valid_marker_reading({"summary": payload["summary"], "groups": [{"title": "귀인", "items": [items[0], items[4]]}]}) is True
    for bad_title in (None, {"bad": 1}, "", "   ", 123):
        bad = {"summary": payload["summary"], "groups": [{"title": "귀인", "items": [{**base_item, "title": bad_title}]}]}
        assert web_app._valid_marker_reading(bad) is False


@pytest.mark.parametrize("birth_date,birth_time,empty_ming", [
    pytest.param(PROFILE["birth_date"], PROFILE["birth_time"], False, id="ming-with-stars"),
    pytest.param("1990-05-07", "09:30", True, id="empty-ming-with-borrowed-stars"),
])
def test_free_chart_http_boundary(app, monkeypatch, birth_date, birth_time, empty_ming):
    # Capture full engine reports and simulate a new field at every object level.
    full = {}

    def capture(name):
        build = getattr(service, "build_" + name + "_report")

        def wrapper(*args, **kwargs):
            report = build(*args, **kwargs)
            for obj in list(objects(report)):
                obj["future_detail"] = {"action": "private-engine-text"}
            if name == "ziwei":
                # A paid Ming reading may quote a formation in prose.
                next(p for p in report["palaces"] if p["id"] == "ming")["reading"] += " 유료격국본문"
            full[name] = report
            return report

        return wrapper

    for name in ("dayun", "seun", "ziwei"):
        monkeypatch.setattr(service, "build_" + name + "_report", capture(name))

    build_summary = service.build_natal_summary

    def summary_with_private_fields(*args):
        summary = build_summary(*args)
        summary["lines"][0]["detail"] = "private-engine-text"
        for obj in list(objects(summary)):
            obj["future_detail"] = {"action": "private-engine-text"}
        return summary

    monkeypatch.setattr(service, "build_natal_summary", summary_with_private_fields)
    client = app.test_client()
    headers = session(client)
    profile = {**PROFILE, "birth_date": birth_date, "birth_time": birth_time}
    assert client.put("/api/profile", headers=headers, json=profile).status_code == 200
    response = client.get("/api/chart", headers=headers)
    assert response.status_code == 200 and response.is_json
    chart = response.get_json()
    encoded = json.dumps(chart, ensure_ascii=False)
    assert set(chart) == {"ok", "computed", "text", "warnings", "pillars", "elements",
                          "natal_marker_reading", "natal_markers", "natal_profile", "natal_relations",
                          "natal_summary", "dayun", "seun", "ziwei",
                          "premium_intro", "solar_time_correction", "time_frame"}
    correction = chart["solar_time_correction"]
    assert correction["reason"] == "disabled" and correction["applied"] is False
    assert correction["true_solar_time"] is None and correction["longitude"] is None
    intro = chart["premium_intro"]
    assert set(intro) == {"schema_version", "rule_version", "status", "title", "paragraphs", "basis", "reason"}
    assert intro["paragraphs"] == [full["dayun"]["summary"][0]] and intro["basis"] == ""
    frame = chart["time_frame"]
    assert set(frame) == {"next_change_year", "annual"}
    assert set(frame["annual"]) == {"year", "pillar", "pillar_korean", "clash_months", "harmony_months"}
    summary = chart["natal_summary"]
    assert set(summary) == {"schema_version", "rule_version", "headline", "lines", "disclaimer"}
    assert [line["id"] for line in summary["lines"]] == ["strength", "tension", "balance"]
    fields = {"id", "label", "text", "basis"}
    assert [set(line) for line in summary["lines"]] == [fields, fields, fields | {"detail"}]
    assert summary["lines"][-1]["detail"].startswith("용신 규칙은")
    natal = chart["natal_profile"]
    assert set(natal) == {"pillars", "ten_god_counts", "group_counts", "day_master", "day_pillar_nayin"}
    assert set(natal["pillars"]) == set(chart["pillars"])
    assert natal["pillars"]["day"]["stem_ten_god"] == "일간"
    assert sum(natal["group_counts"].values()) == sum(natal["ten_god_counts"].values()) == 7
    dayun, seun, ziwei = chart["dayun"], chart["seun"], chart["ziwei"]
    cycle, = dayun["cycles"]
    month, = seun["months"]
    ming, = ziwei["palaces"]
    assert cycle["is_current"] is True and cycle["start_year"] <= 2026 <= cycle["end_year"]
    assert cycle["index"] == dayun["current_index"]
    assert month["index"] == seun["current_month_index"]
    assert month["is_current"] is True and month["start_date"] <= seun["as_of"] <= month["end_date"]
    assert seun["seun"]["year"] == 2026 and ming["id"] == "ming"

    forbidden = {"action", "practice", "reflection", "caution", "interpretation", "month_practice",
                 "next_seun", "current_daxian", "opposite_palace_id", "body_palace_id", "body_palace_name",
                 "aux_stars", "natal_lu_star", "soul_star", "body_star"}
    for report in (dayun, seun, ziwei):
        for obj in objects(report):
            assert not forbidden.intersection(obj)

    # A second timeline under any alias (including outside these three reports)
    # must not bypass the period limits.
    assert [obj for obj in objects(chart) if "start_year" in obj] == [cycle]
    assert [obj for obj in objects(chart) if "start_date" in obj and "label" in obj] == [month]

    private_text = ["private-engine-text", "유료격국본문", "opposite_palace_name", "borrowed_stars", "borrowing_note"]
    assert all({"formations", "aux_star_details", "natal_sihua"}.isdisjoint(obj) for obj in objects(chart))
    formations = full["ziwei"]["formations"]
    paid_rules = [rule for rule in formations["rules"] if rule["scope"] == "multi_palace"]
    assert len(paid_rules) == 13
    assert all({"conditions", "grade_hint", "palace_extras"}.isdisjoint(obj) for obj in objects(chart))
    private_text.extend(rule["source"] for rule in paid_rules)
    private_text.append(formations["rule_version"])
    private_text.extend(rule[key] for rule in paid_rules for key in ("id", "label", "hanja"))
    private_text.extend(("자부동궁", "자부조원", "화탐", "령탐"))
    assert ming["is_empty"] is empty_ming
    if empty_ming:
        original = next(p for p in full["ziwei"]["palaces"] if p["id"] == "ming")
        assert original["opposite_palace_name"] == "천이궁" and original["borrowed_stars"]
        assert ming["main_stars"] == []
        assert ming["reading"] == "명궁은 주성이 없는 공궁이에요. 기본 배치와 간지 정보를 함께 보여 드려요."
        private_text.extend((original["reading"], original["borrowing_note"]))
        for star in original["borrowed_stars"]:
            private_text.extend((star["korean"], star["hanja"]))

    for report in (full["dayun"], full["seun"]):
        private_text.extend(report[key] for key in forbidden if isinstance(report.get(key), str))
        private_text.append(report["summary"][-1])  # next cycle or year
    excluded = [p for p in full["ziwei"]["palaces"] if p["id"] != "ming"]
    assert len(excluded) == 11
    # These system/clock names and Saju markers contain the same syllables as
    # Ziwei stars. Check for all other occurrences across the entire response.
    star_text = encoded
    for term in ("자미두수", "진태양시", "문곡귀인", "文曲貴人", "문창귀인", "文昌貴人"):
        star_text = star_text.replace(term, "")
    for palace in excluded:
        private_text.extend((palace["id"], palace["name"], palace["hanja"], palace["reading"], palace["reflection"]))
        for star in palace["main_stars"]:
            assert star["hanja"] not in star_text and star["korean"] not in star_text
        for star in palace["aux_stars"]:
            assert star not in star_text
    for text in private_text:
        assert text and text not in encoded


def test_solar_correction_exposes_only_owner_basis_and_changed_pillar_labels(app, monkeypatch):
    client = app.test_client()
    headers = session(client)
    profile = {**PROFILE, "birth_time": "13:10", "use_true_solar_time": True, "solar_longitude": 126.98}
    assert client.put("/api/profile", headers=headers, json=profile).status_code == 200
    calculate = service.calculate_bazi_from_profile

    def with_future_fields(*args, **kwargs):
        result = calculate(*args, **kwargs)
        for obj in list(objects(result.solar_time_correction)) + [result.time_basis]:
            obj["future_detail"] = "private-engine-text"
        return result

    monkeypatch.setattr(service, "calculate_bazi_from_profile", with_future_fields)
    response = client.get("/api/chart")
    assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
    assert "private-engine-text" not in response.text
    chart = response.json
    correction = chart["solar_time_correction"]
    assert set(correction) == {
        "applied", "reason", "civil_time", "true_solar_time", "longitude", "standard_meridian",
        "longitude_offset_minutes", "equation_of_time_minutes", "total_offset_minutes",
        "daylight_saving_minutes", "pillars_changed", "pillar_changes",
    }
    assert correction["applied"] is True and correction["pillars_changed"] is True
    assert correction["longitude_offset_minutes"] == pytest.approx(-32.08)
    assert set(correction["pillar_changes"]) == {"hour"}
    assert correction["pillar_changes"]["hour"] == {"before": "丁未", "after": "丙午"}
    assert chart["pillars"]["time"] == "丙午"
    assert len(chart["dayun"]["cycles"]) == len(chart["seun"]["months"]) == len(chart["ziwei"]["palaces"]) == 1
    assert app.test_client().get("/api/chart").status_code == 401


def test_before_first_cycle_has_no_substitute_period(app):
    app.config["NOW"] = datetime(1990, 5, 18, tzinfo=timezone.utc)
    client = app.test_client()
    headers = session(client)
    assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
    response = client.get("/api/chart", headers=headers)
    assert response.status_code == 200
    dayun = response.json["dayun"]
    assert dayun["status"] == "ready" and dayun["current_index"] is None
    assert dayun["cycles"] == [] and "다음 대운" not in " ".join(dayun["summary"])


@pytest.mark.parametrize("status", ["insufficient_input", "unavailable", "empty_cycles"])
def test_missing_calculations_do_not_expose_fallback_readings(app, monkeypatch, status):
    profile = PROFILE
    if status == "insufficient_input":
        profile = {**PROFILE, "birth_time": ""}
    elif status == "unavailable":
        calculate = service.calculate_bazi_from_profile

        def missing_periods(*args, **kwargs):
            return replace(calculate(*args, **kwargs), dayun=None, seun=None)

        monkeypatch.setattr(service, "calculate_bazi_from_profile", missing_periods)
        monkeypatch.setattr(service, "calculate_ziwei_chart", lambda **kwargs: None)
    else:
        build = service.build_dayun_report

        def empty_cycles(*args, **kwargs):
            return {**build(*args, **kwargs), "cycles": [], "start_date": ""}

        monkeypatch.setattr(service, "build_dayun_report", empty_cycles)

    client = app.test_client()
    headers = session(client)
    assert client.put("/api/profile", headers=headers, json=profile).status_code == 200
    response = client.get("/api/chart", headers=headers)
    assert response.status_code == 200 and response.json["computed"]
    dayun, seun, ziwei = (response.json[key] for key in ("dayun", "seun", "ziwei"))
    expected = "unavailable" if status == "empty_cycles" else status
    assert dayun["status"] == expected and dayun["reason"]
    assert dayun["cycles"] == [] and dayun["current_index"] is None and dayun["summary"] == []
    assert response.json["premium_intro"]["status"] == "unavailable"
    assert response.json["time_frame"]["next_change_year"] is None
    assert response.json["time_frame"]["annual"]["year"] == 2027
    if status != "empty_cycles":
        assert ziwei["status"] == expected and ziwei["palaces"] == [] and ziwei["reason"]
    if status == "unavailable":
        assert seun["status"] == "unavailable" and seun["reason"]
        assert seun["seun"] is None and seun["months"] == [] and seun["summary"] == []
    for obj in objects([dayun, seun, ziwei]):
        assert {"interpretation", "action", "caution", "practice", "month_practice", "reflection",
                "formations", "aux_stars", "aux_star_details", "natal_sihua", "natal_lu_star"}.isdisjoint(obj)


@pytest.mark.parametrize("day,time,longitude,solar,dst", [
    ("2020-07-01", "23:45", 128.5, False, False),
    ("2020-07-01", "23:45", 128.5, True, False),
    ("2020-07-01", "23:15", 128.5, True, False),
    ("2020-07-01", "00:15", 128.5, True, False),
    ("1988-07-01", "00:05", 127, True, True),
])
def test_free_ziwei_clock_limits(app, day, time, longitude, solar, dst):
    client = app.test_client()
    profile = dict(PROFILE, birth_date=day, birth_time=time, timezone="Asia/Seoul",
                   use_true_solar_time=solar)
    if solar:
        profile["solar_longitude"] = longitude
    assert client.put("/api/profile", headers=session(client), json=profile).status_code == 200
    response = client.get("/api/chart")
    assert response.status_code == 200
    report = response.json["ziwei"]
    assert report["status"] == "ready"
    basis, limits = report["basis"], " ".join(report["limits"])
    assert len(report["limits"]) == 5 and "권2 묘왕표" in limits
    assert ("true_solar_time" in basis) == solar
    assert ("서머타임" in basis) == ("서머타임" in limits) == dst
    assert ("진태양시 보정 후 야자시" in limits) == solar
    if solar:
        assert "적용하지 않았습니다" not in limits
        assert ("당시 서머타임을 반영했습니다." if dst else "진태양시·경도 보정을 적용했습니다.") in limits
        assert "(1시간)" not in limits
    else:
        assert "진태양시·경도 보정은 적용하지 않았습니다." in limits
    assert all(value not in basis + limits for value in (day, time, str(longitude)))


def test_free_ziwei_half_hour_dst_notice_names_no_duration(app):
    client = app.test_client()
    profile = dict(PROFILE, birth_date="2020-01-15", birth_time="12:00", timezone="Australia/Lord_Howe",
                   use_true_solar_time=True, solar_longitude=159.08)
    assert client.put("/api/profile", headers=session(client), json=profile).status_code == 200
    response = client.get("/api/chart")
    assert response.status_code == 200
    assert response.json["solar_time_correction"]["daylight_saving_minutes"] == 30.0
    report = response.json["ziwei"]
    limits = " ".join(report["limits"])
    assert report["status"] == "ready"
    assert "당시 서머타임을 반영했습니다." in limits and "(1시간)" not in limits
    assert "159.08" not in str(report)


def test_free_ziwei_discards_untrusted_clock_details():
    result = chart_boundary.free_ziwei(dict(palaces=[], limits=["PRIVATE"],
        basis="iztro_12palaces_true_solar_time (서머타임 PRIVATE 128.5)"))
    assert "PRIVATE" not in str(result) and "128.5" not in str(result)
