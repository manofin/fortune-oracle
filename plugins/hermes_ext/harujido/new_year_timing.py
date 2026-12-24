"""Pick the few months worth marking in a year report, and export them to a calendar.

Six contacts qualify. A person's day branch and current ten-year branch each meet one
harmony and one clash a year, the day branch meets itself once, and at most one month
completes a natal trine. That bounds each side at three without padding or trimming.
Heavenly-stem harmonies, partial trines and helpful elements stay in the monthly table.
"""
from dataclasses import dataclass
from datetime import date, timedelta

from .bazi_reference import BRANCH_THREE_HARMONIES

GATHER, CHECK = "힘을 모을 때", "점검할 때"
BRANCH_READINGS = dict(zip("子丑寅卯辰巳午未申酉戌亥", "자축인묘진사오미신유술해", strict=True))
NOTICE = "사건이나 결과를 예측하지 않아요. 결정을 앞두고 한 번 더 살펴볼 때를 골랐어요."


@dataclass(frozen=True)
class Copy:
    side: str
    label: str
    meaning: str
    do: str
    defer: str
    question: str


# In order of precedence. A check outranks a gathering that falls in the same month.
COPY = {
    "일지 충": Copy(
        CHECK, "일지 충", "일상 리듬이 부딪히는 구간",
        "바뀔 수 있는 약속마다 대안을 하나씩 적어 두세요.",
        "감정이 올라온 자리에서 내리는 결론은 하루 미뤄 두세요.",
        "지금 서두르는 까닭은 일 때문인가요, 기분 때문인가요?"),
    "대운 충": Copy(
        CHECK, "대운 충", "10년 흐름과 이달의 방향이 엇갈리는 구간",
        "올해 계획을 그대로 둘 것과 바꿀 것으로 나눠 적어 보세요.",
        "되돌리기 어려운 결정은 다른 사람의 의견을 들은 뒤로 미뤄 두세요.",
        "이 결정을 되돌리려면 무엇이 필요한가요?"),
    # "동지" alone reads as the winter solstice, so the page says what happens instead.
    "일지 동지": Copy(
        CHECK, "일지 겹침", "늘 하던 방식이 한 번 더 겹치는 구간",
        "습관처럼 이어 온 구독과 모임을 하나씩 다시 살펴보세요.",
        "‘하던 대로’ 하는 연장과 갱신은 조건을 다시 읽은 뒤로 미뤄 두세요.",
        "오늘 처음 시작한다면 이 일을 또 고를까요?"),
    "일지 합": Copy(
        GATHER, "일지 합", "내 일상과 이달이 짝을 이루는 구간",
        "혼자 하던 일 하나를 골라 함께할 사람에게 먼저 제안해 보세요.",
        "‘혼자 할게요’라는 대답은 잠시 넣어 두세요.",
        "누구와 함께하면 이 일이 더 쉬워질까요?"),
    "삼합": Copy(
        GATHER, "삼합 완성", "떨어져 있던 세 글자가 한데 모이는 구간",
        "따로 모아 둔 자료와 메모를 묶어 완성본 하나를 만들어 보세요.",
        "새 일을 벌이는 것은 이 묶음을 끝낸 뒤로 미뤄 두세요.",
        "이미 갖고 있는데 쓰지 않는 것은 무엇인가요?"),
    "대운 합": Copy(
        GATHER, "대운 육합", "10년 흐름과 이달이 같은 쪽을 향하는 구간",
        "오래 이어 갈 일에 쓸 시간을 매주 같은 요일로 정해 두세요.",
        "오래 걸릴 새 부탁은 답을 다음 달로 미뤄 두세요.",
        "3년 뒤에도 계속하고 싶은 일은 무엇인가요?"),
}


