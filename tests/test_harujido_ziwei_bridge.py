"""The two Node entry points have the same subprocess and public error boundary."""
import json
import logging
import subprocess

import pytest

from hermes_ext.harujido import ziwei_bridge as bridge


@pytest.fixture(params=["chart", "daxian"])
def adapter(request):
    if request.param == "chart":
        return bridge.calculate_ziwei_chart, bridge.BRIDGE_SCRIPT
    return bridge.calculate_ziwei_daxian, bridge.DAXIAN_SCRIPT


BIRTH = ("1990-05-17", "12:30", "male")


def test_adapter_runs_from_scripts_with_path_only(adapter, monkeypatch):
    calculate, script = adapter
    monkeypatch.setenv("PATH", "/synthetic/bin")
    monkeypatch.setenv("NODE_OPTIONS", "synthetic")
    monkeypatch.setenv("HARUJIDO_WEB_SECRET", "synthetic")

    def run(command, **kwargs):
        assert command[-1] == str(script)
        assert kwargs["cwd"] == str(script.parent)
        assert kwargs["env"] == {"PATH": "/synthetic/bin"}
        assert kwargs["shell"] is False and kwargs["timeout"] == bridge.TIMEOUT_SEC
        assert json.loads(kwargs["input"])["birth_date"] == BIRTH[0]
        output = {"daxian": []}
        if script == bridge.BRIDGE_SCRIPT:
            output.update(ok=True, stars={}, ming_gong={}, sihua={})
        return subprocess.CompletedProcess(command, 0, json.dumps(output), "")

    monkeypatch.setattr(bridge.subprocess, "run", run)
    assert calculate(*BIRTH)["ok"] is True


def test_adapter_diagnostic_stays_in_server_logs(adapter, monkeypatch, caplog):
    calculate, _ = adapter
    caplog.set_level(logging.DEBUG, logger=bridge.__name__)
    extra = {"longitude": 127.351, "target_date": "2027-01-12"} if calculate is bridge.calculate_ziwei_chart else {}

    def run(*args, **kwargs):
        diagnostic = "SYNTHETIC_STDERR /private/path " + kwargs["input"]
        return subprocess.CompletedProcess([], 1, "", diagnostic)

    monkeypatch.setattr(bridge.subprocess, "run", run)
    result = calculate(*BIRTH, **extra)
    assert result["ok"] is False and result["error_code"] == "ENGINE_ERROR"
    assert "SYNTHETIC_STDERR" in caplog.text
    assert all(str(field) not in caplog.text for field in (*BIRTH, *extra.values()))
    assert "SYNTHETIC_STDERR" not in str(result) and "/private/path" not in str(result)
    if calculate is bridge.calculate_ziwei_chart:
        assert result["stars"] == result["ming_gong"] == result["sihua"] == {}
        assert result["warnings"]
    else:
        assert result["daxian"] == []


@pytest.mark.parametrize("output,code", [
    ('{"ok":false,"error_code":"UNKNOWN","message":"PRIVATE","warnings":["PRIVATE"]}', "ENGINE_ERROR"),
    ('{"ok":false,"error":"PRIVATE"}', "ENGINE_ERROR"),
    ('{"ok":false,"error_code":"INVALID_INPUT","message":"PRIVATE"}', "INVALID_INPUT"),
    ('{"message":"PRIVATE"}', "INVALID_OUTPUT"),
    ('{"ok":true,"daxian":"PRIVATE","stars":[]}', "INVALID_OUTPUT"),
    ('{"ok":true,"daxian":[],"stars":{},"ming_gong":{},"sihua":{},"message":"PRIVATE"}', "INVALID_OUTPUT"),
    ('{"ok":true,"daxian":[],"stars":{},"ming_gong":{},"sihua":{},"warnings":["PRIVATE"]}', "INVALID_OUTPUT"),
    ('["PRIVATE"]', "INVALID_OUTPUT"),
    ("PRIVATE", "INVALID_OUTPUT"),
    (FileNotFoundError("PRIVATE"), "DEPENDENCY_MISSING"),
    (OSError("PRIVATE"), "ENGINE_ERROR"),
    (subprocess.TimeoutExpired("PRIVATE", 8), "TIMEOUT"),
])
def test_adapter_only_returns_known_errors(adapter, monkeypatch, output, code):
    calculate, _ = adapter

    def run(*args, **kwargs):
        if isinstance(output, Exception):
            raise output
        return subprocess.CompletedProcess([], 0, output, "")

    monkeypatch.setattr(bridge.subprocess, "run", run)
    result = calculate(*BIRTH)
    assert result["ok"] is False and result["error_code"] == code
    assert result["message"] and "PRIVATE" not in str(result) and "UNKNOWN" not in str(result)


