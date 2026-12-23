"""Display payload for the Ziwei Doushu 12-palaces life-domain reading.

The values come from ``ziwei_bridge``'s ``ziwei_iztro_adapter.mjs`` (iztro).
This module does not calculate a chart, guess missing birth time/gender, or
read a saved profile. When required inputs are missing it returns
``insufficient_input`` with a clear reason; when the chart payload is missing
or malformed it returns ``unavailable``.

Opposite-palace borrowing (대궁 차성) is made explicit whenever a palace has no
main stars. The reading vocabulary below is a versioned, non-fatalistic
self-reflection policy: it never makes appearance, medical/disease, or fearful
predictions. The integrated reading (``reading_narrative``) keeps its own natal
contract (``PERIOD_NOTE``) untouched; this payload belongs to the calculated
'나의 팔자' panel.
"""
from __future__ import annotations

from datetime import date
import re
from typing import Any, Dict, List, Optional

from .dayun_report import (
    BRANCH_KOREAN,
    FEMALE_VALUES,
    MALE_VALUES,
    STEM_KOREAN,
)
from .natal_pillars import is_valid_pillar
from .ziwei_formations import AUX_STAR_NAMES, STAR_KOREAN, evaluate_ziwei_formations

SCHEMA_VERSION = 1
RULE_VERSION = "ziwei-display-v1"
BASIS = "iztro_12palaces_civil_clock"

BRANCHES = ("子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥")
STEMS = ("甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸")
_PALACE_INDICES = {str(index): index for index in range(len(BRANCHES))}

STAR_THEME = {
    "紫微": "중심을 잡고 전체 흐름을 조율하려는 경향",
    "天機": "변화를 빠르게 읽고 대안을 설계하려는 경향",
    "太陽": "드러내어 나누고 주변을 밝히려는 경향",
    "武曲": "분명한 기준과 실행으로 결과를 내려는 경향",
    "天同": "부드럽게 조율하며 편안한 균형을 찾으려는 경향",
    "廉貞": "원칙을 세우고 관계의 경계를 살피려는 경향",
    "天府": "안정된 기반을 지키고 차분히 관리하려는 경향",
    "太陰": "세심하게 살피고 내면의 질서를 다지려는 경향",
    "貪狼": "호기심을 넓히고 새로운 경험을 탐색하려는 경향",
    "巨門": "근거를 따져 묻고 깊이 분석하려는 경향",
    "天相": "균형을 맞추고 신뢰를 이어 가려는 경향",
    "天梁": "원칙과 경험으로 주변을 살피고 보호하려는 경향",
    "七殺": "독립적으로 결단하고 변화를 돌파하려는 경향",
    "破軍": "기존 틀을 점검하고 새롭게 바꾸려는 경향",
}

AUX_STAR_HANJA_TO_KOREAN = {
    "左輔": "좌보", "右弼": "우필", "天魁": "천괴", "天鉞": "천월",
    "文昌": "문창", "文曲": "문곡", "祿存": "녹존", "天馬": "천마",
    "火星": "화성", "鈴星": "영성", "擎羊": "경양", "陀羅": "타라",
    "地空": "지공", "地劫": "지겁",
}
AUX_HANJA = {ko: hanja for hanja, ko in AUX_STAR_HANJA_TO_KOREAN.items()}
ALL_STAR_KOREAN = {**STAR_KOREAN, **AUX_STAR_HANJA_TO_KOREAN}

BRIGHTNESS_MAP = {
    "庙": ("廟", "묘"),
    "廟": ("廟", "묘"),
    "旺": ("旺", "왕"),
    "得": ("得", "득"),
    "利": ("利", "리"),
    "平": ("平", "평"),
    "不": ("不", "부"),
    "陷": ("陷", "함"),
}

SIHUA_LABELS = {
    "lu": "화록",
    "quan": "화권",
    "ke": "화과",
    "ji": "화기",
    "祿": "화록",
    "權": "화권",
    "科": "화과",
    "忌": "화기",
}

