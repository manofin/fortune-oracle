"""Project the daily calculation into one concern and one action to avoid."""

import logging
from typing import NamedTuple

from hermes_ext.harujido.bazi_bridge import calculate_bazi_from_profile
from hermes_ext.harujido.bazi_runtime import reuse_runtime
from hermes_ext.harujido.daily_fortune_engine import (
    _BRANCH_HANZI, _STEM_HANZI, _daily_from_chart, _stem_element, _to_korean_branch, _to_korean_stem,
    natal_branch_relation,
)
from hermes_ext.harujido.localization import local_today


CONCERNS = {
    "money": dict(label="돈", subtitle="지출 · 정산 · 돈 관리", interest_theme="resources"),
    "work": dict(label="일", subtitle="업무 · 공부 · 마감", interest_theme="career"),
    "relationship": dict(label="관계", subtitle="약속 · 대화 · 거리 조절", interest_theme="relationships"),
    "direction": dict(label="방향", subtitle="선택 · 우선순위 · 속도 조절", interest_theme="question"),
}

TEN_GOD_GLOSS = {
    "비견": "내 기준을 세우는 힘",
    "겁재": "서로 몫을 겨루거나 나누는 힘",
    "식신": "꾸준히 손을 써서 만드는 힘",
    "상관": "불편한 방식을 짚어 바꾸는 힘",
    "편재": "흩어진 자원과 기회를 넓게 보는 힘",
    "정재": "금액과 몫을 꼼꼼히 셈하는 힘",
    "편관": "압박 속에서 빠르게 대응하는 힘",
    "정관": "규칙을 지키고 책임을 맡는 힘",
    "편인": "익숙한 문제를 다른 각도에서 읽는 힘",
    "정인": "도움과 배운 내용을 받아들이는 힘",
}


class Guidance(NamedTuple):
    first_line_clause: str
    avoid_action: str
    avoid_reason_core: str


