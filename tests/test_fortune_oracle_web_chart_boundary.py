"""Check the complete serialized free chart, including leaks under unrelated keys."""
from datetime import datetime, timezone
import json

from test_fortune_oracle_web import PROFILE, app, session
from fortune_web import service


def objects(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from objects(child)
    elif isinstance(value, list):
        for child in value:
            yield from objects(child)


def test_free_chart_http_boundary(app, monkeypatch):
    # Capture full engine reports and simulate a new field at every object level.
    full = {}

    def capture(name):
        build = getattr(service, "build_" + name + "_report")

        def wrapper(*args, **kwargs):
            report = build(*args, **kwargs)
            for obj in list(objects(report)):
                obj["future_detail"] = {"action": "private-engine-text"}
            full[name] = report
            return report

        return wrapper

    for name in ("dayun", "seun", "ziwei"):
        monkeypatch.setattr(service, "build_" + name + "_report", capture(name))

    client = app.test_client()
    headers = session(client)
    assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
    response = client.get("/api/chart", headers=headers)
    assert response.status_code == 200 and response.is_json
    chart = response.get_json()
    encoded = json.dumps(chart, ensure_ascii=False)
    assert set(chart) == {"ok", "computed", "text", "warnings", "pillars", "elements",
                          "natal_markers", "dayun", "seun", "ziwei"}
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
                 "next_seun", "current_daxian", "opposite_palace_id", "body_palace_id"}
    for report in (dayun, seun, ziwei):
        for obj in objects(report):
            assert not forbidden.intersection(obj)

    # A second timeline under any alias (including outside these three reports)
    # must not bypass the period limits.
    assert [obj for obj in objects(chart) if "start_year" in obj] == [cycle]
    assert [obj for obj in objects(chart) if "start_date" in obj and "label" in obj] == [month]

    private_text = ["private-engine-text"]
    for report in (full["dayun"], full["seun"]):
        private_text.extend(report[key] for key in forbidden if isinstance(report.get(key), str))
        private_text.append(report["summary"][-1])  # next cycle or year
    excluded = [p for p in full["ziwei"]["palaces"] if p["id"] != "ming"]
    assert len(excluded) == 11
    for palace in excluded:
        private_text.extend((palace["id"], palace["reading"], palace["reflection"]))
    for text in private_text:
        assert text and text not in encoded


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