SIHUA_KEYS = {SIHUA_LABELS[key]: key for key in ("lu", "quan", "ke", "ji")}

WUXING_JU_KOREAN = {
    "水二局": "수이국",
    "木三局": "목삼국",
    "金四局": "금사국",
    "土五局": "토오국",
    "火六局": "화육국",
}

# Canonical 12 palaces in counter-clockwise order starting from 명궁(0).
# (id, ko_name, hanja_name, accepted_adapter_names, domain, domain_intro, reflection)
PALACE_SPECS = (
    (
        "ming", "명궁", "命宮", ("命宫", "命宮"),
        "기본 기질·자기 기준",
        "나를 움직이는 기준과 선택의 출발점을 돌아보는 영역이에요.",
        "요즘 내 선택에서 가장 먼저 지키고 싶은 기준 한 가지를 적어 보세요.",
    ),
    (
        "brothers", "형제궁", "兄弟宮", ("兄弟", "兄弟宮", "兄弟宫"),
        "형제·가까운 동료",
        "가까운 동료·형제와 역할을 나누고 협력하는 방식을 살피는 영역이에요.",
        "가까운 사람과 함께하는 일에서 서로 맡을 몫을 한 줄로 확인해 보세요.",
    ),
    (
        "spouse", "부처궁", "夫妻宮", ("夫妻", "夫妻宮", "夫妻宫"),
        "배우자·친밀한 관계",
        "가까운 관계에서 기대하는 거리감과 소통 방식을 돌아보는 영역이에요.",
        "소중한 사람에게 바라는 점 하나와 내가 줄 수 있는 배려 하나를 떠올려 보세요.",
    ),
    (
        "children", "자녀궁", "子女宮", ("子女", "子女宮", "子女宫"),
        "돌봄·후배·창작",
        "누군가를 돌보거나 새로운 결과물을 키워 가는 방식을 살피는 영역이에요.",
        "정성을 들여 키우고 싶은 일이나 관계 하나를 골라 작은 시간을 배정해 보세요.",
    ),
    (
        "wealth", "재백궁", "財帛宮", ("财帛", "財帛", "財帛宮", "财帛宫"),
        "재물·자원 관리",
        "돈과 시간, 에너지를 모으고 쓰는 습관을 점검하는 영역이에요.",
        "이번 달 수입·지출이나 시간 배분에서 기준을 세울 항목 하나를 정해 보세요.",
    ),
    (
        "health", "질액궁", "疾厄宮", ("疾厄", "疾厄宮", "疾厄宫"),
        "생활 리듬·휴식",
        "무리하기 쉬운 지점을 살피고 휴식과 생활 리듬을 조율하는 영역이에요.",
        "최근 피로가 쌓인 시간대를 떠올리고, 짧게라도 쉬어 갈 틈을 하나 정해 보세요.",
    ),
    (
        "travel", "천이궁", "遷移宮", ("迁移", "遷移", "遷移宮", "迁移宫"),
        "이동·외부 환경",
        "익숙한 공간을 벗어나 새로운 환경·사람을 만날 때의 태도를 살피는 영역이에요.",
        "낯선 자리나 변화 앞에서 내가 편안해지는 준비 습관 하나를 챙겨 보세요.",
    ),
    (
        "friends", "교우궁", "交友宮", ("仆役", "僕役", "奴僕", "交友", "交友宮", "交友宫"),
        "협력·네트워크",
        "동료·지인과의 교류와 도움을 주고받는 흐름을 돌아보는 영역이에요.",
        "함께 일하거나 자주 만나는 사람에게 고마웠던 점 한 가지를 전해 보세요.",
    ),
    (
        "career", "관록궁", "官祿宮", ("官禄", "官祿", "官祿宮", "官禄宫"),
        "일·역할·진로",
        "맡은 일을 풀어 가는 방식과 장기적인 방향을 점검하는 영역이에요.",
        "지금 맡은 일에서 가장 힘을 쏟고 싶은 핵심 과제 하나를 분명히 적어 보세요.",
    ),
    (
        "property", "전택궁", "田宅宮", ("田宅", "田宅宮", "田宅宫"),
        "주거·생활 기반",
        "머무는 공간과 가족·생활 기반을 안정적으로 가꾸는 방식을 살피는 영역이에요.",
        "내가 매일 머무는 공간에서 정돈하면 마음이 편해질 곳 한 군데를 골라 보세요.",
    ),
    (
        "fortune", "복덕궁", "福德宮", ("福德", "福德宮", "福德宫"),
        "마음의 여유·취향",
        "마음을 쉬게 하는 취향과 내면의 만족감을 돌아보는 영역이에요.",
        "결과와 상관없이 나에게 숨 돌릴 여유를 주는 활동 하나를 일정에 넣어 보세요.",
    ),
    (
        "parents", "부모궁", "父母宮", ("父母", "父母宮", "父母宫"),
        "윗사람·배움·지원",
        "윗사람·멘토와의 관계나 배움을 통해 기준을 세우는 흐름을 살피는 영역이에요.",
        "배울 점이 있는 사람의 조언이나 자료 하나를 골라 내 상황에 비춰 보세요.",
    ),
)

