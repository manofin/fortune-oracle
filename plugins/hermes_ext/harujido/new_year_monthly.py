"""Korean solar-month boundaries and natal contacts for the printed year report."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .bazi_reference import (
    BRANCH_CLASHES, BRANCH_SIX_HARMONIES, BRANCH_THREE_HARMONIES, STEM_COMBINATIONS,
)
from .ephemeris import EphemerisUnavailable
from .reading_narrative import POLE_LABELS, _chapter_winner
from .solar_terms import SOLAR_TERMS, solar_terms_for_year

SEOUL = ZoneInfo("Asia/Seoul")
MONTH_TERMS = tuple(term.korean for term in sorted(
    (term for term in SOLAR_TERMS if term.is_jie), key=lambda term: (term.longitude - 315) % 360
))


def _bridge_instant(value):
    instant = datetime.fromisoformat(value)
    if instant.utcoffset() != timedelta(hours=8):
        raise ValueError("절입 시각의 계산 기준을 확인할 수 없습니다.")
    return instant.astimezone(SEOUL)


def solar_month_boundaries(precise):
    """Return the 13 ordered, aware boundaries and their calculation source."""
    year = precise["year"]
    if 1850 <= year <= 2148:
        try:
            current, following = (solar_terms_for_year(y, tz=SEOUL) for y in (year, year + 1))
        except EphemerisUnavailable:
            pass
        else:
            this_year, next_year = ({event.term.korean: event.instant for event in events if event.term.is_jie}
                                    for events in (current, following))
            return (
                tuple(this_year[term] for term in MONTH_TERMS[:-1])
                + (next_year["소한"], next_year["입춘"]),
                "skyfield-de440s",
            )
    try:
        values = [month["start_at"] for month in precise["months"]] + [precise["next_start_at"]]
        return tuple(map(_bridge_instant, values)), "lunar-javascript"
    except (KeyError, TypeError, ValueError):
        raise ValueError("절입 시각을 한국 시간으로 변환하지 못했습니다.") from None


def localize_seun(precise):
    """Copy a bridge year for print. Leave the bridge's web payload untouched."""
    boundaries, source = solar_month_boundaries(precise)
    if len(boundaries) != 13 or any(a.date() >= b.date() for a, b in zip(boundaries, boundaries[1:])):
        raise ValueError("한국 시간 기준 절입 순서를 확인하지 못했습니다.")
    months = [
        {**month, "term": term, "start_date": start.date().isoformat(),
         "end_date": (end.date() - timedelta(days=1)).isoformat(),
         "start_kst": start.strftime("%Y-%m-%d %H:%M")}
        for month, term, start, end in zip(precise["months"], MONTH_TERMS, boundaries[:-1], boundaries[1:], strict=True)
    ]
    return {**precise, "months": months, "source": source, "current_month_index": 0,
            "standard_time": all(start.utcoffset() == timedelta(hours=9) for start in boundaries),
            "start_date": months[0]["start_date"], "end_date": months[-1]["end_date"]}


@dataclass(frozen=True)
class Contact:
    kind: str
    label: str
    action: str
    more: tuple[str, ...] = ()

    @property
    def lines(self):
        return (self.action, *(self.more or MORE_ACTIONS.get(self.kind, ())))


