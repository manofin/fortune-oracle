"""'AI 질문용 원국 복사': real chart payloads in, plain text without birth details out."""
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

from _harujido_paths import repo_path

sys.path.insert(0, repo_path("web"))
from harujido_web import service

STATIC = Path(repo_path("web/harujido_web/static"))
BIRTH = {"birth_date": "1992-03-08", "birth_time": "07:30", "gender": "female", "timezone": "Asia/Seoul",
         "display_name": "가상별명"}
REQUEST = "위 간지를 다시 계산하지 말고 그대로 써서, 풀이마다 어떤 글자가 근거인지 밝혀 주세요."


def chart_for(**changes):
    return service.chart(service.validate_birth({**BIRTH, **changes}))


def copied(chart, precision="exact"):
    """Run the shipped module with app.js's own pillar tables."""
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    tables = app[app.index("const STEMS ="):app.index("const TZ_LABEL")]
    glyphs = app[app.index("function glyph("):app.index("function tile(")]
    script = (STATIC / "chart-copy.js").read_text(encoding="utf-8") + tables + glyphs + """
import { readFileSync } from "node:fs";
const [chart, precision] = JSON.parse(readFileSync(0, "utf8"));
process.stdout.write(JSON.stringify(chartText(chart, precision, pillarGlyphs)));
"""
    result = subprocess.run(["node", "--input-type=module", "-e", script], input=json.dumps([chart, precision]),
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_copies_pillars_current_luck_year_and_basis_in_the_agreed_order():
    chart = chart_for()
    luck, year = chart["dayun"]["cycles"][0], chart["seun"]["seun"]
    dots = lambda value: ".".join(str(int(part)) for part in value.split("-"))
    assert copied(chart).split("\n") == [
        "[사주 원국]", "년주: 임신(壬申)", "월주: 계묘(癸卯)", "일주: 계미(癸未)", "시주: 병진(丙辰)", "",
        f"현재 대운: {luck['pillar_korean']}({luck['pillar']}) {luck['start_year']}~{luck['end_year']}년",
        f"올해 세운: {year['pillar_korean']}({year['pillar']}) {dots(year['start_date'])}~{dots(year['end_date'])}",
        "계산 기준: 시계 시각(진태양시 보정 안 함), 년주는 입춘·월주는 절기·일주는 자정 기준", "", REQUEST]


@pytest.mark.parametrize("changes", ({}, {"use_true_solar_time": True, "solar_longitude": 126.978}, {"birth_time": ""}))
def test_never_copies_birth_details(changes):
    text = copied(chart_for(**changes))
    for private in ("가상별명", "1992", "03-08", "3.8", "3월 8일", "07:30", "126.9", "Asia/Seoul", "여성", "female"):
        assert private not in text, private
    assert not re.search(r"\d{1,2}:\d{2}", text)


def test_true_solar_time_changes_the_hour_and_says_luck_does_not_use_it():
    text = copied(chart_for(use_true_solar_time=True, solar_longitude=126.978))
    assert "시주: 을묘(乙卯)" in text
    assert "계산 기준: 일주·시주는 진태양시, " in text and text.count("대운은 시계 시각으로 계산") == 1


def test_day_pillar_basis_matches_the_engine_around_midnight():
    late = copied(chart_for(birth_time="23:30"))
    after = copied(chart_for(birth_date="1992-03-09", birth_time="00:30"))
    assert "일주: 계미(癸未)\n시주: 갑자(甲子)" in late and "일주: 갑신(甲申)\n시주: 갑자(甲子)" in after


def test_missing_inputs_are_named_instead_of_guessed():
    unknown = copied(chart_for(birth_time=""))
    assert "월주: 계묘(癸卯)" in unknown and "시주: 모름" in unknown
    assert "현재 대운: 계산하지 않음" in unknown and "계산 기준: 출생시각 모름, " in unknown
    # A solar term changed on this day, so the month depends on the unknown time.
    assert "월주: 출생시각을 몰라 정하지 못함" in copied(chart_for(birth_date="1992-03-05", birth_time=""))
    assert "현재 대운: 계산하지 않음" in copied(chart_for(gender="unknown"))
    assert "계산 기준: 선택한 시진(" in copied(chart_for(birth_time="08:00", birth_time_precision="shichen"), "shichen")


def test_withholds_luck_when_a_solar_term_falls_inside_the_chosen_shichen():
    chart = chart_for(birth_date="1992-02-04", birth_time="22:00", birth_time_precision="shichen")
    text = copied(chart, "shichen")
    assert "현재 대운: 계산하지 않음" in text
    assert "주의: 선택한 시진 범위 안에 절입 시각이 걸려 있어 실제 출생 시각에 따라 년·월주가 달라질 수 있어요." in text
    assert "주의:" not in copied(chart_for())


@pytest.mark.parametrize("chart", (None, {"ok": False}, {"ok": True, "pillars": {}}))
def test_no_chart_gives_nothing_to_copy(chart):
    assert copied(chart) == ""


def test_both_reset_paths_drop_the_copied_chart():
    app = (STATIC / "app.js").read_text(encoding="utf-8")
    for name in ("empty", "clearResults"):
        body = app[app.index(f"function {name}() {{"):]
        assert "resetChartDeck();" in body[:body.index("\n}\n")], name
    assert 'function resetChartDeck() { copyChart = null; $("chart-copy")?.remove();' in app


def test_module_loads_on_demand_and_sends_nothing():
    module = (STATIC / "chart-copy.js").read_text(encoding="utf-8")
    assert "chart-copy.js" not in (STATIC / "index.html").read_text(encoding="utf-8")
    assert (STATIC / "app.js").read_text(encoding="utf-8").count('import("/assets/chart-copy.js")') == 1
    assert not re.search(r"fetch|XMLHttp|sendBeacon|Storage|cookie|https?:", module)
    for notice in ("이름과 생년월일은 넣지 않아요", "태어난 때를 알아낼 수도 있어요", "외부 AI에 붙여 넣으면"):
        assert notice in module


def test_screen_text_uses_the_core_font():
    from fontTools.ttLib import TTFont
    with TTFont(STATIC / "fonts/pretendard-core.woff2") as font:
        core = set(font.getBestCmap())
    text = (STATIC / "chart-copy.js").read_text(encoding="utf-8")
    assert not {char for char in text if "가" <= char <= "힣" and ord(char) not in core}