LIMITS = (
    "자미두수 12궁과 주성·대한은 iztro 양력→음력 변환과 현지 민간시 계산 결과입니다.",
    "밝기(묘왕리함)는 《자미두수전서》 권2 묘왕표 기준이며 야자시(23:00~23:59)는 익일 자시로 계산합니다.",
    "진태양시·경도 보정은 적용하지 않았습니다.",
    "주성이 없는 공궁은 맞은편 대궁의 주성을 빌려(대궁 차성) 흐름을 참고하는 전통 규칙을 적용하고, 해당 궁에 표시했습니다.",
    "대한 나이 구간과 현재 대한은 iztro 계산값입니다. 현재 대한은 기준일의 허세(태어난 해 1세, 음력 설마다 1세 증가)로 고르므로 만 나이·연 나이와 1~2세 차이가 날 수 있습니다.",
    "자미두수 12궁으로 외모·질병·사건을 예측하거나 좋고 나쁨을 단정하지 않습니다. 생활 영역별 성찰 주제로만 참고해 주세요.",
    "통합 성향 리포트는 원국 성향만 다루며 대한·대운·세운을 쓰지 않습니다. 이 화면의 계산값은 그 리포트와 별개입니다.",
)


def _gender_value(gender: Any) -> Optional[str]:
    if not isinstance(gender, str):
        return None
    value = gender.strip().lower()
    if value in MALE_VALUES:
        return "male"
    if value in FEMALE_VALUES:
        return "female"
    return None


def _has_birth_time(birth_time: Any) -> bool:
    if not isinstance(birth_time, str):
        return False
    clock = birth_time.strip()
    if not re.fullmatch(r"[0-9]{2}:[0-9]{2}", clock):
        return False
    return 0 <= int(clock[:2]) <= 23 and 0 <= int(clock[3:]) <= 59


def _valid_iso_date(value: Any) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False
    try:
        date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _blocked(status: str, reason: str) -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "rule_version": RULE_VERSION,
        "status": status,
        "reason": reason,
        "basis": BASIS,
        "wuxing_ju": "",
        "wuxing_ju_korean": "",
        "ming_branch": "",
        "ming_branch_korean": "",
        "body_palace_id": "",
        "body_palace_name": "",
        "reference_date": "",
        "nominal_age": None,
        "current_daxian": None,
        "empty_palace_count": 0,
        "palaces": [],
        "natal_sihua": {},
        "formations": evaluate_ziwei_formations([]),
        "summary": [],
        "limits": list(LIMITS),
    }


def _ganzhi_korean(ganzhi: str) -> str:
    if not isinstance(ganzhi, str) or len(ganzhi) != 2:
        return ""
    return STEM_KOREAN.get(ganzhi[0], "") + BRANCH_KOREAN.get(ganzhi[1], "")