CONTACT_PRIORITY = ("일지 충", "대운 충", "일지 합", "대운 합", "대운 중첩", "일지 동지", "삼합", "보완", "주의")
# Element -> (helpful, caution). A later month takes the next unused line.
ELEMENT_ACTIONS = {
    "목": (("작은 초안을 시작해 보세요.", "배우고 싶던 것 하나를 첫 장만 펼쳐 보세요.",
           "키워 볼 생각을 세 줄로 적어 보세요.", "먼저 안부를 묻고 싶던 사람에게 연락해 보세요."),
          ("새로 펼칠 일은 하나만 남겨 보세요.", "지금 벌여 놓은 일이 몇 개인지 세어 보세요.",
           "계획을 더하기 전에 지난 계획 하나를 지워 보세요.", "급히 키우던 일은 속도를 한 단계 낮춰 보세요.")),
    "화": (("생각 한 가지를 직접 전해 보세요.", "고마웠던 일을 그 사람에게 바로 말해 보세요.",
           "하고 있는 일을 한 문장으로 소개해 보세요.", "완성 전이라도 한 사람에게 보여 주세요.",
           "잘된 일 하나를 주변에 알려 보세요."),
          ("답을 보내기 전에 속도를 늦춰 보세요.", "말하기 전에 상대의 말을 한 번 되짚어 보세요.",
           "저녁 일정 하나를 비우고 쉬어 보세요.", "꼭 필요하지 않은 알림을 꺼 두세요.")),
    "토": (("미룬 일 하나에 날짜를 붙이세요.", "자주 찾는 물건과 파일의 자리를 정해 보세요.",
           "맡은 일이 얼마나 남았는지 숫자로 적어 보세요.", "내일 가장 먼저 할 일을 전날 밤에 정해 두세요.",
           "약속한 일을 어디까지 지켰는지 표시해 보세요."),
          ("더 붙들고 있을 일인지 점검해 보세요.", "혼자 떠맡은 일 하나를 나눠 보세요.",
           "굳어진 순서 하나를 바꿔 보세요.", "걱정거리를 할 수 있는 일과 없는 일로 갈라 보세요.")),
    "금": (("덜 중요한 항목 하나를 덜어 보세요.", "쓰지 않는 물건 세 개를 정리해 보세요.",
           "어디까지 하면 끝인지 한 줄로 적어 보세요.", "거절할 일 하나에 짧게 답해 보세요."),
          ("기준이 너무 촘촘한지 살펴보세요.", "고칠 점보다 잘된 점을 먼저 적어 보세요.",
           "80점이면 넘길 일을 하나 정해 보세요.", "남에게 건넬 지적은 한 가지만 고르세요.")),
    "수": (("답하기 전에 질문 하나를 적으세요.", "하루 10분은 화면 없이 쉬어 보세요.",
           "모르는 것 하나를 아는 사람에게 물어보세요.", "자기 전에 오늘 떠오른 생각을 한 줄 남겨 보세요."),
          ("생각을 멈추고 실행할 시각을 정하세요.", "자료를 찾는 시간을 30분으로 묶어 보세요.",
           "작은 고민 하나는 오늘 안에 매듭지어 보세요.", "맴도는 걱정을 종이에 옮겨 적어 보세요.")),
}
# Further lines for contacts that can lead more than one month a year.
MORE_ACTIONS = {
    "대운 합": ("오래 알고 지낸 사람과 앞으로의 계획을 이야기해 보세요.",
             "몇 년째 이어 온 일에서 나와 잘 맞은 점을 적어 보세요."),
    "대운 중첩": ("익숙한 일에 새 방법 하나를 섞어 보세요.",
              "예전에 통한 방법이 지금도 맞는지 작은 일로 시험해 보세요."),
    "삼합": ("서로 모르는 두 사람을 이어 줄 일이 있는지 떠올려 보세요.",),
}
# Months without a contact start here, and so does any month whose own lines are used up.
QUIET_ACTIONS = (
    "평소 방식으로 해 본 결과를 적으세요.", "지금 속도가 편한지 스스로 물어보세요.",
    "지난달과 달라진 점 하나를 적어 보세요.", "걷는 길이나 쉬는 자리를 한 번 바꿔 보세요.",
    "이번 달에 고마웠던 순간을 한 줄로 남기세요.", "고장 난 채로 쓰는 물건이 있는지 둘러보세요.",
    "다음 달로 넘길 일을 두 개까지만 고르세요.", "즐겁게 한 일 하나를 다시 해 볼 날을 잡으세요.",
)
FOCUS_QUESTIONS = {
    "일지 충": "익숙한 반응을 잠시 멈추고 무엇을 다르게 해 볼까요?",
    "대운 충": "장기 계획을 이어 가려면 무엇을 먼저 조정할까요?",
    "일지 합": "함께 할 일에서 내 몫과 상대의 몫을 어떻게 나눌까요?",
    "대운 합": "이번 달에 맡은 일 중 장기 목표에 바로 보탤 수 있는 것은 무엇인가요?",
    "대운 중첩": "오래 쓰던 방식 중 앞으로도 유지할 한 가지는 무엇인가요?",
    "보완": "보완할 오행의 실천을 이번 주 어느 일에 먼저 써 볼까요?",
    "주의": "시간이나 힘을 지나치게 쓰고 있는 일 중 어디부터 줄여 볼까요?",
    "일지 동지": "자주 되풀이한 행동 중 언제 가장 편하게 해냈나요?",
    "삼합": "따로 해 오던 일에서 함께 해 볼 만한 두 가지는 무엇인가요?",
}


