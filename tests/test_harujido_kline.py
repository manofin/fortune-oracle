"""tests/test_harujido_kline.py

운세 K선 모듈 테스트.
life-kline 개념 참고 (miounet11/life-kline, Apache-2.0) — 표현 방식만 적용,
전체 앱/서버는 통합하지 않음.
"""

import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins"))

from hermes_ext.harujido.core import get_daily_candle_score
from hermes_ext.harujido.daily_reading import prepare_kline_reading
from hermes_ext.harujido.kline import (
    FortuneCandle,
    build_daily_candle,
    build_monthly_kline,
    build_yearly_kline,
    summarize_kline,
    render_life_kline,
    render_month_kline,
    kline_card_phase1_fallback,
)


# ---------------------------------------------------------------------------
# 1. FortuneCandle 값 범위 0~100 테스트
# ---------------------------------------------------------------------------

def test_candle_values_in_range():
    candle = build_daily_candle(profile={"birth_date": "1990-05-15", "birth_time": "07:30", "gender": "male"}, target_date=date(2026, 5, 25))
    for attr in ("open", "close", "high", "low"):
        val = getattr(candle, attr)
        assert 0.0 <= val <= 100.0, f"{attr}={val} out of range"


# ---------------------------------------------------------------------------
# 2. high >= max(open, close), low <= min(open, close) invariant 테스트
# ---------------------------------------------------------------------------

def test_candle_ohlc_invariant():
    for day in range(1, 32):
        try:
            d = date(2026, 5, day)
        except ValueError:
            break
        candle = build_daily_candle(profile={"birth_date": "1990-05-15", "birth_time": "07:30", "gender": "male"}, target_date=d)
        assert candle.high >= max(candle.open, candle.close), (
            f"{d}: high={candle.high} < max(open={candle.open}, close={candle.close})"
        )
        assert candle.low <= min(candle.open, candle.close), (
            f"{d}: low={candle.low} > min(open={candle.open}, close={candle.close})"
        )


def test_candle_manual_invariant_enforcement():
    """생성자에 잘못된 값을 넣어도 invariant가 자동 교정되는지 확인."""
    c = FortuneCandle(
        date=date(2026, 1, 1),
        open=60.0,
        close=80.0,
        high=50.0,   # 잘못됨 — open/close보다 낮음
        low=90.0,    # 잘못됨 — open/close보다 높음
    )
    assert c.high >= max(c.open, c.close)
    assert c.low <= min(c.open, c.close)
    assert 0.0 <= c.high <= 100.0
    assert 0.0 <= c.low <= 100.0


# ---------------------------------------------------------------------------
# 3. group/room redaction 테스트 — kline 출력에도 적용
# ---------------------------------------------------------------------------

def test_kline_output_does_not_contain_raw_birth_fields():
    profile = {
        "birth_date": "1986-01-02",
        "birth_time": "03:04",
        "birth_place": "Seoul",
        "name_hanja": "洪吉童",
        "display_name": "홍길동",
    }
    text = render_life_kline(profile, year=2026, platform="telegram")
    assert "1986-01-02" not in text
    assert "03:04" not in text
    assert "Seoul" not in text
    assert "洪吉童" not in text
    # display_name은 허용
    assert "홍길동" in text


def test_kline_summarize_includes_disclaimer():
    candles = build_monthly_kline(profile={"birth_date": "1990-05-15", "birth_time": "07:30", "gender": "male"}, year=2026, month=5)
    text = summarize_kline(candles)
    assert "오락" in text and "자기성찰" in text
    assert "의학" in text and "투자" in text and "법률" in text


@pytest.mark.parametrize("spread", [3, 7, 25])
def test_month_summary_scales_bars_and_matches_chart_symbols(spread):
    low, high = 59, 59 + spread
    middle = (low + high) / 2
    scores = [middle] * 29 + [low, high]
    candles = [
        FortuneCandle(date(2026, 12, day), previous, score, max(previous, score), min(previous, score))
        for day, (previous, score) in enumerate(zip([middle] + scores, scores), start=1)
    ]
    text = summarize_kline(candles)
    assert f"평균 지수 {middle:.1f}" in text
    assert "상승일 1 · 하락일 1 · 보합일 29" in text
    assert "12/29 ● ████░░░░" in text
    assert "12/30 ▼ ░░░░░░░░" in text
    assert "12/31 ▲ ████████" in text


def test_constant_series_bars_are_centered():
    candles = [FortuneCandle(date(2026, 12, day), 66, 66, 66, 66) for day in range(1, 32)]
    text = summarize_kline(candles)
    assert text.count("● ████░░░░") == 7


def test_month_title_and_counts_match_for_command_and_web():
    profile = {"birth_date": "1990-05-15", "birth_time": "07:30", "gender": "male"}
    summary = render_month_kline(profile, year=2026, month=12, platform="line")
    reading = prepare_kline_reading(profile, args="2026-12")
    assert reading["ok"] and reading["text"] == summary
    assert summary.startswith("2026년 12월 일진 흐름")
    assert all(term not in summary for term in ("운세 K선", "양봉", "음봉", "도지", "마감 지수"))


# ---------------------------------------------------------------------------
# 7. /kline_card Phase 1 text fallback 테스트
# ---------------------------------------------------------------------------

def test_kline_card_phase1_returns_text_fallback():
    for platform in ("telegram", "line"):
        result = kline_card_phase1_fallback(platform)
        assert "Phase 2" in result
        assert isinstance(result, str)
        assert len(result) > 0


def test_get_daily_candle_score_in_range():
    score = get_daily_candle_score(profile={"birth_date": "1990-05-15", "birth_time": "07:30", "gender": "male"})
    assert 0.0 <= score <= 100.0