def _sihua_index(raw_sihua: Any) -> Dict[tuple, str]:
    """Map (palace_index, star_hanja) -> Korean sihua label."""
    if not isinstance(raw_sihua, dict):
        return {}
    mapping: Dict[tuple, str] = {}
    for key, entry in raw_sihua.items():
        label = SIHUA_LABELS.get(key)
        if not label or not isinstance(entry, dict):
            continue
        star = entry.get("star")
        idx = entry.get("palace_index")
        if isinstance(star, str) and star in ALL_STAR_KOREAN and type(idx) is int and 0 <= idx <= 11:
            mapping[(idx, star)] = label
    return mapping


def _aux_stars_by_branch(raw_aux: Any) -> tuple[Dict[str, List[str]], List[str]]:
    """Keep observed placements and distinguish unlocated stars in older charts."""
    if not isinstance(raw_aux, dict):
        return {}, []
    by_branch = {branch: [] for branch in BRANCHES}
    unknown = []
    for star in sorted(AUX_STAR_NAMES):
        branch = raw_aux.get(star)
        if branch in BRANCHES:
            by_branch[branch].append(star)
        else:
            unknown.append(star)
    return by_branch, unknown


def _star_payload(star: str, branch_index: int, brightness_map: Dict[str, Any],
                  sihua_by_slot: Dict[tuple, str]) -> Dict[str, str]:
    raw_bright = brightness_map.get(f"{branch_index}_{star}", "")
    hanja_bright, ko_bright = BRIGHTNESS_MAP.get(raw_bright, ("", ""))
    return {
        "hanja": star,
        "korean": ALL_STAR_KOREAN[star],
        "brightness": hanja_bright,
        "brightness_label": ko_bright,
        "sihua": sihua_by_slot.get((branch_index, star), ""),
    }


def _format_star_names(stars: List[Dict[str, str]]) -> str:
    return "·".join(star["korean"] for star in stars)


def _object_particle(word: str) -> str:
    """을/를 for a Korean star name (자미를, 칠살을)."""
    last = word[-1:] if word else ""
    if "가" <= last <= "힣":
        return "을" if (ord(last) - 0xAC00) % 28 else "를"
    return "을"


def _palace_reading(domain_intro: str, main_stars: List[Dict[str, str]],
                    borrowed_stars: List[Dict[str, str]], opposite_name: str) -> str:
    if main_stars:
        themes = [STAR_THEME[star["hanja"]] for star in main_stars if star["hanja"] in STAR_THEME]
        names = _format_star_names(main_stars)
        if themes:
            joined = "과 ".join(themes) if len(themes) == 2 else ", ".join(themes)
            return f"{domain_intro} 이 체계에서는 주성 {names}에서 {joined}을 봐요."
        return f"{domain_intro} 주성 {names}의 흐름을 참고해요."
    if borrowed_stars:
        themes = [STAR_THEME[star["hanja"]] for star in borrowed_stars if star["hanja"] in STAR_THEME]
        names = _format_star_names(borrowed_stars)
        if themes:
            joined = "과 ".join(themes) if len(themes) == 2 else ", ".join(themes)
            return (
                f"{domain_intro} 주성이 없는 공궁이라 맞은편 대궁({opposite_name})의 "
                f"{names}{_object_particle(names)} 빌려(대궁 차성) {joined}을 봐요."
            )
        return (
            f"{domain_intro} 주성이 없는 공궁이라 맞은편 대궁({opposite_name})의 "
            f"{names}{_object_particle(names)} 빌려(대궁 차성) 참고해요."
        )
    return f"{domain_intro} 주성이 없는 공궁이며 맞은편 대궁({opposite_name})에도 주성이 없어 보조 흐름만 참고해요."


