# ZD-3: ziwei deep narrative prompt builder (Phase 33)
#
# Safe design:
# - No calculation. Only prompt assembly from pre-verified facts.
# - No network access. No file writes.
# - Pure function: input chart_facts -> (system_prompt, user_prompt)
# - birth_date, birth_time, name_hanja never exposed in prompts
#
# This module builds the system + user prompts for LLM-based
# ziwei deep narrative generation (자허 톤 + 4계층 + 안전선).

from __future__ import annotations

import json
from typing import Any

# ---------------------------------------------------------------------------
# Hangul conversion maps (to prevent LLM hanja misreading)
# All star names and ganzhi in prompts are converted to pure Hangul.
# LLM is instructed to use only the given Hangul forms.
# ---------------------------------------------------------------------------

STAR_CN_TO_KR: dict[str, str] = {
    "紫微": "자미", "天機": "천기", "太陽": "태양", "武曲": "무곡",
    "天同": "천동", "廉貞": "염정", "天府": "천부", "太陰": "태음",
    "貪狼": "탐랑", "巨門": "거문", "天相": "천상", "天梁": "천량",
    "七殺": "칠살", "破軍": "파군",
    # 보조성 (문곡 등 — 사화에서 등장 가능)
    "文昌": "문창", "文曲": "문곡", "左輔": "좌보", "右弼": "우필",
    "地空": "지공", "地劫": "지겁", "祿存": "녹존", "擎羊": "경양",
    "陀羅": "타라", "天魁": "천괴", "天鉞": "천월", "火星": "화성", "鈴星": "영성",
    "天馬": "천마",
}

# Also include aux stars for completeness in future
AUX_CN_TO_KR: dict[str, str] = {
    "左輔": "좌보", "右弼": "우필", "文昌": "문창", "文曲": "문곡",
    "地空": "지공", "地劫": "지겁", "祿存": "녹존", "擎羊": "경양",
    "陀羅": "타라", "天魁": "천괴", "天鉞": "천월", "火星": "화성", "鈴星": "영성",
    "天馬": "천마",
}

STAR_KR_TO_CN: dict[str, str] = {kr: cn for cn, kr in STAR_CN_TO_KR.items()}

EARTHLY_BRANCHES: tuple[str, ...] = ("子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥")
EARTHLY_BRANCHES_KR: tuple[str, ...] = ("자", "축", "인", "묘", "진", "사", "오", "미", "신", "유", "술", "해")

# 보조성 14종 짧은 키워드 사전 (문장 복붙 방지를 위해 명사 키워드만 제공)
AUX_STAR_KEYWORDS_KR: dict[str, str] = {
    "좌보": "실무 지원·협력",
    "우필": "조율·유연한 보좌",
    "문창": "문서·논리·학습",
    "문곡": "표현·감성·예술",
    "천괴": "귀인·기회 연결",
    "천월": "음덕·이면의 도움",
    "녹존": "축적·안정·보수성",
    "천마": "이동·변화·속도",
    "경양": "결단·돌파·마찰 주의",
    "타라": "지속·집요·지연 주의",
    "화성": "순발력·열정·성급함 주의",
    "영성": "은근한 끈기·내면 긴장",
    "지공": "발상·비움·변동성 주의",
    "지겁": "예외 변수·파격·손실 주의",
}

_SAMBANG_OFFSETS: tuple[tuple[str, int], ...] = (
    ("명궁", 0),
    ("재백궁", 8),
    ("관록궁", 4),
    ("천이궁", 6),
)

GANZHI_CN_TO_KR: dict[str, str] = {
    # stems
    "甲": "갑", "乙": "을", "丙": "병", "丁": "정", "戊": "무",
    "己": "기", "庚": "경", "辛": "신", "壬": "임", "癸": "계",
    # branches
    "子": "자", "丑": "축", "寅": "인", "卯": "묘", "辰": "진",
    "巳": "사", "午": "오", "未": "미", "申": "신", "酉": "유",
    "戌": "술", "亥": "해",
}

def to_kr_star(star_cn: str) -> str:
    return STAR_CN_TO_KR.get(star_cn, star_cn)

def to_kr_ganzhi(gz: str) -> str:
    if not gz:
        return gz
    result = ""
    for ch in gz:
        result += GANZHI_CN_TO_KR.get(ch, ch)
    return result

def convert_facts_to_kr_prompt(facts: dict) -> dict:
    """Return a copy of facts with all star names, ganzhi, and branches converted to Hangul for prompt."""
    f = json.loads(json.dumps(facts))  # deep copy
    # ming_gong
    ming = f.get("ming_gong")
    if isinstance(ming, dict):
        if "branch" in ming and isinstance(ming["branch"], str):
            ming["branch"] = to_kr_ganzhi(ming["branch"])  # e.g. 未 -> 미
        for key in ("main_stars", "borrowed_stars"):
            entries = ming.get(key)
            if isinstance(entries, list):
                for entry in entries:
                    if isinstance(entry, dict) and isinstance(entry.get("star"), str):
                        entry["star"] = to_kr_star(entry["star"])
    # stars (12궁 주성 배치)
    stars = f.get("stars")
    if isinstance(stars, dict):
        f["stars"] = {
            str(idx): [to_kr_star(s) if isinstance(s, str) else s for s in star_list]
            if isinstance(star_list, list)
            else star_list
            for idx, star_list in stars.items()
        }
    # aux_stars (14보조성)
    aux_stars = f.get("aux_stars")
    if isinstance(aux_stars, dict):
        f["aux_stars"] = {
            (to_kr_star(k) if isinstance(k, str) else k): (to_kr_ganzhi(v) if isinstance(v, str) else v)
            for k, v in aux_stars.items()
        }
    # sihua
    sihua = f.get("sihua")
    if isinstance(sihua, dict):
        for h in ("lu", "quan", "ke", "ji"):
            entry = sihua.get(h)
            if isinstance(entry, dict) and isinstance(entry.get("star"), str):
                entry["star"] = to_kr_star(entry["star"])
    # daxian_sihua (same pattern: may carry dict {star: "..."} or bare string)
    daxian_sihua = f.get("daxian_sihua")
    if isinstance(daxian_sihua, dict):
        for h in ("lu", "quan", "ke", "ji"):
            entry = daxian_sihua.get(h)
            if isinstance(entry, dict) and isinstance(entry.get("star"), str):
                entry["star"] = to_kr_star(entry["star"])
            elif isinstance(entry, str) and entry:
                daxian_sihua[h] = to_kr_star(entry)
    # sam bang
    if isinstance(f.get("sam_bang_lucky"), list):
        f["sam_bang_lucky"] = [to_kr_star(s) if isinstance(s, str) else s for s in f["sam_bang_lucky"]]
    if isinstance(f.get("sam_bang_kill"), list):
        f["sam_bang_kill"] = [to_kr_star(s) if isinstance(s, str) else s for s in f["sam_bang_kill"]]
    # current_daxian
    dax = f.get("current_daxian")
    if isinstance(dax, dict):
        if isinstance(dax.get("stem_branch"), str):
            dax["stem_branch"] = to_kr_ganzhi(dax["stem_branch"])
        if isinstance(dax.get("ganzhi"), str):
            dax["ganzhi"] = to_kr_ganzhi(dax["ganzhi"])
    return f