def _matches(pairs, left, right):
    return (left, right) in pairs or (right, left) in pairs


def day_branch_contacts(day_branch, month_branch):
    """Identify the two pairwise contacts with the natal day branch."""
    return (
        _matches(BRANCH_CLASHES, day_branch, month_branch),
        _matches(BRANCH_SIX_HARMONIES, day_branch, month_branch),
    )


def _natal_contacts(month, day_branch, natal_branches):
    branch = month["branch"]
    contacts = []
    clash, harmony = day_branch_contacts(day_branch, branch)
    if clash:
        contacts.append(Contact("일지 충", "일지 충", "늘 하던 반응과 다른 선택 하나를 적으세요."))
    if harmony:
        contacts.append(Contact("일지 합", "일지 합", "함께 할 일의 역할을 먼저 정해 보세요."))
    if day_branch == branch:
        contacts.append(Contact("일지 동지", "일지 겹침", "되풀이한 습관 한 가지를 기록해 보세요."))
    for group, element in BRANCH_THREE_HARMONIES.items():
        if day_branch != branch and {day_branch, branch} <= set(group):
            completes = branch not in natal_branches and set(group) - {branch} <= natal_branches
            label = f"삼합 {element} {'완성' if completes else '동참'}"
            contacts.append(Contact("삼합", label, "함께 쓰면 도움이 될 방법 둘을 적어 보세요."))
    return contacts


def _dayun_contacts(period, cycle):
    if cycle is None:
        return []
    contacts = []
    if _matches(BRANCH_CLASHES, cycle["branch"], period["branch"]):
        contacts.append(Contact("대운 충", "대운 충", "장기 계획에서 옮길 일정 하나를 정하세요."))
    harmonies = []
    if _matches(BRANCH_SIX_HARMONIES, cycle["branch"], period["branch"]):
        harmonies.append("육합")
    if _matches(STEM_COMBINATIONS, cycle["stem"], period["stem"]):
        harmonies.append("천간")
    if harmonies:
        label = f"대운 합({'·'.join(harmonies)})"
        contacts.append(Contact("대운 합", label, "지금 하는 일을 장기 목표 하나에 연결해 보세요."))
    overlap = []
    if cycle["pillar"] == period["pillar"]:
        overlap.append("간지")
    elif cycle["branch"] == period["branch"]:
        overlap.append("지지")
    if cycle["ten_god"] and cycle["ten_god"] == period["ten_god"]:
        overlap.append("십성")
    if overlap:
        label = f"대운 중첩({'·'.join(overlap)})"
        contacts.append(Contact("대운 중첩", label, "오래 반복한 방식이 여전히 편한지 확인하세요."))
    return contacts


def _rank(contact):
    return CONTACT_PRIORITY.index(contact.kind)


def _action(contacts, used):
    """Advice for the leading contact, skipping lines an earlier month already gave."""
    lines = [*(line for contact in contacts for line in contact.lines), *QUIET_ACTIONS]
    line = next((line for line in lines if line not in used), lines[0])
    used.add(line)
    return line