def ming_only_reading(main_stars: List[Dict[str, str]]) -> str:
    """Build the free Ming text entirely from its own stars."""
    if not main_stars:
        return "명궁은 주성이 없는 공궁이에요. 기본 배치와 간지 정보를 함께 보여 드려요."
    return _palace_reading(PALACE_SPECS[0][5], main_stars, [], "")


def _borrowing_note(is_empty: bool, opposite_name: str,
                    borrowed_stars: List[Dict[str, str]]) -> str:
    if not is_empty:
        return ""
    if borrowed_stars:
        names = _format_star_names(borrowed_stars)
        return (
            f"공궁 · 대궁 차성: 이 궁에 주성이 없어 맞은편 대궁({opposite_name})의 "
            f"주성({names})을 빌려 흐름을 참고해요."
        )
    return (
        f"공궁: 이 궁과 맞은편 대궁({opposite_name}) 모두 주성이 없어 "
        "보조 흐름만 참고해요."
    )


def _validate_chart(ziwei_chart: Any) -> Optional[Dict[str, Any]]:
    """Return normalized validated fields from ziwei_chart, or None if invalid."""
    if not isinstance(ziwei_chart, dict) or ziwei_chart.get("ok") is not True:
        return None
    ming = ziwei_chart.get("ming_gong")
    if not isinstance(ming, dict):
        return None
    ming_idx = ming.get("index")
    ming_branch = ming.get("branch")
    if type(ming_idx) is not int or not 0 <= ming_idx <= 11:
        return None
    if ming_branch != BRANCHES[ming_idx]:
        return None

    raw_stars = ziwei_chart.get("stars")
    if not isinstance(raw_stars, dict):
        return None
    stars_by_idx: Dict[int, List[str]] = {i: [] for i in range(12)}
    for key, star_list in raw_stars.items():
        idx = _PALACE_INDICES.get(key)
        if idx is None:
            return None
        if not isinstance(star_list, list) or not all(
            isinstance(s, str) and s in STAR_KOREAN for s in star_list
        ):
            return None
        stars_by_idx[idx] = list(star_list)
    # iztro omits empty palaces. Only a complete inventory of the 14 major
    # stars distinguishes an empty palace from a truncated placement map.
    placed_stars = [star for placements in stars_by_idx.values() for star in placements]
    if len(placed_stars) != len(STAR_KOREAN) or set(placed_stars) != STAR_KOREAN.keys():
        return None

    brightness = ziwei_chart.get("brightness", {})
    if brightness is None:
        brightness = {}
    if not isinstance(brightness, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in brightness.items()
    ):
        return None

    # 궁 천간은 대한 천간으로 대체하지 않는다: 12궁 모두 있어야 한다.
    palace_stems = ziwei_chart.get("palace_stems")
    if not isinstance(palace_stems, dict) or palace_stems.keys() != _PALACE_INDICES.keys():
        return None
    for stem in palace_stems.values():
        if not isinstance(stem, str) or stem not in STEMS:
            return None

    raw_daxian = ziwei_chart.get("daxian")
    if not isinstance(raw_daxian, list) or len(raw_daxian) != 12:
        return None
    daxian_by_idx: Dict[int, Dict[str, Any]] = {}
    for entry in raw_daxian:
        if not isinstance(entry, dict):
            return None
        idx = entry.get("index")
        if type(idx) is not int or not 0 <= idx <= 11 or idx in daxian_by_idx:
            return None
        branch = entry.get("branch")
        if branch != BRANCHES[idx]:
            return None
        rng = entry.get("range")
        if (
            not isinstance(rng, list)
            or len(rng) != 2
            or type(rng[0]) is not int
            or type(rng[1]) is not int
            or rng[0] < 0
            or rng[1] < rng[0]
        ):
            return None
        ganzhi = entry.get("ganzhi", "")
        if not is_valid_pillar(ganzhi) or ganzhi[1] != branch:
            return None
        order = (ming_idx - idx) % 12
        accepted_names = PALACE_SPECS[order][3]
        palace_name = entry.get("palace_name")
        if not isinstance(palace_name, str) or palace_name not in accepted_names:
            return None
        daxian_by_idx[idx] = {
            "age_from": rng[0],
            "age_to": rng[1],
            "ganzhi": ganzhi,
            "stem": ganzhi[0],
        }
    if len(daxian_by_idx) != 12:
        return None

    wuxing_ju_raw = ziwei_chart.get("wuxing_ju")
    ju_name = ""
    if isinstance(wuxing_ju_raw, dict) and isinstance(wuxing_ju_raw.get("ju_name"), str):
        ju_name = wuxing_ju_raw["ju_name"]

    body_palace = ziwei_chart.get("body_palace")
    if body_palace is not None and body_palace not in BRANCHES:
        return None

    # 기준일 운한(iztro horoscope). 없으면 현재 대한을 고르지 않는다. 있으면
    # iztro가 고른 대한이 허세와 대한 구간에 맞는지 대조하고, 어긋나면 거부한다.
    horoscope = ziwei_chart.get("horoscope")
    if horoscope is not None:
        if not isinstance(horoscope, dict) or not _valid_iso_date(horoscope.get("target_date")):
            return None
        if horoscope.get("age_divide") != "normal":
            return None
        nominal_age = horoscope.get("nominal_age")
        if type(nominal_age) is not int or nominal_age < 1:
            return None
        matches = [
            idx for idx, dx in daxian_by_idx.items()
            if dx["age_from"] <= nominal_age <= dx["age_to"]
        ]
        decadal_index = horoscope.get("decadal_index")
        if decadal_index is None:
            if matches or horoscope.get("decadal_ganzhi") is not None:
                return None
        elif (
            type(decadal_index) is not int
            or matches != [decadal_index]
            or horoscope.get("decadal_ganzhi") != daxian_by_idx[decadal_index]["ganzhi"]
        ):
            return None

    return {
        "ming_idx": ming_idx,
        "ming_branch": ming_branch,
        "stars_by_idx": stars_by_idx,
        "brightness": brightness,
        "palace_stems": palace_stems,
        "daxian_by_idx": daxian_by_idx,
        "sihua_by_slot": _sihua_index(ziwei_chart.get("sihua")),
        "ju_name": ju_name,
        "body_palace": body_palace or "",
        "horoscope": horoscope,
    }