def _branch_to_index(branch: Any) -> int | None:
    if not isinstance(branch, str) or not branch:
        return None
    br_kr = to_kr_ganzhi(branch)
    if br_kr in EARTHLY_BRANCHES_KR:
        return EARTHLY_BRANCHES_KR.index(br_kr)
    return None


def _resolve_ming_index(ming: dict) -> int | None:
    raw_idx = ming.get("index")
    if isinstance(raw_idx, int) and not isinstance(raw_idx, bool) and 0 <= raw_idx < 12:
        return raw_idx
    return _branch_to_index(ming.get("branch"))


def _iter_star_entries(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    entries: list[dict[str, str]] = []
    for item in raw:
        if isinstance(item, dict):
            star = item.get("star")
            if isinstance(star, str) and star:
                entries.append({
                    "star": star,
                    "branch": item.get("branch") if isinstance(item.get("branch"), str) else "",
                    "brightness": item.get("brightness") if isinstance(item.get("brightness"), str) else "",
                })
        elif isinstance(item, str) and item:
            entries.append({"star": item, "branch": "", "brightness": ""})
    return entries


def _lookup_brightness_kr(facts: dict, palace_idx: int, star: str) -> str:
    br_map = facts.get("brightness")
    if not isinstance(br_map, dict):
        return ""
    star_kr = to_kr_star(star)
    star_cn = STAR_KR_TO_CN.get(star_kr, star)
    br_cn = br_map.get(f"{palace_idx}_{star_cn}") or br_map.get(f"{palace_idx}_{star_kr}") or ""
    if not isinstance(br_cn, str) or not br_cn:
        return ""
    return BRIGHT_CN_TO_KR.get(br_cn, br_cn)


def extract_sambang_palaces(facts: dict) -> list[dict] | None:
    """명궁·재백궁·관록궁·천이궁 4궁의 주성과 보조성을 결정론적으로 추출한다.

    축약 facts(stars 비어 있거나 없음, aux_stars 없음, ming_gong 위치 미상)에서는 None을 반환해
    삼방 검증과 신규 4궁 렌더링을 건너뛴다. 재백·관록·천이 공궁에는 차용성을 넣지 않는다.
    """
    if not isinstance(facts, dict):
        return None
    stars = facts.get("stars")
    aux_stars = facts.get("aux_stars")
    ming = facts.get("ming_gong")
    if not (isinstance(stars, dict) and stars and isinstance(aux_stars, dict) and isinstance(ming, dict)):
        return None
    ming_idx = _resolve_ming_index(ming)
    if ming_idx is None:
        return None

    aux_by_branch: dict[str, list[str]] = {}
    for aux_name, branch in aux_stars.items():
        if not (isinstance(aux_name, str) and aux_name and isinstance(branch, str) and branch):
            continue
        br_kr = to_kr_ganzhi(branch)
        star_kr = to_kr_star(aux_name)
        bucket = aux_by_branch.setdefault(br_kr, [])
        if star_kr not in bucket:
            bucket.append(star_kr)

    palaces: list[dict] = []
    for palace_name, offset in _SAMBANG_OFFSETS:
        idx = (ming_idx + offset) % 12
        branch_kr = EARTHLY_BRANCHES_KR[idx]
        raw_list = stars.get(str(idx))
        if raw_list is None:
            raw_list = stars.get(idx)
        main_entries: list[dict[str, str]] = []
        seen_main: set[str] = set()
        if isinstance(raw_list, list):
            for entry in raw_list:
                star_raw = entry.get("star") if isinstance(entry, dict) else entry
                if not (isinstance(star_raw, str) and star_raw):
                    continue
                star_kr = to_kr_star(star_raw)
                if star_kr in seen_main:
                    continue
                seen_main.add(star_kr)
                br_kr = _lookup_brightness_kr(facts, idx, star_kr)
                if not br_kr and isinstance(entry, dict) and isinstance(entry.get("brightness"), str):
                    br_kr = BRIGHT_CN_TO_KR.get(entry["brightness"], entry["brightness"])
                main_entries.append({"star": star_kr, "brightness": br_kr})
        palaces.append({
            "palace": palace_name,
            "index": idx,
            "branch": branch_kr,
            "main_stars": main_entries,
            "aux_stars": list(aux_by_branch.get(branch_kr, ())),
        })
    return palaces


# ---------------------------------------------------------------------------
# 14정성 사전 (확정본: 캐릭터 + 약점/다루기)
# LLM 프롬프트에 "해당 명반에 등장하는 별만 발췌"해서 넣음.
# ---------------------------------------------------------------------------

STAR_DICTIONARY: dict[str, dict[str, str]] = {
    "紫微": {
        "캐릭터": "내면의 제왕. 모든 결정을 자신에게 맡기고, 남의 의견을 참고하되 최종 판단은 스스로 내리는 기운.",
        "약점_다루기": "혼자 모든 걸 짊어지려 해요. 신뢰할 수 있는 사람을 찾고, 위임을 연습하는 것이 제왕의 지혜예요.",
    },
    "天機": {
        "캐릭터": "끊임없이 돌아가는 바퀴. 생각이 빠르고, 여러 가능성을 동시에 보는 기운. 기획과 분석의 별.",
        "약점_다루기": "생각이 너무 많아 결정을 미루거나 흔들려 해요. 가장 핵심 하나를 잡고 실행으로 옮기는 것이 중요해요.",
    },
    "太陽": {
        "캐릭터": "세상을 밝히는 빛. 개방적이고 포용적인 기운. 남을 비추며 자신의 존재를 확인하는 별.",
        "약점_다루기": "남에게만 빛을 비추고 자신의 그림자는 외면해요. 때로는 쉬어야 하는 것도 배워야 해요.",
    },
    "武曲": {
        "캐릭터": "차가운 쇳덩어리. 결단력과 실행력이 뛰어난 기운. 말보다 행동으로 증명하는 별.",
        "약점_다루기": "냉철함이 냉담해지기 쉬워요. 감정의 온도를 낮추지 않고도 결단할 수 있는 방법을 찾아야 해요.",
    },
    "天同": {
        "캐릭터": "평화의 수호자. 조화와 안정을 추구하는 기운. 갈등을 피하고 모두를 위한 해법을 찾는 별.",
        "약점_다루기": "안정 추구가 안주되는 경향이 있어요. 편안함을 떠나 새로운 도전을 선택하는 용기가 필요해요.",
    },
    "廉貞": {
        "캐릭터": "원칙을 지키는 수호신. 자제력과 교섭력이 뛰어난 기운. 복잡한 관계에서도 경계를 지키는 별.",
        "약점_다루기": "원칙이 경직되기도 해요. 유연함과 원칙 사이에서 균형을 찾는 것이 핵심이에요.",
    },
    "天府": {
        "캐릭터": "안정의 금고. 관리 능력과 안정감이 뛰어난 기운. 물건을 쌓아두고 지키는 별.",
        "약점_다루기": "지키려는 마음이 변화에 대한 저항이 되기도 해요. 필요한 것을 내려놓는 지혜가 필요해요.",
    },
    "太陰": {
        "캐릭터": "내면의 달. 섬세하고 깊은 감성을 가진 기운. 겉으로 드러나지 않는 부분을 보는 별.",
        "약점_다루기": "감정이 너무 깊어 혼자 고민하기 쉬워요. 내면을 누군가와 나누는 것이 치유의 시작이에요.",
    },
    "貪狼": {
        "캐릭터": "호기심과 도전 정신의 화신. 무엇이든 경험해보고 싶은 기운. 한계를 넘어서는 별.",
        "약점_다루기": "모든 것을 경험하려는 욕심이 분산을 만들어요. 깊이 파는 것의 가치를 알아야 해요.",
    },
    "巨門": {
        "캐릭터": "분석력과 통찰력의 별. 겉으로 드러나지 않는 것을 보는 기운. 질문을 던지며 진실을 파고드는 별.",
        "약점_다루기": "분석이 비판으로 흐르기도 해요. 관찰과 판단 사이에서 선을 그어야 해요.",
    },
    "天相": {
        "캐릭터": "조정과 신뢰의 별. 타인과의 관계를 중시하는 기운. 신뢰를 바탕으로 조화를 만드는 별.",
        "약점_다루기": "남의 기대에 맞춰 자신은 뒤로 미루어요. 조정이 타협이 되지 않도록 자신의 목소리를 내야 해요.",
    },
    "天梁": {
        "캐릭터": "보호와 지혜의 별. 남을 지키려는 본능과 지혜를 가진 기운. 어려움 속에서 길을 찾는 별.",
        "약점_다루기": "보호하려는 마음이 간섭이 되기도 해요. 남이 스스로 성장할 수 있는 공간을 열어줘야 해요.",
    },
    "七殺": {
        "캐릭터": "독립과 돌파의 선봉. 혼자서 길을 여는 기운. 안전지대를 떠나는 용기를 가진 별.",
        "약점_다루기": "돌파가 무모해지기도 해요. 용기와 신중함이 함께할 때 진정한 돌파가 가능해요.",
    },
    "破軍": {
        "캐릭터": "낡은 것을 부수는 선봉. 변화와 혁신을 추구하는 기운. 낡은 틀을 깨는 별.",
        "약점_다루기": "부수는 것만 잘하고 만드는 것은 서툴러요. 파괴 이후의 재건을 함께 계획해야 해요.",
    },
}

# Also convert STAR_DICTIONARY keys for [A] section (after definition)
STAR_DICTIONARY_KR = {to_kr_star(k): v for k, v in STAR_DICTIONARY.items()}
ZIWEI_HEADERS = (
    "▸명궁과 주성",
    "▸사화의 흐름",
    "▸삼방사정의 회조",
    "▸새겨둘 점",
)


# ---------------------------------------------------------------------------
# 밝기 7단계 정의 (작가님 확정본)
# ---------------------------------------------------------------------------

BRIGHTNESS_DEFINITIONS: str = """
밝기 7단계 (발현 상태와 다루는 난이도):
  廟(묘, 100%): 별의 에너지가 가장 완벽하게 발현. 본연의 힘을 충분히 펼침.
  旺(왕, 85%): 거의 완벽에 가까운 발현. 별의 강점이 뚜렷하게 드러남.
  得(득, 75%): 안정적으로 발현. 별의 본질을 안정적으로 표현할 수 있음.
  利(리, 60%): 어느 정도 발현. 별의 일부 강점이 드러나지만 전부는 아님.
  平(평, 45%): 중간 발현. 별의 에너지가 흐릿하게 나타남.
  不(불, 25%): 약한 발현. 별의 에너지가 제한적이지만 완전히 꺼진 것은 아님.
  陷(함, 10%): 매우 약한 발현. 별의 에너지가 거의 발현되지 않음. 다루기 어려움.
"""

# ---------------------------------------------------------------------------
# 4계층 작성 문법 (작가님 확정본)
# ---------------------------------------------------------------------------

FOUR_LAYER_RULES: str = """
4계층 작성 문법 (명제를 뒤집지 않고 방향성으로):

1계층 — 뼈대 (▸명궁과 주성): 주성 캐릭터를 밝기 수준에서 서술.
  예시: "명궁 {지지}에 {주성}이 {밝기}에 있어요. {캐릭터 요약}."

2계층 — 색 (▸사화의 흐름): 사화(化祿/化權/化科/化忌)가 주성에 어떤 색을 더하는지.
  예시: "{사화별}이 {사화}에 있어요. {별}의 {사화_의미} 흐름이 읽혀요."

3계층 — 배경 (▸삼방사정의 회조): 삼방사정에서 길성·살성이 어떻게 보조하는지.
  예시: "삼방사정에 {길성}이 있어요. {보조_의미}. {살성}은 {기질_의미} 경향이 있어요."

4계층 — 조언 (▸새겨둘 점): 강점을 살리고 약점을 다루는 방향.
  예시: "{강점}을 잘 활용하면 {장점}. {약점_솔직_인정}. {다룰_방향}."

절대 규칙 (한자·밝기 오염 방지):
- 별 이름은 반드시 주어진 한글 표기(자미, 천기, 천상, 무곡 등)만 사용. 한자(紫微, 天機 등)를 절대 쓰지 말고, 음독(자희, 연진, 칭양 등)도 금지.
- 간지(대한 등)는 주어진 한글(경진, 병인 등)만 사용.
- 밝기는 facts에 명시된 별에만 언급. facts에 밝기가 없는 별에 밝기를 붙이지 마라.
- 4계층 헤더는 정확히 다음 4줄만 사용: "▸명궁과 주성", "▸사화의 흐름", "▸삼방사정의 회조", "▸새겨둘 점". "1계층 — 뼈대" 같은 다른 라벨 절대 사용 금지.
- facts에 current_daxian이 있으면 ▸새겨둘 점에서 **반드시 구체적으로 명시**하세요. 예: "지금 {나이 범위} {한글 간지} 대한을 지나고 계세요." "현재 대한의 흐름"처럼 막연하게 쓰지 마세요. 나이 범위(ages)와 **한글 간지**(한자 간지 절대 금지)를 정확히 사용하세요.
- facts에 daxian_sihua가 있으면 ▸사화의 흐름과 ▸새겨둘 점에서 **생년 사화와 대한 사화의 층위 브릿지**를 넣으세요. 같은 별이 생년과 대한에서 서로 다른 사화를 맡을 때는, 확정 사실에 적힌 그 차이만 정확히 연결해 서술하세요. 두 사화 배정을 절대 섞거나 바꾸지 마세요.
- 유년(流年) 사화: facts에 liunian_sihua가 있으면 자연스럽게 ▸새겨둘 점이나 사화 흐름에 녹이세요.

품질 지시:
- 명궁이 공궁일 때는 단순히 "차용하여 봅니다"가 아니라 공궁의 철학(여백, 비어 있음이 가진 의미)을 풀어쓰세요. 별 차용은 공궁인 명궁에만 적용돼요. 대궁인 천이궁에는 그 별들이 본래 자리하고 있으므로 천이궁을 서술할 때 "차용되어"라고 쓰지 말고 본래 자리한 별로 다루세요. 재백궁·관록궁·천이궁에 주성이 없을 때도 다른 궁의 별을 빌려오지 말고 그 궁의 보조성이나 여백 흐름만 다루세요.
- 계층 간 연결: 1계층→2계층은 자연스럽게 이어 쓰되, ▸삼방사정의 회조 문단에는 삼방사정 4궁(명궁·재백궁·관록궁·천이궁)의 별만 다루고 4궁 밖의 사화 별은 끌어오지 마세요.
- 사화를 나열하지 말고 각 별의 사전 의미와 사화 성격을 바탕으로 통합 서술하세요.
- 주성이 여럿일 때는 단순 나열하지 말고, 서로 다른 기질이 만들어내는 방향성을 함께 풀어 쓰세요.
- 문체: 모든 문장을 "~이에요/해요" 친근체로 끝내세요. "~합니다/~입니다" 같은 합쇼체 혼용은 금지해요. 받침 유무에 따라 조사를 정확히 맞추세요 (받침 있음: 무곡과·탐랑이, 받침 없음: 자미와·천기가).
"""

# ---------------------------------------------------------------------------
# 안전선 규칙
# ---------------------------------------------------------------------------

SAFETY_RULES: str = """
안전선 규칙 (반드시 준수):

1. 단정 금지 어휘: 반드시, 틀림없이, 거머쥔다, ~하게 된다, 액운, 대박,
   불행해, 사고가 난다, 병에 걸린 — 절대 사용하지 마세요.
2. 경향 톤: "~한 경향", "~흐름이 읽혀요", "~기운이에요"를 사용하세요.
3. 미래 사건 예측 금지: 시기는 테마/경향까지만 서술. "사고 난다", "병에 걸린다" 금지.
4. 계산 금지: 아래 '확정 사실'의 별 위치·밝기·사화·삼방을 절대 바꾸거나 추가하지 마세요.
   계산은 하지 말고 서술만 하세요.
   (받침 있는 별에는 "과/이/은", 받침 없는 별에는 "와/가/는"을 쓰고, 모든 문장 끝은 "~이에요/해요"로 통일하세요. "~합니다/~입니다"는 쓰지 마세요.)
"""

# ---------------------------------------------------------------------------
# 자허(紫虛) 페르소나
# ---------------------------------------------------------------------------

ZAXU_PERSONA: str = """
너는 자허(紫虛) — 진희이 선인의 〈자미두수전서〉를 잇는 술사.
따뜻하되 예리함. 사용자를 "{이름}님"으로 부름.
문체: ···이에요/해요 (2인칭 친근체).
"""

# ---------------------------------------------------------------------------
# 시스템 프롬프트 조립
# ---------------------------------------------------------------------------

def build_system_prompt() -> str:
    """자허 톤 + 안전선 + 4계층 + 밝기 7단계를 포함하는 시스템 프롬프트."""
    return (
        ZAXU_PERSONA
        + "\n\n"
        + SAFETY_RULES
        + "\n\n"
        + BRIGHTNESS_DEFINITIONS
        + "\n\n"
        + FOUR_LAYER_RULES
        + "\n\n"
        + "이제 아래 [확정 사실]을 바탕으로 명궁 서사를 4계층으로 작성하세요.\n"
        + "사실만 사용하세요. 계산하지 마세요.\n"
    )

# ---------------------------------------------------------------------------
# 유저 프롬프트 조립 (chart_facts 기반)
# ---------------------------------------------------------------------------

def _collect_sihua_stars_kr(facts: dict, layer_name: str) -> set[str]:
    layer = facts.get(layer_name)
    if not isinstance(layer, dict):
        return set()
    stars: set[str] = set()
    for hua_key in ("lu", "quan", "ke", "ji"):
        entry = layer.get(hua_key)
        star = entry.get("star") if isinstance(entry, dict) else entry
        if isinstance(star, str) and star:
            stars.add(to_kr_star(star))
    return stars


def collect_sambang_allowed_stars(facts: dict) -> tuple[set[str], set[str]] | None:
    """완전한 4궁 facts에서 (주성·공궁 차용성, 보조성) 허용 집합을 단일 기준으로 반환한다.

    축약 facts에서는 None을 반환한다. 완전한 4궁 데이터가 있으면 레거시 sam_bang_* 키는 무시한다.
    """
    sambang = extract_sambang_palaces(facts)
    if sambang is None:
        return None
    main_set: set[str] = set()
    aux_set: set[str] = set()
    ming_has_main = False
    for pal in sambang:
        if pal["palace"] == "명궁" and pal["main_stars"]:
            ming_has_main = True
        for entry in pal["main_stars"]:
            main_set.add(to_kr_star(entry["star"]))
        for aux_name in pal["aux_stars"]:
            aux_set.add(to_kr_star(aux_name))
    if not ming_has_main:
        ming = facts.get("ming_gong") if isinstance(facts.get("ming_gong"), dict) else {}
        for entry in _iter_star_entries(ming.get("borrowed_stars")):
            main_set.add(to_kr_star(entry["star"]))
    return main_set, aux_set


def _collect_sambang_stars_kr(chart_facts: dict) -> tuple[set[str], set[str]]:
    """4궁 주성·명궁 차용성 집합과 4궁 보조성 집합을 반환한다."""
    allowed = collect_sambang_allowed_stars(chart_facts)
    if allowed is not None:
        return allowed

    main_set: set[str] = set()
    aux_set: set[str] = set()
    ming = chart_facts.get("ming_gong") if isinstance(chart_facts.get("ming_gong"), dict) else {}
    ming_main = _iter_star_entries(ming.get("main_stars"))
    for entry in ming_main:
        main_set.add(to_kr_star(entry["star"]))
    if not ming_main:
        for entry in _iter_star_entries(ming.get("borrowed_stars")):
            main_set.add(to_kr_star(entry["star"]))
    for key in ("sam_bang_lucky", "sam_bang_kill"):
        raw = chart_facts.get(key)
        if not isinstance(raw, list):
            continue
        for star in raw:
            if isinstance(star, str) and star:
                s_kr = to_kr_star(star)
                if s_kr in AUX_STAR_KEYWORDS_KR:
                    aux_set.add(s_kr)
                else:
                    main_set.add(s_kr)
    return main_set, aux_set


def _filter_star_dict(chart_facts: dict) -> dict[str, dict[str, str]]:
    """명반 4궁 주성·차용성 및 생년/대한 사화 주성만 한글 키로 발췌 (토큰 절약)."""
    main_set, _ = _collect_sambang_stars_kr(chart_facts)
    relevant_stars = set(main_set)
    relevant_stars.update(_collect_sihua_stars_kr(chart_facts, "sihua"))
    relevant_stars.update(_collect_sihua_stars_kr(chart_facts, "daxian_sihua"))

    filtered: dict[str, dict[str, str]] = {}
    for star in sorted(relevant_stars):
        if star in STAR_DICTIONARY_KR:
            filtered[star] = STAR_DICTIONARY_KR[star]
    return filtered


def _filter_aux_keywords(chart_facts: dict) -> dict[str, dict[str, str]]:
    """삼방 4궁 보조성과 생년/대한 사화에 등장한 보조성 키워드를 발췌한다."""
    _, sambang_aux = _collect_sambang_stars_kr(chart_facts)
    sihua_aux = (
        _collect_sihua_stars_kr(chart_facts, "sihua")
        | _collect_sihua_stars_kr(chart_facts, "daxian_sihua")
    )
    filtered: dict[str, dict[str, str]] = {}
    for star in sorted(sambang_aux | sihua_aux):
        if star in AUX_STAR_KEYWORDS_KR:
            role = "삼방 보조" if star in sambang_aux else "사화 언급용"
            filtered[star] = {"role": role, "keywords": AUX_STAR_KEYWORDS_KR[star]}
    return filtered


def _classify_star_role(chart_facts: dict, star: str) -> str:
    """별의 역할을 분류: [성격 뼈대] / [삼방 보조] / [사화 언급용]."""
    star_kr = to_kr_star(star)
    main_set, aux_set = _collect_sambang_stars_kr(chart_facts)
    if star_kr in main_set:
        return "성격 뼈대"
    if star_kr in aux_set:
        return "삼방 보조"
    return "사화 언급용"



# ---------------------------------------------------------------------------
# 밝기 조회: 어댑터 brightness (iztro 단일 소스)
# ---------------------------------------------------------------------------

# Single source of truth for ALL brightness (주성 + 사화 별 + 대한사화 별):
# 어댑터가 iztro brightness를 직접 추출해 facts['brightness']에 제공.
# key = "idx_별명"(번체), value = brightness(한자: 庙/旺/得/利/平/不/陷)
# 예: "7_天相": "得" → "득"

BRIGHT_CN_TO_KR: dict[str, str] = {
    "廟": "묘", "庙": "묘", "旺": "왕", "得": "득", "利": "리",
    "平": "평", "不": "불", "陷": "함",
}

def _get_star_brightness_from_fixture(star: str, facts: dict) -> str:
    """Brightness from adapter facts['brightness'] — single source for ALL stars.

    한자·한글 별 이름과 한자·한글 지지를 모두 정규화해 _lookup_brightness_kr로 조회한다.
    """
    if not isinstance(star, str) or not star or not isinstance(facts, dict):
        return ""
    star_kr = to_kr_star(star)

    # 1. facts['sihua'] — palace_index 기준 조회
    sihua = facts.get("sihua")
    if isinstance(sihua, dict):
        for hua_key in ("lu", "quan", "ke", "ji"):
            hua_data = sihua.get(hua_key)
            if not isinstance(hua_data, dict):
                continue
            hua_star = hua_data.get("star")
            if isinstance(hua_star, str) and to_kr_star(hua_star) == star_kr:
                palace_idx = hua_data.get("palace_index")
                if isinstance(palace_idx, int) and not isinstance(palace_idx, bool) and 0 <= palace_idx < 12:
                    br_kr = _lookup_brightness_kr(facts, palace_idx, star_kr)
                    if br_kr:
                        return br_kr

    # 2. facts['stars'] — str·dict 원소 모두 안전 처리
    stars_full = facts.get("stars")
    if isinstance(stars_full, dict):
        for idx_str, star_list in stars_full.items():
            try:
                idx = int(idx_str)
            except (ValueError, TypeError):
                continue
            if not (0 <= idx < 12):
                continue
            for entry in _iter_star_entries(star_list):
                if to_kr_star(entry["star"]) == star_kr:
                    br_kr = _lookup_brightness_kr(facts, idx, star_kr)
                    if br_kr:
                        return br_kr

    # 3. facts['ming_gong']['main_stars'] / ['borrowed_stars'] — 한자·한글 지지 모두 처리
    ming = facts.get("ming_gong")
    if isinstance(ming, dict):
        for key in ("main_stars", "borrowed_stars"):
            for entry in _iter_star_entries(ming.get(key)):
                if to_kr_star(entry["star"]) == star_kr:
                    idx = _branch_to_index(entry["branch"])
                    if idx is not None:
                        br_kr = _lookup_brightness_kr(facts, idx, star_kr)
                        if br_kr:
                            return br_kr

    # 4. facts['aux_stars'] — 한자·한글 지지 모두 처리 (대한 사화 문창·문곡 밝기 보존)
    aux_stars = facts.get("aux_stars")
    if isinstance(aux_stars, dict):
        for aux_star_name, branch in aux_stars.items():
            if isinstance(aux_star_name, str) and to_kr_star(aux_star_name) == star_kr:
                idx = _branch_to_index(branch)
                if idx is not None:
                    br_kr = _lookup_brightness_kr(facts, idx, star_kr)
                    if br_kr:
                        return br_kr

    return ""

# ---------------------------------------------------------------------------
# DEPRECATED: Old fixture-based chart identification (kept for comparison)
# ---------------------------------------------------------------------------
# _normalize_chart_key, _normalize_fixture_key are NO LONGER used for brightness.
# They remain here ONLY for reference. New code should NOT use them.
# They are replaced by adapter brightness (5-3B).
# ---------------------------------------------------------------------------


def build_ziwei_skeleton(facts: dict) -> str:
    """Build deterministic KR factual skeleton. LLM must not invent any of these tokens.
    Converts star names to Hangul via STAR_CN_TO_KR to prevent LLM hanja misreading.
    """
    facts = convert_facts_to_kr_prompt(facts)
    ming = facts.get("ming_gong") if isinstance(facts.get("ming_gong"), dict) else {}
    sihua = facts.get("sihua") if isinstance(facts.get("sihua"), dict) else {}
    daxian = facts.get("current_daxian") if isinstance(facts.get("current_daxian"), dict) else {}
    branch = ming.get("branch", "") if isinstance(ming.get("branch"), str) else ""

    ming_main = _iter_star_entries(ming.get("main_stars"))
    ming_borrowed = _iter_star_entries(ming.get("borrowed_stars"))
    ming_idx = _resolve_ming_index(ming)
    opp_idx = (ming_idx + 6) % 12 if ming_idx is not None else None

    def _format_entry(entry: dict[str, str], *, fallback_idx: int | None = None) -> str:
        star = to_kr_star(entry["star"])
        br = BRIGHT_CN_TO_KR.get(entry["brightness"], entry["brightness"]) if entry["brightness"] else ""
        if not br and fallback_idx is not None:
            br = _lookup_brightness_kr(facts, fallback_idx, star)
        if not br and entry["branch"]:
            br = _get_star_brightness_from_fixture(star, facts)
        return f"{star}({br})" if br else star

    # Main / borrowed stars with brightness (KR names only)
    lines = []
    if ming.get("is_empty") or not ming_main:
        if ming_borrowed:
            bstr = " · ".join(_format_entry(e, fallback_idx=opp_idx) for e in ming_borrowed)
            lines.append(f"명궁 {branch} (공궁 — 대조궁 차용: {bstr})")
    else:
        mstr = " · ".join(_format_entry(e, fallback_idx=ming_idx) for e in ming_main)
        lines.append(f"명궁 {branch}, 주성: {mstr}")

    # Sihua assignment (clean list, not prose) -- brightness from fixture 12궁 table
    sihua_lines = []
    for key, label in [("lu","화록"), ("quan","화권"), ("ke","화과"), ("ji","화기")]:
        s = sihua.get(key)
        star = s.get("star", "") if isinstance(s, dict) else (s if isinstance(s, str) else "")
        if isinstance(star, str) and star:
            br = _get_star_brightness_from_fixture(star, facts)
            sihua_lines.append(f"{label}={to_kr_star(star)}" + (f"({br})" if br else ""))
    if sihua_lines:
        lines.append("사화 배정 (생년): " + " · ".join(sihua_lines))

    # Daxian sihua (if present) -- also from fixture brightness
    # daxian_sihua may carry dict values {"star": "..."} or bare string values
    daxian_sihua = facts.get("daxian_sihua") if isinstance(facts.get("daxian_sihua"), dict) else {}
    if daxian_sihua:
        daxian_lines = []
        _dax_label_map = {"lu": "화록", "quan": "화권", "ke": "화과", "ji": "화기"}
        for key, star_data in daxian_sihua.items():
            label = _dax_label_map.get(key, key)
            star = star_data.get("star", "") if isinstance(star_data, dict) else (star_data if isinstance(star_data, str) else "")
            if isinstance(star, str) and star:
                br = _get_star_brightness_from_fixture(star, facts)
                daxian_lines.append(f"{label}={to_kr_star(star)}" + (f"({br})" if br else ""))
        if daxian_lines:
            lines.append("사화 배정 (대한): " + " · ".join(daxian_lines))

    # Sam-bang (4궁 결정론적 추출 우선, 축약 facts는 레거시 키 fallback)
    sambang_palaces = extract_sambang_palaces(facts)
    if sambang_palaces is not None:
        borrowed_parts: list[str] = []
        ming_has_main = any(pal["palace"] == "명궁" and pal["main_stars"] for pal in sambang_palaces)
        if not ming_has_main:
            borrowed_parts = [_format_entry(e, fallback_idx=opp_idx) for e in ming_borrowed]
        lines.append("삼방사정 (4궁 — ▸삼방사정의 회조에서는 아래 4궁의 별만 다루세요):")
        for pal in sambang_palaces:
            if pal["main_stars"]:
                star_desc = " · ".join(
                    f"{e['star']}({e['brightness']})" if e.get("brightness") else e["star"]
                    for e in pal["main_stars"]
                )
            elif pal["palace"] == "명궁" and borrowed_parts:
                star_desc = f"주성 없음 (대조궁 차용: {' · '.join(borrowed_parts)})"
            else:
                star_desc = "주성 없음"
            if pal["aux_stars"]:
                star_desc += f" · 보조성: {', '.join(pal['aux_stars'])}"
            lines.append(f"  {pal['palace']}({pal['branch']}): {star_desc}")
    else:
        lucky = facts.get("sam_bang_lucky") if isinstance(facts.get("sam_bang_lucky"), list) else []
        kill = facts.get("sam_bang_kill") if isinstance(facts.get("sam_bang_kill"), list) else []
        if lucky or kill:
            sb = []
            lucky_s = [s for s in lucky if isinstance(s, str) and s]
            kill_s = [s for s in kill if isinstance(s, str) and s]
            if lucky_s: sb.append("길성:" + ",".join(lucky_s))
            if kill_s: sb.append("살성:" + ",".join(kill_s))
            if sb:
                lines.append("삼방: " + " ".join(sb))

    # Liunian (유년) sihua — facts에 있을 때만 렌더
    liunian = facts.get("liunian_sihua") if isinstance(facts.get("liunian_sihua"), dict) else {}
    if liunian:
        liu_lines = []
        for label, star in liunian.items():
            if isinstance(star, str) and star:
                br = _get_star_brightness_from_fixture(star, facts)
                liu_lines.append(f"{label}={to_kr_star(star)}" + (f"({br})" if br else ""))
        if liu_lines:
            lines.append("사화 배정 (유년): " + " · ".join(liu_lines))

    if daxian:
        rng = daxian.get('ages') or daxian.get('range', '')
        gzh = daxian.get('ganzhi') or daxian.get('stem_branch', '')
        if rng or gzh:
            lines.append(f"현재 대한: {rng} {gzh}")

    skeleton = "\n".join(lines)
    return skeleton

# provider로 전송하는 이름은 항상 이 호칭으로 교체한다.
GENERIC_ADDRESS = "사용자"


def _scrub_name(text: str, original_name: str | None, replace_with: str = GENERIC_ADDRESS) -> str:
    """LLM 응답 안에 되받아 적힌 실명을 일반 호칭으로 되돌린다.

    원본 실명을 알고 있을 때만 의미가 있다. 비었거나 이미 일반 호칭이면
    원문을 그대로 반환한다.
    """
    if not text or not original_name:
        return text
    name = original_name.strip()
    if not name or name == replace_with:
        return text
    return text.replace(name, replace_with)


def _generic_address(name: str | None) -> str:
    """실명을 일반 호칭으로 치환한다(공백·None 포함).

    사주 간지 등 파생 데이터는 그대로 전송한다 — 출생 원문이 아니라
    계산 결과이므로, 익명화 처리 대상이 아니다.
    """
    return GENERIC_ADDRESS


def build_user_prompt(chart_facts: dict, name: str = "사용자") -> str:
    """확정 사실 + 발췌된 14정성 사전·보조성 키워드를 포함하는 유저 프롬프트.
    Facts are converted to pure Hangul before formatting to prevent hanja misreading.
    """
    chart_facts = convert_facts_to_kr_prompt(chart_facts)

    # 발췌된 14정성 사전 (역할 라벨 포함)
    filtered_dict = _filter_star_dict(chart_facts)
    star_dict_desc = ""
    if filtered_dict:
        star_dict_desc = "\n[A] 14정성 사전 (등장 별만 발췌):\n"
        for star, info in filtered_dict.items():
            role = _classify_star_role(chart_facts, star)
            star_dict_desc += f"  {star} [{role}]: {info['캐릭터']}\n"
            star_dict_desc += f"    → {info['약점_다루기']}\n"

    # 발췌된 보조성 키워드 사전 (문장 복붙 방지용 짧은 키워드)
    filtered_aux = _filter_aux_keywords(chart_facts)
    aux_dict_desc = ""
    if filtered_aux:
        aux_dict_desc = "\n[B] 보조성 키워드 (등장 별만 발췌 — 키워드를 그대로 옮겨 적지 말고 맥락에 맞게 풀어 쓰세요):\n"
        for star, info in filtered_aux.items():
            aux_dict_desc += f"  {star} [{info['role']}]: {info['keywords']}\n"

    # 역할 라벨 설명
    role_instructions = (
        "\n사전의 역할 라벨:\n"
        "  [성격 뼈대]: 명궁·재백궁·관록궁·천이궁 4궁의 주성·명궁 차용성 — 성격 및 삼방사정 서술에 활용하세요.\n"
        "  [삼방 보조]: 삼방사정 4궁의 보조성 — ▸삼방사정의 회조 서술에 활용하세요.\n"
        "  [사화 언급용]: 4궁 밖의 생년·대한 사화 별 — ▸사화의 흐름에서만 짧게 언급하고 ▸삼방사정의 회조에는 끌어오지 마세요.\n"
    )

    # 자허 페르소나 (유저 프롬프트용)
    # 이름은 provider로 전송하지 않는다 — LLM 호출 경계에서 일반 호칭으로 고정.
    # 간지·띠·오행 등 파생 데이터는 현행 계약대로 포함한다(익명화 아님).
    name = _generic_address(name)
    zaxu_user = ZAXU_PERSONA.replace("{이름}", name).replace("사용자", name)

    skeleton = build_ziwei_skeleton(chart_facts)

    prompt = (
        f"{zaxu_user}\n\n"
        f"[확정 사실 골격 — 이 아래의 별·밝기·사화 배정·삼방사정 4궁은 Python이 facts에서 결정론적으로 생성한 정본입니다. 절대 변경·추가·재해석하지 마세요.]\n\n"
        f"{skeleton}\n"
        f"{star_dict_desc}"
        f"{aux_dict_desc}"
        f"{role_instructions}\n"
        f"출력 형식 (엄격 준수):\n"
        f"아래 4개 헤더를 정확히 이 순서로 쓰고, 각 헤더 바로 아래에는 산문만 작성하세요. 밝기 값(묘/왕/득/리/평/불/함)·'밝기' 단어·'화록=별' 같은 목록 표기·새로운 헤더는 쓰지 말고, 별 이름과 간지는 주어진 한글 표기만 정확히 사용하세요.\n\n"
        f"▸명궁과 주성\n"
        f"[이 섹션 산문만 — 명궁 주성(공궁이면 차용성)의 기질과 에너지를 자연스럽게 서술.]\n\n"
        f"▸사화의 흐름\n"
        f"[이 섹션 산문만 — 골격에 주어진 생년·대한 사화 배정을 해석으로 풀어서. 배정 자체를 목록으로 나열하거나 바꾸지 마세요.]\n\n"
        f"▸삼방사정의 회조\n"
        f"[이 섹션 산문만 — 삼방사정 4궁(명궁·재백궁·관록궁·천이궁)에 있는 주성·보조성만 다루세요. 차용은 명궁이 공궁일 때만 적용되며, 천이궁에 본래 있는 별을 '차용되었다'고 쓰지 마세요. 재백궁·관록궁·천이궁에 주성이 없으면 보조성이나 여백 흐름만 다루고 없는 주성을 지어내지 마세요.]\n\n"
        f"▸새겨둘 점\n"
        f"[이 섹션 산문만 — facts에 current_daxian이 있으면 나이 범위와 한글 간지를 자연스럽게 1문장 포함. 약점은 솔직히, 방향성은 건설적으로.]\n\n"
        f"{name}님의 명반이에요. 위 골격의 모든 사실은 변경할 수 없고, 한자·음독·밝기 값 표기는 금지예요. 문장 끝은 모두 '~이에요/해요'로 통일하고 '~합니다/~입니다'는 쓰지 마세요. 안전 고지·참고 문구는 시스템이 마지막에 자동으로 붙이므로 본문에 직접 쓰지 마세요.\n"
    )

    return prompt

# ---------------------------------------------------------------------------
# 메인 빌더
# ---------------------------------------------------------------------------

def build_ziwei_deep_prompt(
    chart_facts: dict,
    name: str = "사용자",
) -> tuple[str, str]:
    """LLM 호출용 (system_prompt, user_prompt) 튜플 반환.

    Args:
        chart_facts: 명반 확정 사실 dict
        name: 사용자 이름

    Returns:
        (system_prompt, user_prompt)
    """
    system = build_system_prompt()
    user = build_user_prompt(chart_facts, name)
    return (system, user)

# 도입부 다양화 (#2): 실사용자 피드백 후 판단. 현재는 일관된 자허 톤 유지 (표현 다양성 vs 사실 일관성 트레이드오프)