def _temperament(chapters, kind):
    preferred = ("relationships" if kind.startswith("일지") else "work" if kind.startswith("대운")
                 else "resources" if kind in ("보완", "주의") else "temperament")
    themes = [chapter for chapter in chapters if chapter["group"] == "themes"]
    for chapter in sorted(themes, key=lambda chapter: chapter["id"] != preferred):
        pole = _chapter_winner(chapter["paragraph_blocks"][0])
        if pole in POLE_LABELS:
            return f"{chapter['title']} 장에서 앞선 ‘{POLE_LABELS[pole]}’"
    return "기질 장에서 살핀 평소 반응"


def build_monthly_reflection(seun, eight_char, dayun, yongshen, chapters):
    """Derive contacts once for both the monthly table and quarterly worksheet."""
    day_branch = eight_char["day"][1]
    natal_branches = {pillar[1] for pillar in eight_char.values()}
    cycle = next((cycle for cycle in dayun.get("cycles", []) if cycle["is_current"]), None)
    favorable, caution = yongshen.favorable_elements, yongshen.caution_elements
    months, used = [], set()
    for month in seun["months"]:
        contacts = _natal_contacts(month, day_branch, natal_branches) + _dayun_contacts(month, cycle)
        elements = {month["stem_element"], month["branch_element"]}
        for kind, preferred, action_index in (("보완", favorable, 0), ("주의", caution, 1)):
            matched = [element for element in preferred if element in elements]
            if matched:
                first, *more = (line for element in matched for line in ELEMENT_ACTIONS[element][action_index])
                contacts.append(Contact(kind, f"{kind} {'·'.join(matched)}", first, tuple(more)))
        contacts.sort(key=_rank)
        months.append({**month, "contacts": contacts, "action": _action(contacts, used),
                       "calendar_month": int(month["start_date"][5:7])})

    summary = []
    if cycle:
        annual = seun["seun"]
        labels = " · ".join(contact.label for contact in _dayun_contacts(annual, cycle)) or "합·충·중첩 없음"
        summary.append(f"대운 {cycle['pillar']} {cycle['ten_god']}({cycle['start_year']}~{cycle['end_year']}년) "
                       f"× 세운 {annual['pillar']} · {labels}")
    for kind in ("일지 합", "일지 충", "보완"):
        hits = [str(month["calendar_month"]) for month in months if any(c.kind == kind for c in month["contacts"])]
        name = f"일지 {day_branch} {kind[-1]}" if kind.startswith("일지") else f"보완 {'·'.join(favorable)}"
        if kind != "보완" or favorable:
            summary.append(f"{name} {'·'.join(hits) + '월' if hits else '해당 월 없음'}")

    quarters = []
    for start in range(0, len(months), 3):
        period = months[start:start + 3]
        focus = min(period, key=lambda month: _rank(month["contacts"][0]) if month["contacts"]
                    else len(CONTACT_PRIORITY) + 1)
        contact = focus["contacts"][0] if focus["contacts"] else None
        kind = contact.kind if contact else ""
        theme = _temperament(chapters, kind)
        context = [f"일지 {day_branch}"]
        if cycle:
            context.append(f"대운 {cycle['pillar']} {cycle['ten_god']}")
        if favorable:
            context.append(f"보완 오행 {'·'.join(favorable)}")
        point = focus["action"] if contact else "기록한 행동 중 다음 달에도 할 일을 하나 고르세요."
        quarters.append({
            "focus": focus, "start_date": period[0]["start_date"], "end_date": period[-1]["end_date"],
            "context": " · ".join(context),
            "theme": theme, "point": point,
            "question": FOCUS_QUESTIONS.get(kind, "이달에 해 볼 작은 행동을 언제 시작할까요?"),
        })
    return {"months": months, "summary": summary, "quarters": quarters}