@dataclass(frozen=True)
class Period:
    kind: str
    start: date
    end: date
    evidence: str
    others: tuple[str, ...] = ()  # Kinds of the other contacts in the same month.

    @property
    def copy(self):
        return COPY[self.kind]

    @property
    def side(self):
        return self.copy.side

    @property
    def also(self):
        return tuple(COPY[kind].label for kind in self.others)


def _qualifies(contact):
    if contact.kind == "대운 합":
        return "육합" in contact.label
    return contact.kind in COPY and (contact.kind != "삼합" or contact.label.endswith("완성"))


def _named(branches):
    return "·".join(f"{BRANCH_READINGS[branch]}({branch})" for branch in branches)


def _evidence(kind, month, day_branch, natal_branches, cycle):
    if kind.startswith("대운"):
        mine = f"지금 대운 {_named(cycle['branch'])}"
    elif kind == "삼합":
        group = next(g for g in BRANCH_THREE_HARMONIES if {day_branch, month["branch"]} <= set(g))
        mine = f"내 사주 {_named(b for b in group if b in natal_branches)}"
    else:
        mine = f"태어난 날 {_named(day_branch)}"
    return f"{mine} · 이달 {_named(month['branch'])}"


def pick_periods(months, eight_char, dayun):
    """Return marked months in date order. ``months`` come from ``build_monthly_reflection``."""
    day_branch = eight_char["day"][1]
    natal_branches = {pillar[1] for pillar in eight_char.values()}
    cycle = next((cycle for cycle in dayun.get("cycles", []) if cycle["is_current"]), None)
    periods = []
    for month in months:
        kinds = [contact.kind for contact in month["contacts"] if _qualifies(contact)]
        if kinds:
            kind, *others = sorted(kinds, key=list(COPY).index)
            periods.append(Period(
                kind, date.fromisoformat(month["start_date"]), date.fromisoformat(month["end_date"]),
                _evidence(kind, month, day_branch, natal_branches, cycle),
                tuple(others)))
    return periods


def short_range(period):
    return f"{period.start.month}/{period.start.day}~{period.end.month}/{period.end.day}"


def _escape(value):
    return value.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line):
    """Fold at 75 octets without splitting a character (RFC 5545, section 3.1)."""
    rows, size = [""], 0
    for char in line:
        width = len(char.encode())
        if size + width > 75:
            rows.append(" ")
            size = 1
        rows[-1] += char
        size += width
    return "\r\n".join(rows)


def build_calendar(periods, *, report_id, stamp):
    """One all-day event on each first day. Names, birth data and pillars stay out.

    ``report_id`` keeps a second import from duplicating events. It must be random or
    fictional, never derived from a birthday. ``stamp`` is an aware UTC datetime.
    """
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Harujido//New Year Timing//KO",
             "CALSCALE:GREGORIAN", "METHOD:PUBLISH"]
    for period in periods:
        copy = period.copy
        description = "\n".join((
            f"기간: {period.start.year}년 {period.start.month}월 {period.start.day}일"
            f"~{period.end.year}년 {period.end.month}월 {period.end.day}일",
            f"근거: {' · '.join((copy.label, *period.also))} ({copy.meaning})", "",
            f"할 일: {copy.do}", f"미룰 일: {copy.defer}", f"확인할 질문: {copy.question}", "", NOTICE))
        lines += [
            "BEGIN:VEVENT", f"UID:{period.start:%Y%m%d}-{report_id}@harujido.kr", f"DTSTAMP:{stamp:%Y%m%dT%H%M%SZ}",
            f"DTSTART;VALUE=DATE:{period.start:%Y%m%d}",
            f"DTEND;VALUE=DATE:{period.start + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{_escape(f'[하루지도] {period.side} 시작 ({short_range(period)})')}",
            f"DESCRIPTION:{_escape(description)}",
            # Mark the day as free so it never blocks a meeting.
            "TRANSP:TRANSPARENT", "END:VEVENT"]
    return "\r\n".join(map(_fold, [*lines, "END:VCALENDAR"])) + "\r\n"
