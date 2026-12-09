#!/usr/bin/env python3
"""Question-time Qimen formatter, formation readings and command aliases."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins"))

from hermes_ext.fortune_oracle.qimen_bridge import _chart_from_board
from hermes_ext.fortune_oracle.qimen_chaibu import calculate_qimen_board
from hermes_ext.fortune_oracle.qimen_schema import (
    QIMEN_DISCLAIMER,
    QimenChart,
    QimenPalace,
    QimenQuery,
    QimenResult,
)
from hermes_ext.fortune_oracle.qimen_interpreter import (
    _sanitize,
    DOOR_KR,
    GOD_KR,
    STAR_KR,
    format_qimen_empty,
    format_qimen_result,
)
from hermes_ext.fortune_oracle.platforms import telegram


# --- Sanitize guard tests ---

def test_sanitize_removes_dataclass_repr():
    text = "QimenChart(ok=True)"
    result = _sanitize(text)
    assert "QimenChart" not in result
    assert "[SANITIZED]" in result


def test_sanitize_removes_traceback():
    text = "Traceback (most recent call last)"
    result = _sanitize(text)
    assert "traceback" not in result.lower()


def test_sanitize_removes_default_factory():
    text = "default_factory=list"
    result = _sanitize(text)
    assert "default_factory" not in result


def test_sanitize_removes_file_line():
    text = 'File "/home/test.py", line 42'
    result = _sanitize(text)
    assert "[SANITIZED]" in result


def test_sanitize_preserves_normal_text():
    text = "기문둔갑 판입니다. 절기: 소만"
    result = _sanitize(text)
    assert result == text


# --- Formatter tests ---

def test_format_error_result():
    result = QimenResult.error("TEST", "test error")
    text = format_qimen_result(result)
    assert "기문둔갑" in text
    assert QIMEN_DISCLAIMER in text
    assert "QimenResult(" not in text
    assert "dataclass" not in text


def test_format_no_chart():
    result = QimenResult(ok=True, chart=None)
    text = format_qimen_result(result)
    assert "QimenChart(" not in text
    assert "dataclass" not in text


def test_format_with_chart():
    chart = QimenChart(
        method="拆補",
        ganzhi="丙午年癸巳月壬寅日丙午時",
        jie_qi="小滿",
        pai_ju="陽遁二局中元",
        xun_shou="辛",
        xun_kong="日空:辰巳 時空:寅卯",
        ju_day="丁壬日",
        zhi_fu_stem="壬",
        zhi_fu_star="心",
        zhi_shi_door="開",
        tian_yi="英",
        horse_star={"天馬": "午", "驛馬": "申"},
        palaces={
            "坎": QimenPalace(
                palace_name="坎",
                sky_stem="庚",
                earth_stem="乙",
                door="驚",
                star="輔",
                god="勾",
                life_phase="長生",
            ),
            "離": QimenPalace(
                palace_name="離",
                sky_stem="壬",
                earth_stem="丙",
                door="傷",
                star="心",
                god="符",
            ),
        },
    )
    result = QimenResult(ok=True, chart=chart, query=QimenQuery(2026, 5, 28, 12, 30, question="이사"))
    text = format_qimen_result(result)

    # Core content checks
    assert "기문둔갑" in text
    assert "拆補" in text
    assert "2026년 5월 28일 12시 30분" in text
    assert "Asia/Seoul" in text
    assert "이사" not in text  # Do not copy the private question into a public reading.
    assert "丙午年癸巳月壬寅日丙午時" in text
    assert "小滿" in text
    assert "陽遁二局中元" in text
    assert QIMEN_DISCLAIMER in text

    # Sanitize guard checks
    assert "QimenChart(" not in text
    assert "QimenResult(" not in text
    assert "QimenPalace(" not in text
    assert "QimenQuery(" not in text
    assert "dataclass" not in text
    assert "default_factory" not in text
    assert "traceback" not in text.lower()


def test_format_empty():
    text = format_qimen_empty()
    assert "기문둔갑" in text
    assert "QimenChart(" not in text


# --- Alias tests ---

def test_telegram_qimen_alias():
    parsed = telegram.parse_command("/qimen")
    assert parsed is not None
    assert parsed["command"] == "qimen"


def test_telegram_korean_qimen_alias():
    parsed = telegram.parse_command("/기문")
    assert parsed is not None
    assert parsed["command"] == "qimen"


def test_telegram_qimen_with_args():
    parsed = telegram.parse_command("/qimen 2026-05-28 21:30 이사 방향")
    assert parsed is not None
    assert parsed["command"] == "qimen"
    assert "2026-05-28" in parsed["args"]
    assert "이사 방향" in parsed["args"]


def test_telegram_korean_qimen_with_args():
    parsed = telegram.parse_command("/기문 지금 이 선택을 점검해줘")
    assert parsed is not None
    assert parsed["command"] == "qimen"
    assert "지금 이 선택을 점검해줘" in parsed["args"]


def test_telegram_qimen_in_canonical_commands():
    assert "qimen" in telegram.bot_command_names()


# --- Mapping collision tests (Fix 3) ---

def test_door_kr_no_value_collision():
    """8문 매핑에서 한글 값이 중복되지 않아야 한다."""
    values = list(DOOR_KR.values())
    assert len(values) == len(set(values)), f"DOOR_KR collision: {values}"


def test_star_kr_no_value_collision():
    """9성 매핑에서 한글 값이 중복되지 않아야 한다."""
    values = list(STAR_KR.values())
    assert len(values) == len(set(values)), f"STAR_KR collision: {values}"


def test_god_kr_no_value_collision():
    """8신 매핑에서 한글 값이 중복되지 않아야 한다."""
    values = list(GOD_KR.values())
    assert len(values) == len(set(values)), f"GOD_KR collision: {values}"


def test_door_kr_has_all_eight_doors():
    """8문은 8개 항목이어야 한다."""
    assert len(DOOR_KR) == 8, f"Expected 8 doors, got {len(DOOR_KR)}"


def test_star_kr_has_all_nine_stars():
    """9성은 9개 항목이어야 한다."""
    assert len(STAR_KR) == 9, f"Expected 9 stars, got {len(STAR_KR)}"


def test_god_kr_has_all_ten_gods():
    """직부·등사·태음·육합·구진·백작·백호·현무·구천·구지."""
    assert len(GOD_KR) == 10, f"Expected 10 gods, got {len(GOD_KR)}"


# Fixed question-time witnesses from the native board comparisons.
_GOLDEN = json.loads((Path(__file__).parent / "fixtures/qimen_golden_v1.json").read_text())
_FORMATIONS = [
    ("QMV1-17", "fuyin", "복음(伏吟)"),
    ("QMV1-20", "fanyin", "반음(反吟)"),
    ("QMV1-15", "qinglong_fanshou", "청룡반수(青龍返首) 1궁"),
    ("QMV1-22", "feiniao_diexue", "비조질혈(飛鳥跌穴) 6궁"),
    ("QMV1-16", "sanqi_deshi", "삼기득사(三奇得使) 3궁"),
    ("QMV1-24", "wubuyushi", "오불우시(五不遇時)"),
    ("QMV1-16", "menpo", "문박(門迫) 1궁·8궁"),
]


def _golden_board(case_id):
    case = next(c for c in _GOLDEN["cases"] if c["id"] == case_id)
    source = case["source_outputs"][case["expected_source"]]
    return calculate_qimen_board(
        jie_qi=source["jie_qi"],
        **{f"{name}_pillar": value for name, value in source["four_pillars"].items()},
    )


@pytest.mark.parametrize(("case_id", "name", "label"), _FORMATIONS)
def test_render_real_formations(case_id, name, label):
    chart = _chart_from_board(_golden_board(case_id))
    geju = chart.geju
    row = geju.formations[name]
    assert row["present"]
    assert geju.fuyin == geju.formations["fuyin"]["present"]
    assert geju.fanyin == geju.formations["fanyin"]["present"]

    text = format_qimen_result(QimenResult(ok=True, chart=chart))
    assert f"{label} — {row['description']}" in text
    assert geju.summary in text
    for _, key, witness_label in _FORMATIONS:
        hanja_label = witness_label.split(" ")[0]
        assert (hanja_label in text) == geju.formations[key]["present"]
    assert all(term not in geju.summary for term in ("흉", "길하다", "재앙", "반드시", "위험", "운명"))
    assert "None" not in text and "일순수" not in text
    assert f"시순수 {chart.xun_shou}({chart.zhi_fu_stem})" in text
    assert "천반 기탁" in text and "지반 기탁" in text
    assert "휴문" in text and "천봉성" in text and "등사" in text


def test_partially_aligned_wheels_do_not_produce_fuyin_reading():
    board = _golden_board("QMV1-17")
    # Keep seven sky/earth matches and every star/door in its home palace.
    board["palaces"]["9"]["heaven_stem"] = board["palaces"]["1"]["earth_stem"]
    chart = _chart_from_board(board)
    row = chart.geju.formations["fuyin"]
    assert row["stars"] and row["doors"] and not row["stems"]
    assert not chart.geju.fuyin
    assert "복음(伏吟)" not in format_qimen_result(QimenResult(ok=True, chart=chart))


@pytest.mark.parametrize(("code", "message"), [
    ("UNSUPPORTED_METHOD", "置閏"),
    ("DEPENDENCY_MISSING", "DE440s"),
])
def test_format_bounded_errors(code, message):
    text = format_qimen_result(QimenResult.error(code, "/untrusted/internal/detail"))
    assert message in text and "계산 결과가 아님" in text
    assert "/untrusted/internal/detail" not in text