def build_ziwei_report(
    ziwei_chart: Any,
    *,
    birth_date: Any,
    birth_time: Any,
    gender: Any,
    reference_date: Any = None,
) -> Dict[str, Any]:
    """Build the JSON-safe Ziwei 12-palaces display payload, or an explicit blocked state."""
    if not _has_birth_time(birth_time):
        return _blocked(
            "insufficient_input",
            "출생시각을 입력하지 않아 자미두수 12궁을 계산하지 않았습니다.",
        )
    if _gender_value(gender) is None:
        return _blocked(
            "insufficient_input",
            "성별을 선택하지 않아 자미두수 12궁을 계산하지 않았습니다.",
        )
    if not _valid_iso_date(birth_date):
        return _blocked(
            "unavailable",
            "출생일을 확인하지 못해 자미두수 12궁을 표시하지 않았습니다.",
        )

    validated = _validate_chart(ziwei_chart)
    if validated is None:
        return _blocked(
            "unavailable",
            "자미두수 12궁 계산 결과를 받지 못했거나 형식이 올바르지 않아 표시하지 않았습니다.",
        )

    # 현재 대한은 iztro가 기준일로 계산한 허세·대한만 쓴다. 기준일이 요청과
    # 다르거나 운한 계산이 없으면 고르지 않는다(연 나이로 추정하지 않음).
    horoscope = validated["horoscope"]
    if horoscope is not None and horoscope["target_date"] != reference_date:
        horoscope = None
    ref_date = horoscope["target_date"] if horoscope else ""
    nominal_age = horoscope["nominal_age"] if horoscope else None
    current_idx = horoscope["decadal_index"] if horoscope else None

    ming_idx = validated["ming_idx"]
    stars_by_idx = validated["stars_by_idx"]
    brightness = validated["brightness"]
    palace_stems = validated["palace_stems"]
    daxian_by_idx = validated["daxian_by_idx"]
    sihua_by_slot = validated["sihua_by_slot"]
    body_palace = validated["body_palace"]
    aux_by_branch, unknown_aux = _aux_stars_by_branch(ziwei_chart.get("aux_stars"))
    # The 全書 natal table assigns 化祿 to a major star. Confirm the carrier
    # actually occupies the recorded palace before using it in a formation.
    natal_lu = {idx: STAR_KOREAN[star] for (idx, star), label in sihua_by_slot.items()
                if label == "화록" and star in STAR_KOREAN and star in stars_by_idx[idx]}

    natal_sihua: Dict[str, Dict[str, Any]] = {}
    palaces: List[Dict[str, Any]] = []
    current_daxian: Optional[Dict[str, Any]] = None
    body_palace_id = ""
    body_palace_name = ""

    for order, spec in enumerate(PALACE_SPECS):
        palace_id, ko_name, hanja_name, _aliases, domain, domain_intro, reflection = spec
        branch_idx = (ming_idx - order) % 12
        branch = BRANCHES[branch_idx]
        branch_ko = BRANCH_KOREAN[branch]
        daxian = daxian_by_idx[branch_idx]
        stem = palace_stems[str(branch_idx)]
        ganzhi = stem + branch
        ganzhi_ko = _ganzhi_korean(ganzhi)

        opp_order = (order + 6) % 12
        opp_idx = (branch_idx + 6) % 12
        opp_id, opp_name = PALACE_SPECS[opp_order][0], PALACE_SPECS[opp_order][1]

        main_stars = [
            _star_payload(star, branch_idx, brightness, sihua_by_slot)
            for star in stars_by_idx[branch_idx]
        ]
        aux_details = [
            _star_payload(AUX_HANJA[name], branch_idx, brightness, sihua_by_slot)
            for name in aux_by_branch.get(branch, [])
        ]
        for kind, carriers in (("major", main_stars), ("aux", aux_details)):
            for carrier in carriers:
                label = carrier["sihua"]
                if label:
                    natal_sihua[SIHUA_KEYS[label]] = {
                        "label": label, "star_hanja": carrier["hanja"],
                        "star_korean": carrier["korean"], "star_kind": kind,
                        "palace_id": palace_id, "branch": branch, "branch_korean": branch_ko,
                    }
        is_empty = len(main_stars) == 0
        borrowed_stars = (
            [
                _star_payload(star, opp_idx, brightness, sihua_by_slot)
                for star in stars_by_idx[opp_idx]
            ]
            if is_empty
            else []
        )

        is_body = bool(body_palace and branch == body_palace)
        if is_body:
            body_palace_id = palace_id
            body_palace_name = ko_name

        is_current = current_idx is not None and branch_idx == current_idx

        palace_entry = {
            "order": order + 1,
            "id": palace_id,
            "name": ko_name,
            "hanja": hanja_name,
            "domain": domain,
            "branch_index": branch_idx,
            "branch": branch,
            "branch_korean": branch_ko,
            "ganzhi": ganzhi,
            "ganzhi_korean": ganzhi_ko,
            "is_body_palace": is_body,
            "main_stars": main_stars,
            "aux_stars": aux_by_branch.get(branch),
            "aux_star_details": aux_details,
            "natal_lu_star": natal_lu.get(branch_idx, "") if natal_lu else None,
            "is_empty": is_empty,
            "opposite_palace_id": opp_id,
            "opposite_palace_name": opp_name,
            "borrowed_stars": borrowed_stars,
            "borrowing_note": _borrowing_note(is_empty, opp_name, borrowed_stars),
            "daxian_age_from": daxian["age_from"],
            "daxian_age_to": daxian["age_to"],
            "daxian_ganzhi": daxian["ganzhi"],
            "daxian_ganzhi_korean": _ganzhi_korean(daxian["ganzhi"]),
            "is_current_daxian": is_current,
            "reading": _palace_reading(domain_intro, main_stars, borrowed_stars, opp_name),
            "reflection": reflection,
        }
        if unknown_aux:
            palace_entry["unknown_aux_stars"] = list(unknown_aux)
        palaces.append(palace_entry)

        if is_current:
            current_daxian = {
                "palace_id": palace_id,
                "palace_name": ko_name,
                "domain": domain,
                "branch": branch,
                "branch_korean": branch_ko,
                "ganzhi": daxian["ganzhi"],
                "ganzhi_korean": _ganzhi_korean(daxian["ganzhi"]),
                "age_from": daxian["age_from"],
                "age_to": daxian["age_to"],
                "nominal_age": nominal_age,
                "reference_date": ref_date,
                "main_stars": main_stars,
                "is_empty": is_empty,
                "opposite_palace_name": opp_name,
                "borrowed_stars": borrowed_stars,
            }

    ming_palace = palaces[0]
    ju_name = validated["ju_name"]
    ju_ko = WUXING_JU_KOREAN.get(ju_name, "")
    empty_palaces = [p for p in palaces if p["is_empty"]]

    ming_star_desc = (
        f"주성 {_format_star_names(ming_palace['main_stars'])}"
        if ming_palace["main_stars"]
        else f"공궁(대궁 {ming_palace['opposite_palace_name']} {_format_star_names(ming_palace['borrowed_stars'])} 차성)"
        if ming_palace["borrowed_stars"]
        else "공궁"
    )
    ju_part = f" · {ju_name}({ju_ko})" if ju_name and ju_ko else (f" · {ju_name}" if ju_name else "")
    body_part = f" · 신궁은 {body_palace_name}" if body_palace_name else ""
    summary = [
        f"명궁은 {ming_palace['ganzhi']}({ming_palace['ganzhi_korean']}) 자리의 {ming_star_desc}{ju_part}{body_part}입니다.",
    ]
    if current_daxian is not None:
        summary.append(
            f"현재 대한은 {current_daxian['palace_name']}({current_daxian['domain']}) · "
            f"{current_daxian['ganzhi']}({current_daxian['ganzhi_korean']}) · "
            f"{current_daxian['age_from']}~{current_daxian['age_to']}세 구간입니다"
            f"({ref_date} 기준 허세 {nominal_age}세)."
        )
    elif horoscope is None:
        summary.append("기준일 운한 계산을 받지 못해 현재 대한 구간을 표시하지 않습니다.")
    else:
        summary.append(f"{ref_date} 기준 허세 {nominal_age}세는 이 명반의 대한 구간에 들어 있지 않습니다.")

    if empty_palaces:
        empty_names = "·".join(p["name"] for p in empty_palaces)
        summary.append(
            f"주성이 없는 공궁({empty_names})은 맞은편 대궁의 주성을 빌려(대궁 차성) 흐름을 참고해요."
        )

    return {
        "schema_version": SCHEMA_VERSION,
        "rule_version": RULE_VERSION,
        "status": "ready",
        "reason": "",
        "basis": BASIS,
        "wuxing_ju": ju_name,
        "wuxing_ju_korean": ju_ko,
        "ming_branch": ming_palace["branch"],
        "ming_branch_korean": ming_palace["branch_korean"],
        "body_palace_id": body_palace_id,
        "body_palace_name": body_palace_name,
        "reference_date": ref_date,
        "nominal_age": nominal_age,
        "current_daxian": current_daxian,
        "empty_palace_count": len(empty_palaces),
        "palaces": palaces,
        "natal_sihua": natal_sihua,
        "formations": evaluate_ziwei_formations(
            palaces, body_palace_id=body_palace_id,
            soul_star=ziwei_chart.get("soul_star"), body_star=ziwei_chart.get("body_star"),
        ),
        "summary": summary,
        "limits": list(LIMITS),
    }