@pytest.mark.parametrize("changes", [
    {"birth_time": value} for value in ("24:00", "25:00", "09:60", "", "9:0", "09:00x")
] + [
    {"birth_date": value} for value in ("2025-02-30", "2025-02-29", "2025-04-31")
] + [
    {"calendar": "other"},
    {"calendar": "solar", "is_leap_month": True},
    {"calendar": "lunar", "birth_date": "2025-1-1", "is_leap_month": True},
    {"calendar": "lunar", "birth_date": "2024-12-30"},
])
def test_invalid_chart_inputs(changes):
    params = dict(zip(("birth_date", "birth_time", "gender"), BIRTH))
    params.update(changes)
    result = bridge.calculate_ziwei_chart(**params)
    assert not result["ok"] and result["error_code"] == "INVALID_INPUT"
    assert params["birth_date"] not in str(result)


def test_unpadded_chart_inputs():
    result = bridge.calculate_ziwei_chart("2024-2-29", "9:00", "female")
    assert result["effective_solar_date"] == "2024-02-29"
    assert result["input"]["gender"] == "女"


def test_lucun_traditional_spelling():
    from hermes_ext.harujido.ziwei_deep_prompt import AUX_CN_TO_KR, STAR_CN_TO_KR

    for mapping in (AUX_CN_TO_KR, STAR_CN_TO_KR):
        assert mapping["祿存"] == "녹존"
        assert "綠存" not in mapping
    assert "綠存" not in bridge.BRIDGE_SCRIPT.read_text(encoding="utf-8")
    assert "녹존" in bridge.calculate_ziwei_chart(*BIRTH)["aux_stars"]


@pytest.mark.parametrize("gender", [None, "unknown", "", "Male"])
def test_invalid_gender_never_runs_node(monkeypatch, gender):
    monkeypatch.setattr(bridge, "_run_adapter", lambda *_: pytest.fail("unexpected Node call"))
    assert bridge.calculate_ziwei_chart(*BIRTH[:2], gender)["error_code"] == "INVALID_INPUT"


@pytest.mark.parametrize("target,age,index", [("2025-01-28", 35, 2), ("2025-01-29", 36, 3)])
def test_horoscope_selects_current_decade_and_transformations(target, age, index):
    facts = bridge.calculate_ziwei_chart("1990-05-17", "09:30", "male", target_date=target)
    from hermes_ext.harujido.oracle_method_adapters import _normalize_ziwei_daxian

    assert facts["horoscope"]["nominal_age"] == age
    rows, current = _normalize_ziwei_daxian(facts, "1990-05-17")
    assert current["age"] == age
    legacy = {"daxian": rows, "current_daxian": current}
    assert _normalize_ziwei_daxian(legacy, "1990-05-17") == (rows, current)
    expected = facts["decadal_sihua"][str(index)]
    assert facts["current_daxian"]["ganzhi"] == expected["ganzhi"]
    assert facts["daxian_sihua"] == expected["sihua"]


def test_legacy_lunar_age_and_no_guess_outside_horoscope():
    facts = {"lunar": {"year": bridge.datetime.date.today().year - 35},
             "daxian": [{"index": 0, "range": [36, 45], "ganzhi": "甲子"}]}
    bridge._enrich_ziwei_facts(facts, "2000-01-01")
    assert facts["current_daxian"]["ages"] == "36-45"
    facts.update(horoscope={"nominal_age": 1, "decadal_index": None}, daxian_sihua={"lu": "stale"})
    bridge._enrich_ziwei_facts(facts, "2000-01-01")
    assert "current_daxian" not in facts and "daxian_sihua" not in facts


@pytest.mark.parametrize("change", [dict(gender="unknown"), dict(calendar="solar", isLeapMonth=True)])
def test_node_rejects_invalid_input_without_echoing_input(change):
    payload = dict(zip(("birth_date", "birth_time", "gender"), BIRTH))
    payload.update(change)
    proc = subprocess.run(["node", str(bridge.BRIDGE_SCRIPT)], input=json.dumps(payload),
                          text=True, capture_output=True, check=True, timeout=bridge.TIMEOUT_SEC)
    result = json.loads(proc.stdout)
    assert result["ok"] is False and result["error_code"] == "INVALID_INPUT"
    assert all(value not in proc.stdout + proc.stderr for value in BIRTH[:2])


def test_late_zi_in_real_leap_month():
    facts = bridge.calculate_ziwei_chart("2025-6-1", "23:59", "女", calendar="lunar", is_leap_month=True)
    assert facts["effective_solar_date"] == "2025-07-26"
    assert facts["lunar"] == {"year": 2025, "month": 6, "day": 2, "isLeap": True}