GUIDANCE = {
    "money": {
        "비견": Guidance("같이 살 물건이 있다면 내가 낼 수 있는 금액부터 말해요.",
                       "상대가 정한 예산에 맞춰 부담을 늘리지 마세요.",
                       "내 몫을 스스로 정하려는 마음이 비교로 흐르면 상대 금액이 내 기준이 되기 쉬워요."),
        "겁재": Guidance("공동 구매를 할 때는 주문 전에 각자 낼 몫을 정해요.",
                       "함께 쓸 물건값을 혼자 먼저 내지 마세요.",
                       "같이 혜택을 받는 데 집중하면 나중에 돈을 돌려받을 조건이 흐려지기 쉬워요."),
        "식신": Guidance("반복해서 사는 물건이 있다면 한 번에 쓰는 양부터 재 봐요.",
                       "남은 양을 보지 않고 한 묶음 더 주문하지 마세요.",
                       "손에 익은 생활을 이어가려다 아직 충분한 물건도 먼저 채우고 싶어질 수 있어요."),
        "상관": Guidance("구독료가 불편하게 느껴질 때는 실제로 쓰는 기능에 표시해요.",
                       "환불 조건을 읽기 전에 구독을 해지하지 마세요.",
                       "불편한 결제 방식을 얼른 바꾸려다 해지 시점에 따른 조건을 지나치기 쉬워요."),
        "편재": Guidance("할인 상품을 비교할 때는 배송비까지 더한 금액을 나란히 적어요.",
                       "할인율만 보고 장바구니에 물건을 더 담지 마세요.",
                       "여러 혜택이 한꺼번에 보이면 각각의 할인에 눈이 가서 결제 총액을 놓치기 쉬워요."),
        "정재": Guidance("정산할 금액이 있다면 영수증에서 공통 비용과 개인 비용을 나눠요.",
                       "누가 쓴 항목인지 보기 전에 총액을 똑같이 나누지 마세요.",
                       "정산을 깔끔하게 마치고 싶을수록 계산하기 쉬운 방식이 실제 몫보다 먼저 보일 수 있어요."),
        "편관": Guidance("납부 독촉을 받았다면 고지서에서 납부처와 기한부터 대조해요.",
                       "재촉하는 문자에 적힌 계좌로 바로 송금하지 마세요.",
                       "빨리 해결해야 한다고 느끼면 청구한 곳을 확인하는 절차부터 생략하기 쉬워요."),
        "정관": Guidance("비용을 청구할 일이 있다면 제출 기준에 맞는 증빙부터 챙겨요.",
                       "기준을 확인하기 전에 비용 처리가 된다고 약속하지 마세요.",
                       "맡은 일을 규정대로 끝내려는 마음이 앞서면 익숙한 기준을 이번 건에도 적용하기 쉬워요."),
        "편인": Guidance("결제 내역에 낯선 이름이 있다면 영수증에서 같은 금액을 찾아봐요.",
                       "가맹점 이름만 보고 중복 결제로 판단하지 마세요.",
                       "낯선 단서에 여러 설명을 떠올리다 보면 거래 시각처럼 대조할 수 있는 정보가 뒤로 밀려요."),
        "정인": Guidance("돈 관리 조언을 들었다면 내 고정비에 맞는 항목 하나를 골라요.",
                       "추천받은 예산 비율을 생활비에 그대로 적용하지 마세요.",
                       "믿는 사람의 조언은 잘 들어오지만 그 사람과 내 고정비가 다르다는 점을 놓치기 쉬워요."),
    },
    "work": {
        "비견": Guidance("초안에 의견이 갈릴 때는 내가 지키려는 작업 기준을 한 줄로 적어요.",
                       "공동 문서를 내 방식대로 덮어쓰지 마세요.",
                       "내 방식이 또렷하게 보일수록 동료가 남긴 내용의 쓰임을 묻는 일이 늦어질 수 있어요."),
        "겁재": Guidance("여럿이 맡은 과제가 있다면 아직 담당자가 없는 일을 찾아 나눠요.",
                       "동료의 진행 속도에 맞추려고 맡을 일을 더 가져오지 마세요.",
                       "같이 일하는 사람의 속도가 눈에 들어오면 내 작업량보다 뒤처지지 않는 게 중요해지기 쉬워요."),
        "식신": Guidance("분량이 큰 작업을 할 때는 제출물의 첫 부분을 직접 써 봐요.",
                       "첫 문단을 다듬는 데 작업 시간을 다 쓰지 마세요.",
                       "만든 결과를 손으로 고치는 재미가 붙으면 남은 분량을 챙길 시간이 밀리기 쉬워요."),
        "상관": Guidance("불편한 절차를 바꿀 일이 있다면 막힌 단계와 바꿀 방법을 같이 적어요.",
                       "회의에서 문제만 늘어놓고 끝내지 마세요.",
                       "어디가 비효율적인지 잘 보일수록 듣는 사람이 어디서부터 고칠지 정하기는 어려울 수 있어요."),
        "편재": Guidance("여러 요청을 받았다면 한 번 준비해서 같이 처리할 일을 묶어요.",
                       "새 요청이 올 때마다 작업 창을 바꾸지 마세요.",
                       "두루 손을 대기 쉬운 흐름이라 요청을 하나씩 열다 보면 어디까지 했는지 다시 확인해야 해요."),
        "정재": Guidance("제출할 자료가 있다면 본문의 숫자를 원본 표와 맞춰 봐요.",
                       "합계가 맞는다고 세부 항목을 건너뛰지 마세요.",
                       "확인할 양이 많으면 눈에 띄는 합계를 맞춘 데서 검토를 끝내기 쉬워요."),
        "편관": Guidance("마감이 겹칠 때는 늦어질 항목부터 담당자에게 알려요.",
                       "남은 분량을 세기 전에 오늘 모두 끝내겠다고 답하지 마세요.",
                       "압박을 바로 덜고 싶으면 남은 작업 시간을 따져 보기도 전에 촉박한 시한을 약속하기 쉬워요."),
        "정관": Guidance("제출 형식이 정해져 있다면 시작할 때 안내문의 필수 항목을 옮겨 적어요.",
                       "지난번 양식으로 이번 제출물을 그대로 내지 마세요.",
                       "정해진 틀을 따르는 데 집중하면 양식이 바뀌었는지는 확인을 미루기 쉬워요."),
        "편인": Guidance("막힌 문제가 있다면 같은 재료로 작은 예를 만들어 봐요.",
                       "검토 중인 풀이를 시험해 보기도 전에 새 도구로 바꾸지 마세요.",
                       "다른 풀이가 자꾸 보이면 기존 방법이 어디서 막혔는지 확인하기가 어려워져요."),
        "정인": Guidance("설명을 들으며 배울 때는 배운 절차의 첫 단계를 직접 해 봐요.",
                       "수업 자료를 모으는 일만 하다가 공부를 끝내지 마세요.",
                       "도움이 되는 자료를 받아들이는 데 집중하면 내가 할 수 있는 단계를 확인할 시간이 줄어요."),
    },
    "relationship": {
        "비견": Guidance("약속 장소를 고를 때는 내가 편한 곳과 그 이유를 먼저 말해요.",
                       "내가 익숙한 장소를 상대도 편할 거라고 생각해 정하지 마세요.",
                       "내 기준이 분명할수록 상대가 오는 길이나 편한 시간은 따로 물어야 보일 수 있어요."),
        "겁재": Guidance("약속 준비를 늘 한 사람이 맡는다면 이번에 내가 할 일을 하나 정해요.",
                       "지난번에 누가 더 애썼는지 따지며 부탁하지 마세요.",
                       "서로 들인 수고를 비교하다 보면 지금 나눌 일을 정하기보다 지난 일을 셈하기 쉬워요."),
        "식신": Guidance("안부를 묻고 싶다면 최근에 직접 해 본 일부터 짧게 들려줘요.",
                       "내가 한 일의 과정을 상대 반응을 보지 않고 길게 설명하지 마세요.",
                       "직접 해낸 이야기는 자세히 전하고 싶어져 상대가 근황을 말할 틈이 줄기 쉬워요."),
        "상관": Guidance("서운한 일이 있다면 바라는 다음 행동을 한 가지 말해요.",
                       "상대의 말투를 흉내 내며 지적하지 마세요.",
                       "불편한 대목을 짚는 말이 날카로워지면 바꾸고 싶은 행동보다 비난처럼 들릴 수 있어요."),
        "편재": Guidance("모임 약속을 잡을 때는 후보마다 함께 갈 수 있는 사람을 확인해요.",
                       "참석 의사를 물어보기 전에 단체 예약을 하지 마세요.",
                       "여러 사람과 가능한 자리를 두루 보다가 실제로 누가 올지 확인하는 순서가 밀리기 쉬워요."),
        "정재": Guidance("빌린 물건이 있다면 언제 돌려주면 편할지 상대에게 물어요.",
                       "반납 시간을 혼자 정하지 마세요.",
                       "반납을 끝내는 데 집중할수록 상대가 물건을 받을 수 있는 때를 건너뛰기 쉬워요."),
        "편관": Guidance("갑자기 대화가 거칠어질 때는 다시 이야기할 시간을 먼저 잡아요.",
                       "답장을 재촉받는다고 긴 반박을 바로 보내지 마세요.",
                       "압박을 느끼면 당장 답을 끝내고 싶어서 대화가 길어질 말을 고르기 쉬워요."),
        "정관": Guidance("시간 약속을 바꿔야 할 때는 새로 가능한 시각을 분명히 알려요.",
                       "시간이 바뀐 이유만 보내고 새 시각을 빼먹지 마세요.",
                       "약속을 못 지키게 된 이유를 설명하는 데 마음이 쏠리면 다음 합의가 늦어져요."),
        "편인": Guidance("짧은 답장의 뜻이 헷갈린다면 그 말이 무엇을 가리키는지 물어요.",
                       "읽음 표시만으로 상대가 화났다고 판단하지 마세요.",
                       "빈칸이 있는 대화에서 여러 뜻을 떠올리다 보면 한 가지 해석을 사실처럼 받아들이기 쉬워요."),
        "정인": Guidance("위로를 건넬 때는 이야기를 들어 줄지 도움을 줄지 먼저 물어요.",
                       "내가 듣고 힘이 났던 조언을 상대에게 그대로 권하지 마세요.",
                       "도움을 받았던 기억이 또렷할수록 상대에게도 같은 방식이 편할 거라고 여기기 쉬워요."),
    },
    "direction": {
        "비견": Guidance("남의 선택을 참고할 때는 내게 남기고 싶은 조건을 하나 적어요.",
                       "주변 사람이 고른 순서대로 내 우선순위를 바꾸지 마세요.",
                       "내 기준을 세우려는 중에 의견을 여럿 들으면 비교하기 쉬운 남의 순서가 먼저 눈에 들어와요."),
        "겁재": Guidance("한정된 시간을 나눠 쓸 때는 누가 얼마를 쓰는지부터 적어요.",
                       "기회를 뺏길까 봐 필요 없는 순번까지 잡아 두지 마세요.",
                       "같은 자리를 두고 선택이 겹치면 그 자리가 내 계획에 필요한지보다 선점이 중요해지기 쉬워요."),
        "식신": Guidance("새 방향을 살필 때는 하루 동안 해 볼 수 있는 작은 작업을 정해요.",
                       "손에 익었다는 이유만으로 하던 방식을 그대로 반복하지 마세요.",
                       "손에 익은 방식부터 쓰다 보면 새 방향을 시험해 볼 시간이 밀리기 쉬워요."),
        "상관": Guidance("계획의 한 부분이 답답할 때는 그 단계만 바꿔서 비교해요.",
                       "한 단계가 불편하다고 계획표 전체를 지우지 마세요.",
                       "고칠 점이 또렷하게 들어오면 이미 쓸 만한 단계까지 같은 문제로 묶기 쉬워요."),
        "편재": Guidance("후보가 늘어날 때는 각 선택에 쓸 수 있는 시간부터 적어요.",
                       "관심이 가는 후보마다 체험 일정을 잡지 마세요.",
                       "여러 가능성이 한꺼번에 보이면 하나씩 살피는 데 드는 시간을 작게 잡기 쉬워요."),
        "정재": Guidance("두 선택을 놓고 고민할 때는 실제로 쓸 시간과 수고를 적어요.",
                       "표에 숫자로 옮기기 쉬운 조건만 남기지 마세요.",
                       "같은 단위로 견주는 데 집중하면 계속 할 수 있을지처럼 숫자로 담기 어려운 조건이 빠져요."),
        "편관": Guidance("결정을 재촉받을 때는 오늘 답할 부분과 더 살필 부분을 구분해요.",
                       "재촉을 끝내려고 되돌리기 어려운 선택부터 하지 마세요.",
                       "압박이 클수록 시간을 벌 수 있는 임시 답보다 모든 걸 끝낼 답을 찾기 쉬워요."),
        "정관": Guidance("신청 조건이 있는 후보라면 내가 충족하는 요건부터 표시해요.",
                       "자격 요건을 맞췄다는 이유만으로 그 길을 고르지 마세요.",
                       "기준을 충족하는 데 힘을 쓰다 보면 왜 그 선택을 살피기 시작했는지 뒤로 밀려요."),
        "편인": Guidance("기존 계획이 막힐 때는 아직 시험하지 않은 전제 하나를 골라요.",
                       "떠오른 대안만 적어 두고 검토 날짜를 비워 두지 마세요.",
                       "다른 가능성을 보는 데 집중하다 보면 어느 생각을 실제로 시험할지가 정해지지 않아요."),
        "정인": Guidance("조언을 구할 때는 조언한 사람이 선택할 당시의 조건도 물어요.",
                       "나를 챙겨 준 사람에게 최종 결정까지 맡기지 마세요.",
                       "신뢰하는 사람의 경험을 받아들이다 보면 그 선택에 필요한 여건도 내게 같다고 느끼기 쉬워요."),
    },
}

