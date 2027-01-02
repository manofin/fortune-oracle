"""Offline decoupling and contract tests for __init__ and ziwei_deep."""

from __future__ import annotations

from collections.abc import Mapping
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from hermes_ext.harujido import deep_transport, ziwei_deep
from hermes_ext.harujido.platforms import telegram

REPO_ROOT = Path(__file__).resolve().parents[2]
FORBIDDEN_BOT_MODULES = {
    "hermes_ext.harujido.oracle",
    "hermes_ext.harujido.platforms",
    "hermes_ext.harujido.platforms.telegram",
    "hermes_ext.harujido.platforms.line",
    "hermes_ext.harujido.store",
    "hermes_ext.harujido.session",
}


def _imported_harujido_modules(module_name: str) -> list[str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = os.pathsep.join((str(REPO_ROOT / "plugins"), str(REPO_ROOT / "web")))
    code = (
        f"import json, sys; import {module_name}; "
        "print(json.dumps(sorted(m for m in sys.modules if m.startswith('hermes_ext.harujido'))))"
    )
    proc = subprocess.run(
        [sys.executable, "-B", "-c", code],
        check=True,
        capture_output=True,
        text=True,
        env=env,
        timeout=15,
    )
    return json.loads(proc.stdout)


@pytest.mark.parametrize("target", [
    "hermes_ext.harujido",
    "hermes_ext.harujido.ziwei_bridge",
    "hermes_ext.harujido.bazi_bridge",
    "hermes_ext.harujido.ziwei_deep",
    "hermes_ext.harujido.ziwei_deep_llm",
    "hermes_ext.harujido.dayun_report",
    "hermes_ext.harujido.natal_pillars",
    "hermes_ext.harujido.ziwei_report",
    "hermes_ext.harujido.daily_reading",
    "hermes_ext.harujido.integrated_report",
])
def test_non_bot_imports_do_not_load_legacy_bot_modules(target):
    loaded = set(_imported_harujido_modules(target))
    assert loaded.isdisjoint(FORBIDDEN_BOT_MODULES), f"{target} loaded: {sorted(loaded & FORBIDDEN_BOT_MODULES)}"


def test_oracle_module_remains_directly_importable():
    loaded = set(_imported_harujido_modules("hermes_ext.harujido.oracle"))
    assert "hermes_ext.harujido.oracle" in loaded


def test_prepare_ziwei_deep_narrative_disabled(monkeypatch):
    monkeypatch.setattr(ziwei_deep, "deep_enabled", lambda: False)
    result = ziwei_deep.prepare_ziwei_deep_narrative(profile={"birth_date": "1990-01-01", "birth_time": "09:00"})
    assert result == {
        "ok": False,
        "status": "disabled",
        "text": None,
        "error": "deep_analysis_disabled",
        "source": None,
        "model": None,
    }


@pytest.mark.parametrize("profile", [None, {}, {"birth_date": ""}, {"birth_date": "   "}, {"birth_date": 19900101}, {"birth_time": "09:00"}])
def test_prepare_ziwei_deep_narrative_missing_birth_date(monkeypatch, profile):
    monkeypatch.setattr(ziwei_deep, "deep_enabled", lambda: True)
    result = ziwei_deep.prepare_ziwei_deep_narrative(profile=profile)
    assert result == {
        "ok": False,
        "status": "missing_birth_date",
        "text": None,
        "error": "missing_birth_date",
        "source": None,
        "model": None,
    }


@pytest.mark.parametrize("birth_time", [None, "", "   ", True, False])
def test_prepare_ziwei_deep_narrative_missing_birth_time(monkeypatch, birth_time):
    monkeypatch.setattr(ziwei_deep, "deep_enabled", lambda: True)
    result = ziwei_deep.prepare_ziwei_deep_narrative(profile={"birth_date": "1990-01-01", "birth_time": birth_time})
    assert result == {
        "ok": False,
        "status": "missing_birth_time",
        "text": None,
        "error": "missing_birth_time",
        "source": None,
        "model": None,
    }


def test_prepare_ziwei_deep_narrative_accepts_midnight_and_forwards_args(monkeypatch):
    captured = {}

    def fake_chart(birth_date, birth_time, **kwargs):
        captured["chart"] = (birth_date, birth_time, kwargs)
        return {"ok": True, "ming_gong": {"branch": "子"}}

    def fake_gen(**kwargs):
        captured["gen"] = kwargs
        return {"ok": True, "text": "사용자님의 명반 순수 본문입니다.", "retries": 1, "used_critique": False}

    monkeypatch.setattr(ziwei_deep, "deep_enabled", lambda: True)
    monkeypatch.setattr(ziwei_deep, "calculate_ziwei_chart", fake_chart)
    monkeypatch.setattr(ziwei_deep, "generate_deep_narrative_with_critique", fake_gen)

    result = ziwei_deep.prepare_ziwei_deep_narrative(
        profile={
            "birth_date": " 1990-01-01 ",
            "birth_time": "00:00",
            "gender": "female",
            "display_name": "표시이름",
            "name": "별칭",
            "calendar": "lunar",
            "is_leap_month": True,
        },
        temperature=0.5,
        max_retries=0,
        use_critic=True,
    )
    assert captured["chart"] == (
        "1990-01-01",
        "00:00",
        {"gender": "female", "calendar": "lunar", "is_leap_month": True},
    )
    assert captured["gen"] == {
        "chart_facts": {"ok": True, "ming_gong": {"branch": "子"}},
        "name": "표시이름",
        "temperature": 0.5,
        "max_retries": 0,
        "use_critic": True,
    }
    assert result == {
        "ok": True,
        "status": "ok",
        "text": "사용자님의 명반 순수 본문입니다.",
        "error": None,
        "source": ziwei_deep.PROVIDER_KIND,
        "model": ziwei_deep.LLM_MODEL,
        "retries": 1,
        "used_critique": False,
    }


@pytest.mark.parametrize("calendar_val,leap_val", [
    ("lunar", "false"),
    ("lunar", "0"),
    ("lunar", None),
    (None, False),
    ("", False),
])
def test_prepare_ziwei_deep_narrative_preserves_raw_calendar_and_leap_types(monkeypatch, calendar_val, leap_val):
    received = {}

    def fake_chart(birth_date, birth_time, **kwargs):
        received.update(kwargs)
        return {"ok": False, "error": "INVALID_INPUT"}

    monkeypatch.setattr(ziwei_deep, "deep_enabled", lambda: True)
    monkeypatch.setattr(ziwei_deep, "calculate_ziwei_chart", fake_chart)

    result = ziwei_deep.prepare_ziwei_deep_narrative(
        profile={
            "birth_date": "2023-02-05",
            "birth_time": "00:00",
            "gender": "male",
            "calendar": calendar_val,
            "is_leap_month": leap_val,
        }
    )
    assert received["calendar"] is calendar_val
    assert received["is_leap_month"] is leap_val
    assert result["ok"] is False and result["status"] == "chart_failed"


def test_prepare_ziwei_deep_narrative_name_priority_and_fallback(monkeypatch):
    seen_names = []
    monkeypatch.setattr(ziwei_deep, "deep_enabled", lambda: True)
    monkeypatch.setattr(ziwei_deep, "calculate_ziwei_chart", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(
        ziwei_deep,
        "generate_deep_narrative_with_critique",
        lambda **kw: (seen_names.append(kw["name"]) or {"ok": True, "text": "순수 본문입니다."}),
    )

    ziwei_deep.prepare_ziwei_deep_narrative(profile={"birth_date": "1990-01-01", "birth_time": "09:00", "display_name": "  ", "name": "별칭"})
    ziwei_deep.prepare_ziwei_deep_narrative(profile={"birth_date": "1990-01-01", "birth_time": "09:00"})
    assert seen_names == ["별칭", "사용자"]


def test_prepare_ziwei_deep_narrative_keeps_long_text_and_no_telegram_header(monkeypatch):
    long_text = "가" * 4500
    monkeypatch.setattr(ziwei_deep, "deep_enabled", lambda: True)
    monkeypatch.setattr(ziwei_deep, "calculate_ziwei_chart", lambda *a, **kw: {"ok": True, "ming_gong": {}})
    monkeypatch.setattr(ziwei_deep, "generate_deep_narrative_with_critique", lambda **kw: {"ok": True, "text": long_text})
    monkeypatch.setattr(ziwei_deep, "LLM_MODEL", "custom-model")

    result = ziwei_deep.prepare_ziwei_deep_narrative(profile={"birth_date": "1990-01-01", "birth_time": "09:00"})
    assert result["ok"] is True
    assert result["text"] == long_text
    assert result["model"] == "custom-model"
    assert "출처:" not in result["text"]
    assert "/ziwei_deep" not in result["text"]


@pytest.mark.parametrize("chart_facts", [None, {}, "bad", {"ok": False}, {"ok": 0}, {"error": "bad"}, {"ming_gong": {}}])
def test_prepare_ziwei_deep_narrative_chart_failure(monkeypatch, chart_facts):
    called_gen = False

    def fake_gen(**kwargs):
        nonlocal called_gen
        called_gen = True
        return {"ok": True, "text": "should not run"}

    monkeypatch.setattr(ziwei_deep, "deep_enabled", lambda: True)
    monkeypatch.setattr(ziwei_deep, "calculate_ziwei_chart", lambda *a, **kw: chart_facts)
    monkeypatch.setattr(ziwei_deep, "generate_deep_narrative_with_critique", fake_gen)

    result = ziwei_deep.prepare_ziwei_deep_narrative(profile={"birth_date": "1990-01-01", "birth_time": "09:00"})
    assert called_gen is False
    assert result == {
        "ok": False,
        "status": "chart_failed",
        "text": None,
        "error": "ziwei_chart_failed",
        "source": None,
        "model": None,
    }


@pytest.mark.parametrize("gen_reply", [
    None,
    {"ok": False, "text": "민감초안 1990-01-01", "issues": ["금칙어 1990-01-01"]},
    {"ok": 1, "text": "truthy non-bool"},
    {"ok": True, "text": "   "},
    {"ok": True, "text": {"bad": "dict"}},
])
def test_prepare_ziwei_deep_narrative_generation_failure_redacts_details(monkeypatch, gen_reply):
    monkeypatch.setattr(ziwei_deep, "deep_enabled", lambda: True)
    monkeypatch.setattr(ziwei_deep, "calculate_ziwei_chart", lambda *a, **kw: {"ok": True, "ming_gong": {}})
    monkeypatch.setattr(ziwei_deep, "generate_deep_narrative_with_critique", lambda **kw: gen_reply)

    result = ziwei_deep.prepare_ziwei_deep_narrative(profile={"birth_date": "1990-01-01", "birth_time": "09:00"})
    assert result == {
        "ok": False,
        "status": "generation_failed",
        "text": None,
        "error": "generation_failed",
        "source": ziwei_deep.PROVIDER_KIND,
        "model": ziwei_deep.LLM_MODEL,
    }
    assert "1990-01-01" not in json.dumps(result, ensure_ascii=False)


@pytest.mark.parametrize("leaked_text", [
    "▸명궁과 주성\n1990-01-01에 태어난 흐름이에요.",
    "▸명궁과 주성\n09:30 출생의 기운이에요.",
    "▸명궁과 주성\n洪吉童님의 명반이에요.",
    "▸명궁과 주성\n가상검증이름님의 흐름이에요.",
])
def test_prepare_ziwei_deep_narrative_blocks_sensitive_leak_in_success_text(monkeypatch, leaked_text):
    monkeypatch.setattr(ziwei_deep, "deep_enabled", lambda: True)
    monkeypatch.setattr(ziwei_deep, "calculate_ziwei_chart", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(
        ziwei_deep,
        "generate_deep_narrative_with_critique",
        lambda **kw: {"ok": True, "text": leaked_text},
    )

    result = ziwei_deep.prepare_ziwei_deep_narrative(
        profile={
            "birth_date": "1990-01-01",
            "birth_time": "09:30",
            "display_name": "가상검증이름",
            "name_hanja": "洪吉童",
        }
    )
    assert result == {
        "ok": False,
        "status": "generation_failed",
        "text": None,
        "error": "generation_failed",
        "source": ziwei_deep.PROVIDER_KIND,
        "model": ziwei_deep.LLM_MODEL,
    }


@pytest.mark.parametrize("name_key", ["display_name", "name"])
def test_prepare_ziwei_deep_narrative_blocks_only_addressed_name(monkeypatch, name_key):
    def status(name, text):
        monkeypatch.setattr(ziwei_deep, "deep_enabled", lambda: True)
        monkeypatch.setattr(ziwei_deep, "calculate_ziwei_chart", lambda *a, **kw: {"ok": True})
        monkeypatch.setattr(
            ziwei_deep, "generate_deep_narrative_with_critique", lambda **kw: {"ok": True, "text": text}
        )
        profile = {"birth_date": "1990-01-01", "birth_time": "09:30", name_key: name}
        return ziwei_deep.prepare_ziwei_deep_narrative(profile=profile)["status"]

    # 이름과 같은 일반 단어는 정상 본문이다.
    for name, text in (
        ("지혜", "사용자님은 지혜를 나누는 사람이에요."),
        ("마음", "사용자님의 마음이 깊어지고, 고운 마음씨가 드러나요."),
        ("태양", "태양의 포용력이 강점이에요."),
        ("주성", "▸명궁과 주성\n명궁의 주성은 자미예요."),
        ("주성", "▸명궁과 주성\n씨앗처럼 가능성을 품고 있어요."),
        ("지혜", "지혜 씨앗을 심는 시기예요."),
        ("사용자", "사용자님의 명반이에요."),
        ("a.c", "abc님이라는 표기예요."),
    ):
        assert status(name, text) == "ok", name

    for name, text in (
        ("지혜", "지혜님은 차분해요."),
        ("지혜", "이 흐름은 지혜 님에게 어울려요."),
        ("지혜", "지혜씨의 강점이에요."),
        ("지혜", "이 글의 주인공은 지혜 씨."),
        ("지혜", "오늘의 주인공은 지혜 씨입니다."),
        ("지혜", "지혜 씨부터 시작해요."),
        ("지혜", "지혜 씨보다 더 잘 아는 사람은 없어요."),
        ("마음", "마음 씨의 강점이에요."),
        ("마음", "마음님의 강점이에요."),
        ("마음씨", "마음씨님은 차분해요."),
        ("a.c", "a.c님의 강점이에요."),
    ):
        assert status(name, text) == "generation_failed", text


@pytest.mark.parametrize("name_key", ["display_name", "name"])
def test_prepare_ziwei_deep_narrative_ignores_exact_headers_for_name_check(monkeypatch, name_key):
    header_only_text = "▸명궁과 주성\n가\n▸사화의 흐름\n나\n▸삼방사정의 회조\n다\n▸새겨둘 점\n라"
    monkeypatch.setattr(ziwei_deep, "deep_enabled", lambda: True)
    monkeypatch.setattr(ziwei_deep, "calculate_ziwei_chart", lambda *a, **kw: {"ok": True})
    monkeypatch.setattr(
        ziwei_deep,
        "generate_deep_narrative_with_critique",
        lambda **kw: {"ok": True, "text": header_only_text},
    )
    ok_res = ziwei_deep.prepare_ziwei_deep_narrative(
        profile={"birth_date": "1990-01-01", "birth_time": "09:30", name_key: "주성"}
    )
    assert ok_res["ok"] is True and ok_res["status"] == "ok" and ok_res["text"] == header_only_text

    for leaked in (
        "▸명궁과 주성\n주성님의 흐름이에요.\n▸사화의 흐름\n나\n▸삼방사정의 회조\n다\n▸새겨둘 점\n라",
        "▸명궁과 주성 주성님\n가\n▸사화의 흐름\n나\n▸삼방사정의 회조\n다\n▸새겨둘 점\n라",
    ):
        monkeypatch.setattr(
            ziwei_deep,
            "generate_deep_narrative_with_critique",
            lambda _t=leaked, **kw: {"ok": True, "text": _t},
        )
        blocked = ziwei_deep.prepare_ziwei_deep_narrative(
            profile={"birth_date": "1990-01-01", "birth_time": "09:30", name_key: "주성"}
        )
        assert blocked["ok"] is False and blocked["status"] == "generation_failed"


def test_prepare_ziwei_deep_narrative_unexpected_error_and_broken_mapping(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("secret birth 1990-01-01")

    monkeypatch.setattr(ziwei_deep, "deep_enabled", lambda: True)
    monkeypatch.setattr(ziwei_deep, "calculate_ziwei_chart", boom)

    result = ziwei_deep.prepare_ziwei_deep_narrative(profile={"birth_date": "1990-01-01", "birth_time": "09:00"})
    assert result == {
        "ok": False,
        "status": "error",
        "text": None,
        "error": "unexpected_error",
        "source": None,
        "model": None,
    }
    assert "1990-01-01" not in json.dumps(result, ensure_ascii=False)
    assert "secret" not in json.dumps(result, ensure_ascii=False)

    class BrokenMapping(Mapping):
        def __getitem__(self, key):
            raise RuntimeError("mapping exploded")

        def __iter__(self):
            return iter(())

        def __len__(self):
            return 0

    broken_res = ziwei_deep.prepare_ziwei_deep_narrative(profile=BrokenMapping())
    assert broken_res == {
        "ok": False,
        "status": "error",
        "text": None,
        "error": "unexpected_error",
        "source": None,
        "model": None,
    }


@pytest.mark.parametrize("status,expected_text", [
    ("disabled", "자미두수 심층 서사는 현재 비활성화되어 있습니다. 계산 요약은 /oracle 에서 확인해 주세요."),
    ("missing_birth_date", "등록된 사주 정보가 없습니다.\n\n/register_birth 명령으로 먼저 등록해주세요."),
    ("missing_birth_time", "계산 결과가 아님\n출생시각이 없어 자미두수 심층 풀이를 준비하지 않았습니다."),
    ("chart_failed", "자미두수 차트 계산에 실패했습니다. 잠시 후 다시 시도해주세요."),
    ("generation_failed", "지금 자허가 명반을 읽기 어려워요. 잠시 후 다시 시도해주세요."),
    ("error", "지금 자허가 명반을 읽기 어려워요. 잠시 후 다시 시도해주세요."),
    ("unknown_future_status", "지금 자허가 명반을 읽기 어려워요. 잠시 후 다시 시도해주세요."),
])
def test_telegram_prepare_ziwei_deep_maps_error_statuses(monkeypatch, status, expected_text):
    monkeypatch.setattr(deep_transport, "deep_enabled", lambda: True)
    monkeypatch.setattr(
        ziwei_deep,
        "prepare_ziwei_deep_narrative",
        lambda **kw: {"ok": False, "status": status, "text": None, "error": status},
    )
    assert telegram.prepare_ziwei_deep(profile={}) == {"ok": False, "text": expected_text}


def test_telegram_prepare_ziwei_deep_formats_and_truncates_boundary(monkeypatch):
    monkeypatch.setattr(deep_transport, "deep_enabled", lambda: True)
    prefix = "출처: 외부 모델 · local_openai_compatible:local-writer\n\n"
    note = "\n\n... (메시지 길이 제한으로 일부 생략. /ziwei_deep 재호출 또는 자허 참고)"

    monkeypatch.setattr(
        ziwei_deep,
        "prepare_ziwei_deep_narrative",
        lambda **kw: {
            "ok": True,
            "status": "ok",
            "text": "순수 본문입니다.  \n",
            "source": "local_openai_compatible",
            "model": "local-writer",
        },
    )
    assert telegram.prepare_ziwei_deep(profile={"birth_date": "1990-01-01", "birth_time": "09:00"}) == {
        "ok": True,
        "text": prefix + "순수 본문입니다.",
    }

    exact_4000 = "가" * 4000
    monkeypatch.setattr(
        ziwei_deep,
        "prepare_ziwei_deep_narrative",
        lambda **kw: {"ok": True, "status": "ok", "text": exact_4000, "source": "local_openai_compatible", "model": "local-writer"},
    )
    res_4000 = telegram.prepare_ziwei_deep(profile={"birth_date": "1990-01-01", "birth_time": "09:00"})
    assert res_4000 == {"ok": True, "text": prefix + exact_4000}

    over_4001 = "나" * 4001
    monkeypatch.setattr(
        ziwei_deep,
        "prepare_ziwei_deep_narrative",
        lambda **kw: {"ok": True, "status": "ok", "text": over_4001, "source": "local_openai_compatible", "model": "local-writer"},
    )
    res_4001 = telegram.prepare_ziwei_deep(profile={"birth_date": "1990-01-01", "birth_time": "09:00"})
    assert res_4001 == {"ok": True, "text": prefix + ("나" * 3900) + note}
    assert len(res_4001["text"]) < 4096


def test_telegram_prepare_ziwei_deep_fails_open_on_import_formatter_and_bad_payloads(monkeypatch):
    fallback = {"ok": False, "text": "지금 자허가 명반을 읽기 어려워요. 잠시 후 다시 시도해주세요."}
    disabled_msg = {"ok": False, "text": "자미두수 심층 서사는 현재 비활성화되어 있습니다. 계산 요약은 /oracle 에서 확인해 주세요."}

    # Import failure while disabled still returns the disabled notice.
    monkeypatch.setattr(deep_transport, "deep_enabled", lambda: False)
    monkeypatch.setitem(sys.modules, "hermes_ext.harujido.ziwei_deep", None)
    assert telegram.prepare_ziwei_deep(profile={"birth_date": "1990-01-01", "birth_time": "09:00"}) == disabled_msg

    # Import failure while enabled fails open with safe fallback.
    monkeypatch.setattr(deep_transport, "deep_enabled", lambda: True)
    assert telegram.prepare_ziwei_deep(profile={"birth_date": "1990-01-01", "birth_time": "09:00"}) == fallback

    # Restore ziwei_deep module for remaining cases.
    monkeypatch.setitem(sys.modules, "hermes_ext.harujido.ziwei_deep", ziwei_deep)

    for bad_payload in (
        None,
        {"ok": False, "status": []},
        {"ok": True, "text": {"details": "1990-01-01"}},
        {"ok": True, "text": "   "},
    ):
        monkeypatch.setattr(ziwei_deep, "prepare_ziwei_deep_narrative", lambda _p=bad_payload, **kw: _p)
        assert telegram.prepare_ziwei_deep(profile={}) == fallback

    monkeypatch.setattr(
        ziwei_deep,
        "prepare_ziwei_deep_narrative",
        lambda **kw: {"ok": True, "status": "ok", "text": "정상 본문"},
    )
    monkeypatch.setattr(telegram, "to_telegram_text", lambda _t: (_ for _ in ()).throw(RuntimeError("fmt fail")))
    assert telegram.prepare_ziwei_deep(profile={}) == fallback