def test_modern_chart_reuses_decades(monkeypatch):
    from hermes_ext.harujido.oracle_input import from_profile
    from hermes_ext.harujido.oracle_method_adapters import adapt_ziwei

    def unexpected(**kwargs):
        pytest.fail("duplicate decade calculation")

    legacy = bridge.calculate_ziwei_daxian(*BIRTH)
    monkeypatch.setattr(bridge, "calculate_ziwei_daxian", unexpected)
    profile = dict(birth_date=BIRTH[0], birth_time=BIRTH[1], gender=BIRTH[2], timezone="Asia/Seoul")
    card = adapt_ziwei(from_profile(profile))
    assert len(card.facts["daxian"]) == 12 and card.facts["current_daxian"]
    assert card.facts["daxian"] == legacy["daxian"]
    assert card.facts["current_daxian"] == legacy["current_daxian"]
    for row in card.facts["daxian"]:
        assert all(isinstance(row[key], str) for key in ("ages", "ganzhi", "palace_name", "palace_branch"))
        assert len(row["ages"].split("-")) == 2 and all(n.isdecimal() for n in row["ages"].split("-"))
        assert set(row["sihua"]) == {"lu", "quan", "ke", "ji"}
    current = card.facts["current_daxian"]
    start, end = map(int, current["ages"].split("-"))
    assert type(current["age"]) is int and start <= current["age"] <= end


@pytest.mark.parametrize("missing", [True, False])
def test_decade_fallback_only_for_missing_list(monkeypatch, missing):
    from unittest.mock import Mock
    from hermes_ext.harujido.oracle_input import from_profile
    from hermes_ext.harujido.oracle_method_adapters import adapt_ziwei

    raw = bridge.calculate_ziwei_chart(*BIRTH)
    raw["current_daxian"] = None
    if missing:
        raw["daxian"] = None
    legacy = bridge.calculate_ziwei_daxian(*BIRTH)
    fallback = Mock(return_value=legacy)
    monkeypatch.setattr(bridge, "calculate_ziwei_daxian", fallback)
    monkeypatch.setattr(bridge, "calculate_ziwei_chart", lambda **kwargs: raw)
    profile = dict(birth_date=BIRTH[0], birth_time=BIRTH[1], gender=BIRTH[2], timezone="Asia/Seoul")
    facts = adapt_ziwei(from_profile(profile)).facts
    assert fallback.call_count == int(missing)
    assert facts["daxian"] == legacy["daxian"]
    assert facts.get("current_daxian") == (legacy["current_daxian"] if missing else None)


@pytest.mark.parametrize("birth", [
    ("1990-01-26", "23:30", "male"),    # 설 전야 야자시
    ("1990-01-27", "00:30", "male"),    # 설 조자시
    ("2025-01-28", "23:30", "male"),    # 설 전야 야자시, 동한(current_daxian 없음)
    ("2025-08-08", "23:59", "female"),  # 윤달 경계 야자시
])
def test_boundary_decades_match_across_paths(monkeypatch, birth):
    from hermes_ext.harujido.oracle_input import from_profile
    from hermes_ext.harujido.oracle_method_adapters import adapt_ziwei

    calculate_chart, calculate_daxian = bridge.calculate_ziwei_chart, bridge.calculate_ziwei_daxian
    direct = calculate_daxian(*birth)
    assert direct["ok"] is True and len(direct["daxian"]) == 12
    calls = []

    def fallback(**kwargs):
        calls.append(kwargs)
        return calculate_daxian(**kwargs)

    monkeypatch.setattr(bridge, "calculate_ziwei_daxian", fallback)
    profile = dict(birth_date=birth[0], birth_time=birth[1], gender=birth[2], timezone="Asia/Seoul")
    modern = adapt_ziwei(from_profile(profile)).facts
    assert not calls
    monkeypatch.setattr(bridge, "calculate_ziwei_chart",
                        lambda **kwargs: dict(calculate_chart(**kwargs), daxian=None))
    forced = adapt_ziwei(from_profile(profile)).facts
    assert len(calls) == 1
    for facts in (modern, forced):
        assert facts["daxian"] == direct["daxian"]
        assert facts.get("current_daxian") == direct["current_daxian"]
    if birth[0] == "2025-01-28":
        assert direct["current_daxian"] is None


@pytest.mark.parametrize("changes", [
    {"birth_date": "2025-02-30"}, {"birth_date": "PRIVATE"}, {"birth_date": None},
    {"birth_time": "24:00"}, {"birth_time": "09:60"}, {"birth_time": ""},
])
def test_invalid_daxian_inputs(changes):
    params = dict(zip(("birth_date", "birth_time", "gender"), BIRTH))
    params.update(changes)
    proc = subprocess.run(["node", str(bridge.DAXIAN_SCRIPT)], input=json.dumps(params),
                          text=True, capture_output=True, check=True, timeout=bridge.TIMEOUT_SEC)
    assert json.loads(proc.stdout) == {"ok": False, "error_code": "INVALID_INPUT"}
