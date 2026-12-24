"""Marked months and their calendar: one rule for everyone, distinct advice, no birth data."""
from datetime import date, datetime, timedelta, timezone
from difflib import SequenceMatcher
from itertools import combinations, product
import re

import _harujido_paths  # noqa: F401
from hermes_ext.harujido import new_year_monthly as monthly
from hermes_ext.harujido import new_year_timing as timing

BRANCHES = "寅卯辰巳午未申酉戌亥子丑"
STEMS = "壬癸甲乙丙丁戊己庚辛壬癸"  # 2027 months
STAMP = datetime(2026, 12, 24, tzinfo=timezone.utc)


MONTHLY = [*(line for sides in monthly.ELEMENT_ACTIONS.values() for lines in sides for line in lines),
           *(line for lines in monthly.MORE_ACTIONS.values() for line in lines), *monthly.QUIET_ACTIONS]


def periods_for(day, others, cycle_branch):
    """Real contact rules on simplified month dates."""
    chart = {"day": "乙" + day, **{key: "甲" + branch for key, branch in zip(("year", "month", "time"), others)}}
    cycle = {"is_current": True, "stem": "丁", "branch": cycle_branch, "pillar": "丁" + cycle_branch, "ten_god": "식신"}
    natal, months = {pillar[1] for pillar in chart.values()}, []
    for index, (stem, branch) in enumerate(zip(STEMS, BRANCHES)):
        month = {"stem": stem, "branch": branch, "pillar": stem + branch, "ten_god": "",
                 "start_date": (date(2027, 2, 4) + timedelta(days=30 * index)).isoformat(),
                 "end_date": (date(2027, 2, 4) + timedelta(days=30 * index + 29)).isoformat()}
        month["contacts"] = monthly._natal_contacts(month, day, natal) + monthly._dayun_contacts(month, cycle)
        months.append(month)
    return timing.pick_periods(months, chart, {"cycles": [cycle]})


HARMONY = {**(pairs := dict(zip("子寅卯辰巳午", "丑亥戌酉申未"))), **{b: a for a, b in pairs.items()}}
CLASH = {**(pairs := dict(zip("子丑寅卯辰巳", "午未申酉戌亥"))), **{b: a for a, b in pairs.items()}}
TRINES = ("申子辰", "亥卯未", "寅午戌", "巳酉丑")


def test_every_chart_gets_exactly_the_months_its_rule_names():
    """Restate the printed rule without the engine and compare every branch combination."""
    counts = set()
    for day, cycle in product(BRANCHES, repeat=2):
        for others in product(BRANCHES, repeat=3):
            missing = set(next(trine for trine in TRINES if day in trine)) - {day, *others}
            gather = {HARMONY[day], HARMONY[cycle], *(missing if len(missing) == 1 else ())}
            check = {CLASH[day], CLASH[cycle], day}
            periods = periods_for(day, others, cycle)
            found = {side: {BRANCHES[(period.start - date(2027, 2, 4)).days // 30]
                            for period in periods if period.side == side} for side in (timing.GATHER, timing.CHECK)}
            assert found == {timing.GATHER: gather - check, timing.CHECK: check}
            assert len(periods) == len(gather | check)
            counts.add((len(gather - check), len(check)))
    assert {gather for gather, _ in counts} == {0, 1, 2, 3} and {check for _, check in counts} == {2, 3}


def test_a_check_outranks_a_gathering_in_the_same_month_and_keeps_both_reasons():
    # Day 亥 meets 寅 in harmony while the ten-year branch 申 clashes with it.
    shared = next(period for period in periods_for("亥", "子子子", "申") if period.kind == "대운 충")
    assert shared.side == timing.CHECK and shared.also == ("일지 합",)


def test_advice_differs_for_every_reason_and_from_the_monthly_table():
    copies = list(timing.COPY.values())
    lines = [line for copy in copies for line in (copy.meaning, copy.do, copy.defer, copy.question)]
    old = [*monthly.FOCUS_QUESTIONS.values(), *MONTHLY]
    for left, right in [*combinations(lines, 2), *product(lines, old)]:
        if left.endswith("구간") and right.endswith("구간"):
            assert left != right
        else:
            assert SequenceMatcher(None, left, right).ratio() < .62, (left, right)
    assert not re.search("반드시|무조건|보장|적중|교차 검증|성공|실패|손해|불운|흉|재앙|리스크", " ".join(lines) + timing.NOTICE)


def test_monthly_actions_are_distinct_and_repeat_only_when_every_line_is_used():
    for left, right in combinations(MONTHLY, 2):
        assert SequenceMatcher(None, left, right).ratio() < .72, (left, right)
    used, contact = set(), monthly.Contact("보완", "보완 토", MONTHLY[0], tuple(MONTHLY[1:4]))
    year = [monthly._action([contact], used) for _ in range(12)]
    assert year == [*MONTHLY[:4], *monthly.QUIET_ACTIONS]


def test_calendar_is_valid_free_all_day_events_without_birth_data():
    periods = periods_for("亥", "卯亥申", "未")
    raw = timing.build_calendar(periods, report_id="sample", stamp=STAMP)
    assert raw.endswith("END:VCALENDAR\r\n") and "\n" not in raw.replace("\r\n", "")
    assert all(len(line.encode()) <= 75 for line in raw.split("\r\n"))
    text = raw.replace("\r\n ", "")
    assert text.count("BEGIN:VEVENT") == text.count("TRANSP:TRANSPARENT") == len(periods) == 6
    assert len(set(re.findall("UID:(.*)", text))) == 6
    for period in periods:
        assert (f"DTSTART;VALUE=DATE:{period.start:%Y%m%d}\r\n"
                f"DTEND;VALUE=DATE:{period.start + timedelta(days=1):%Y%m%d}\r\n") in text
        assert f"SUMMARY:[하루지도] {period.side} 시작 ({timing.short_range(period)})\r\n" in text
    # A shared calendar must not reveal the chart.
    assert not re.search("[甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌亥]", text)
    assert timing._escape("a,b;c\\d\n") == "a\\,b\\;c\\\\d\\n"
