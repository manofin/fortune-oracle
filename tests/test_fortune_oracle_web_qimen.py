"""Anonymous question-time API contracts, using synthetic golden board timestamps."""
from copy import deepcopy
from datetime import datetime
import json
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from test_fortune_oracle_web_feature_flags import make_app
from fortune_web import chart_boundary, service
from hermes_ext.fortune_oracle import qimen_chaibu
from hermes_ext.fortune_oracle.solar_terms import SOLAR_TERMS, SolarTermInstant


GOLDEN = json.loads((Path(__file__).parent / "fixtures/qimen_golden_v1.json").read_text())
GOLDEN_FIELDS = (
    "dun", "ju", "yuan", "jie_qi", "four_pillars", "xun_shou",
    "zhi_fu_star", "zhi_fu_palace", "zhi_shi_door", "zhi_shi_palace",
    "horse_branch", "horse_palace", "void_branches", "void_palaces",
)
READY_FIELDS = {
    *GOLDEN_FIELDS, "schema_version", "rule_version", "status", "basis_note", "solar_term_source",
    "conventions", "reference_time_kst", "next_shichen_start_kst", "pai_ju",
}


def pin_solar_term(monkeypatch, name):
    # Only the astronomical observation is supplied. The engine still derives
    # the four pillars from Seoul civil time and constructs the entire board.
    term = next(term for term in SOLAR_TERMS if term.hanja == name)
    monkeypatch.setattr(qimen_chaibu, "current_solar_term", lambda local: SolarTermInstant(term, local))


@pytest.mark.parametrize("setting", [None, "0", "true"])
def test_disabled_qimen_returns_404_before_calculation(make_app, monkeypatch, setting):
    if setting is None:
        monkeypatch.delenv("FORTUNE_WEB_QIMEN_ENABLED", raising=False)
    else:
        monkeypatch.setenv("FORTUNE_WEB_QIMEN_ENABLED", setting)
    app = make_app()
    assert app.config["QIMEN_ENABLED"] is False

    def forbidden(*args, **kwargs):
        pytest.fail("A disabled route called the report engine")

    monkeypatch.setattr(service, "build_qimen_now_report", forbidden)
    response = app.test_client().get("/api/qimen")
    assert response.status_code == 404 and response.json["error"] == "feature_unavailable"


@pytest.mark.parametrize(("case_id", "dun"), [("QMV1-01", "阳遁"), ("QMV1-07", "阴遁")])
def test_anonymous_qimen_matches_adopted_golden_board(make_app, monkeypatch, case_id, dun):
    case = next(case for case in GOLDEN["cases"] if case["id"] == case_id)
    assert case["status"] == "adopted"
    expected = case["source_outputs"][case["expected_source"]]
    assert expected["dun"] == dun
    now = datetime.fromisoformat(case["timestamp"])
    pin_solar_term(monkeypatch, expected["jie_qi"])
    monkeypatch.setenv("FORTUNE_WEB_QIMEN_ENABLED", "1")
    response = make_app(NOW=now).test_client(use_cookies=False).get("/api/qimen")

    assert response.status_code == 200 and response.is_json
    assert "Set-Cookie" not in response.headers
    assert response.headers["Cache-Control"] == "no-store"
    payload = response.get_json()
    assert set(payload) == READY_FIELDS
    assert payload["status"] == "ready"
    assert payload["reference_time_kst"] == now.astimezone(ZoneInfo("Asia/Seoul")).isoformat()
    assert {field: payload[field] for field in GOLDEN_FIELDS} == {
        field: expected[field] for field in GOLDEN_FIELDS
    }


def test_private_fields_are_stripped_before_serialization(make_app, monkeypatch):
    now = datetime.fromisoformat("2024-02-04T16:45:00+09:00")
    pin_solar_term(monkeypatch, "大寒")
    original = service.build_qimen_now_report(now)
    expected = {key: deepcopy(original[key]) for key in READY_FIELDS}
    injected = deepcopy(original)
    for key in ("summary", "one_line_summary", "palaces", "formations", "geju", "palace_readings",
                "reading", "interpretation", "advice", "future_private_key", "reason", "error_code"):
        injected[key] = f"private-{key}"
    injected["four_pillars"]["reading"] = "private-pillar-reading"
    injected["conventions"]["interpretation"] = "private-convention-interpretation"
    injected["conventions"]["deities"].append({"reading": "private-deity-reading"})
    injected["void_palaces"].append({"interpretation": "private-void-interpretation"})
    assert chart_boundary.free_qimen_now(deepcopy(injected)) == expected

    monkeypatch.setattr(service, "build_qimen_now_report", lambda *args, **kwargs: injected)
    response = make_app(QIMEN_ENABLED=True, NOW=now).test_client(use_cookies=False).get("/api/qimen")
    assert response.status_code == 200
    assert response.get_json() == expected


def test_dependency_lost_after_ready_request_never_returns_a_stale_board(make_app, monkeypatch, tmp_path):
    now = datetime.fromisoformat("2024-02-04T16:45:00+09:00")
    client = make_app(QIMEN_ENABLED=True, NOW=now).test_client(use_cookies=False)
    with monkeypatch.context() as patch:
        pin_solar_term(patch, "大寒")
        assert client.get("/api/qimen").json["status"] == "ready"
    monkeypatch.setenv("FORTUNE_EPHEMERIS_PATH", str(tmp_path / "missing.bsp"))
    response = client.get("/api/qimen")
    assert response.status_code == 503 and response.headers["Cache-Control"] == "no-store"
    failure = response.get_json()
    assert failure["status"] == "dependency_missing"
    assert failure["error_code"] == "DEPENDENCY_MISSING" and failure["reason"]
    assert (set(GOLDEN_FIELDS) | {"pai_ju"}).isdisjoint(failure)
    assert set(failure) <= READY_FIELDS | {"error_code", "reason"}


def test_anonymous_calculations_share_existing_slot_and_rate_limits(make_app):
    app = make_app(QIMEN_ENABLED=True, CALCULATION_WAIT_SECONDS=0, RATE_LIMIT_REQUESTS=1)
    client = app.test_client(use_cookies=False)
    slots = app.extensions["fortune_calculations"]
    held = 0
    try:
        while slots.acquire(blocking=False):
            held += 1
        response = client.get("/api/qimen")
        assert response.status_code == 503 and response.json["error"] == "busy"
    finally:
        for _ in range(held):
            slots.release()
    limited = client.get("/api/qimen")
    assert limited.status_code == 429 and limited.json["error"] == "rate_limited"
    assert int(limited.headers["Retry-After"]) > 0


def test_unsupported_method_returns_no_board(make_app):
    response = make_app(QIMEN_ENABLED=True).test_client().get(
        "/api/qimen", query_string={"pan_style": "置閏"},
    )
    assert response.status_code == 400 and response.headers["Cache-Control"] == "no-store"
    assert response.json["status"] == "unsupported_method"
    assert response.json["error_code"] == "UNSUPPORTED_METHOD" and response.json["reason"]
    assert set(GOLDEN_FIELDS).isdisjoint(response.json)