BRANCH_RELATION_GLOSS = {
    "same": "같은 오행", "output": "일간이 지지의 오행을 키우는 관계",
    "input": "지지의 오행이 일간을 돕는 관계", "pressure": "지지의 오행이 일간을 누르는 관계",
    "wealth": "일간이 지지의 오행을 다루는 관계",
}
BRANCH_REASON = {
    "삼합": "여러 조건을 한꺼번에 맞추려 할 때는 아직 확인하지 않은 조건도 살펴요.",
    "육합": "두 조건이 맞아 보일 때는 맞아떨어진 한 가지가 나머지 판단까지 대신하기 쉬워요.",
    "육충": "조건이 부딪힐 때는 불편함을 빨리 없애려다 확인할 일을 빼먹기 쉬워요.",
    "same": "익숙한 방식이 먼저 떠오를 때는 오늘 조건도 같은지 확인해요.",
    "output": "바로 손을 대고 싶을 때는 처리 범위를 넓히기 쉬워요.",
    "input": "도움이 들어올 때는 내 상황에 바로 쓸 수 있는지도 살펴요.",
    "pressure": "서둘러 끝내고 싶을 때는 다시 확인할 여유가 줄기 쉬워요.",
    "wealth": "챙길 항목이 많을 때는 눈앞의 조건에 매달리기 쉬워요.",
}


def _particle(word, consonant, vowel):
    has_final_consonant = (ord(word[-1]) - 0xAC00) % 28 != 0
    return word + (consonant if has_final_consonant else vowel)


def validate_concern(payload):
    if isinstance(payload, dict) and payload.keys() == {"concern"}:
        concern = payload["concern"]
        if isinstance(concern, str) and concern in CONCERNS:
            return concern
    raise ValueError("고민 항목을 다시 선택해 주세요.")


LOGGER = logging.getLogger("harujido_web.concern_preview")


def _calculate(profile, now):
    with reuse_runtime():
        today = local_today(profile, now=now)
        chart = calculate_bazi_from_profile(profile, reference_date=today.isoformat())
        if chart.ok and chart.eight_char:
            daily = _daily_from_chart(profile, chart, today, "종합")
            if daily and daily.get("ok"):
                return chart.eight_char, daily


def build_concern_preview(profile, payload, now=None):
    concern_id = validate_concern(payload)
    concern = {"id": concern_id, **CONCERNS[concern_id]}
    try:
        calculation = _calculate(profile, now)
    except Exception as exc:
        LOGGER.warning("harujido-web: concern preview calculation failed (%s)", type(exc).__name__)
        calculation = None
    if calculation is None:
        return {"ok": False, "computed": False, "error": "calculation_unavailable",
                "text": "계산 결과가 아님\n오늘의 고민 풀이를 계산하지 못했어요. 출생정보를 확인해 주세요."}

    ec, daily = calculation
    master = _to_korean_stem(daily["day_master"])
    master_label = f"{master}({_STEM_HANZI[master]})"
    day_pillar = daily["day_pillar"]
    stem, branch = day_pillar
    day_label = f"{day_pillar}({_STEM_HANZI[stem]}{_BRANCH_HANZI[branch]})"
    ten_god = daily["ten_god"]
    relation = daily["relation"]
    natal_branch = _to_korean_branch(ec["day"][1:2])
    hour = ec.get("time") or ""
    hour_branch = _to_korean_branch(hour[1:2])
    natal_relation = natal_branch_relation(natal_branch, branch, hour_branch)
    guidance = GUIDANCE[concern_id][ten_god]
    gloss = f"{ten_god}({TEN_GOD_GLOSS[ten_god]})"
    first_line = (f"일간 {master_label} 기준으로 오늘 일진 {day_label}의 윗글자가 {ten_god}에 해당해요. "
                  f"{concern['label']} 고민에서는 {guidance.first_line_clause}")

    branch_pair = f"태어난 날의 지지 {natal_branch}·오늘 지지 {branch}"
    if natal_relation == "삼합":
        interaction = f"일지 {natal_branch}·시지 {hour_branch}·오늘 지지 {branch}의 삼합"
    elif natal_relation:
        interaction = f"{branch_pair}의 {natal_relation}"
    else:
        interaction = f"{branch_pair} 사이에 합충이 없어요."
    items = [
        {"label": "일간", "value": f"{master_label} · 태어난 날의 윗글자"},
        {"label": "오늘 일진", "value": f"{day_label} · 오늘 날짜의 두 글자"},
        {"label": "십신", "value": gloss},
        {"label": "오늘 지지", "value": f"{branch}({daily['day_element']}) · {BRANCH_RELATION_GLOSS[relation]}"},
        {"label": "출생 지지와 오늘 지지", "value": interaction},
    ]
    if not hour:
        items.append({"label": "출생시각 기준",
                      "value": "출생시각을 몰라 시주와 대운은 빼고 년·월·일주와 오늘 일진으로만 계산했어요."})
    elif daily["birth_time_basis"].get("day_hour") == "true_solar_time":
        items.append({"label": "출생시각 기준", "value": "출생 일주와 시주는 진태양시 기준이에요."})

    if natal_relation:
        branch_reason = f"{interaction}도 함께 봤어요. {BRANCH_REASON[natal_relation]}"
    else:
        branch_reason = f"{interaction} 오늘 지지의 오행 관계도 살폈어요. {BRANCH_REASON[relation]}"
    notices = []
    if concern_id == "money" or ten_god in {"편재", "정재"} or relation == "wealth":
        notices.append("이 풀이는 수익이나 손실을 예측·보장하지 않아요. 실제 금액·계약 조건을 보고 직접 결정하세요.")
    if relation == "pressure":
        notices.append("이 풀이로 건강 상태를 판단하지 마세요. 쉬어야 할 때는 무리하지 마세요.")

    return {
        "ok": True, "computed": True, "kind": "concern_preview", "date": daily["date"], "concern": concern,
        "first_line": first_line,
        "avoid": {"action": guidance.avoid_action, "reason": f"{guidance.avoid_reason_core} {branch_reason}"},
        "basis": {
            "summary": f"내 일간 {master_label}, 오늘 일진의 윗글자 {stem}({_STEM_HANZI[stem]}). "
                       f"두 글자를 비교하면 {_particle(ten_god, '이', '가')} 나와요. "
                       f"{_particle(ten_god, '은', '는')} {TEN_GOD_GLOSS[ten_god]}을 뜻해요.",
            "items": items,
            "boundary_note": "일간·일진·십신·합충은 출생정보와 오늘 날짜로 계산한 값입니다. "
                             "첫 줄과 피할 행동은 이를 바탕으로 한 경험적 해석이며 미래를 예측하지 않아요.",
        },
        "calculated": {
            "day_master": daily["day_master"], "day_master_element": _stem_element(daily["day_master"]),
            "day_pillar": day_pillar, "ten_god": ten_god, "branch_relation": relation,
            "natal_relation": natal_relation, "favorable_elements": daily["favorable_elements"],
            "unknown_time": not hour,
        },
        "safety_notice": " ".join(notices),
        "disclaimer": "이 풀이는 오락과 자기성찰용이며 의학·투자·법률 결정을 지시하지 않습니다.",
    }
