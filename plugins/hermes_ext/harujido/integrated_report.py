"""Evidence-linked natal interpretation. Local engines; no LLM, network or storage.

The vocabulary below is a versioned, deliberately small interpretation policy,
not a scientific personality measurement. Agreement means that these rules
use the same reflection theme; it does not mean independent predictive proof.
Only computed cards contribute. Calendar periods and old confidence fields are
never mixed into this natal report.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime
import math
import re
import unicodedata
from zoneinfo import ZoneInfo

from .astro_method_card import format_sign_degree
from .bazi_bridge import shichen_boundary_notice
from .bazi_reference import EARTHLY_BRANCHES, HEAVENLY_STEMS
from .ephemeris import exclusion_reason
from .natal_pillars import confirmed_pillars, is_valid_pillar
from .oracle_input import from_profile
from .oracle_method_adapters import adapt_all
from .oracle_method_card import OracleMethodCard
from .oracle_renderer import astrology_sign_positions, is_calculated_card
from .vedic_schema import SIDEREAL_SIGNS
from .western_schema import KOREAN_SIGN_MAP, TROPICAL_SIGNS
from .qimen_chaibu import _TRIGRAMS
from .reading_narrative import (CHAPTER_HEADING_LABEL, POLE_LABELS, REFLECTIONS, SUPPORTING_METHODS,
                                SUPPORTING_TITLE, build_cross_summary_parts, build_chapters,
                                cross_summary_block, build_lead, glossary_for, render_story, report_title, scopes_for,
                                method_takeaway, reason_haeyo, _topic_particle, _join_with_and)

METHODS = {"bazi": "사주", "ziwei": "자미두수", "western": "서양 점성술", "vedic": "베딕 점성술", "qimen": "기문둔갑"}
THEMES = CHAPTER_HEADING_LABEL
RULE_VERSION = "natal-reflection-2"
METHOD_BACKENDS = {"bazi": "lunar-javascript", "ziwei": "ziwei-iztro-adapter",
                   "western": "skyfield-jpl-de440s", "vedic": "skyfield-jpl-de440s-lahiri", "qimen": "qimen-chaibu-v1"}
BASIS = {
    "bazi": "절기 기준 년·월주와 현지 민간시 일·시주로 계산해요. 모르는 시주는 빼고, 진태양시 보정은 하지 않았어요.",
    "ziwei": "iztro 양력→음력 변환과 현지 민간 날짜·시각으로 계산해요. 진태양시 보정은 하지 않았어요.",
    "western": "DE440s 천체력의 지구 중심 겉보기 열대황도로 계산해요. 출생시각은 IANA 시간대로 UTC에 맞춰요.",
    "vedic": "출생지 시간대(IANA)를 적용해 UTC로 바꾼 뒤, Skyfield/JPL DE440s의 항성황도·Lahiri 기준으로 라시를 구해요.",
    "qimen": "출생 시각의 절기(DE440s)와 현지 민간시로 본명 기문국(拆補·轉盤·寄坤)을 계산해요. 질문 시각 판이 아닌 출생 시각 기준이에요.",
}
POLES = POLE_LABELS
STEMS = dict(zip("甲乙丙丁戊己庚辛壬癸", "목목화화토토금금수수"))
BRANCHES = dict(zip("子丑寅卯辰巳午未申酉戌亥", "수토목목토화화토금금토수"))
ELEMENT_POLES = {"목": "adaptation", "화": "initiative", "토": "structure", "금": "structure", "수": "reflection"}
# Everyday suggestions keep the existing day-branch -> element -> pole rule.
# These are conditional examples, not newly inferred personality traits.
BAZI_RELATIONSHIP_PRACTICE = {
    "목": "의견이 다르다면, 내 설명을 보태기 전에 상대가 중요하게 보는 점을 하나 물어보세요.",
    "화": "먼저 연락할 때는 바라는 점 하나를 짧게 말하고 상대의 답을 들어보세요.",
    "토": "함께 약속을 정한다면, 서로 가능한 시간과 맡을 일을 하나씩 확인해 보세요.",
    "금": "서로 원하는 것이 다르다면, 꼭 필요한 것과 양보할 수 있는 것을 하나씩 나눠 보세요.",
    "수": "바로 답하기 어렵다면, 잠시 생각할 시간을 요청한 뒤 내 뜻을 한 문장으로 전해 보세요.",
}
WESTERN_SIGNS = tuple(KOREAN_SIGN_MAP[sign] for sign in TROPICAL_SIGNS)
RASHIS = tuple(SIDEREAL_SIGNS)
SIGN_POLES = ("initiative", "structure", "adaptation", "connection", "initiative", "structure", "connection", "reflection", "adaptation", "structure", "adaptation", "reflection")
PLANET_LABELS = {"Sun": "태양", "Moon": "달", "Venus": "금성", "Mercury": "수성", "Saturn": "토성"}
STAR_POLES = {
    "紫微": "initiative", "天機": "adaptation", "太陽": "connection", "武曲": "structure",
    "天同": "connection", "廉貞": "structure", "天府": "structure", "太陰": "reflection",
    "貪狼": "initiative", "巨門": "reflection", "天相": "connection", "天梁": "connection",
    "七殺": "initiative", "破軍": "adaptation", "文昌": "adaptation", "文曲": "reflection",
    "左輔": "connection", "右弼": "connection",
}
QIMEN_DOOR_POLES = {
    "開門": "initiative", "傷門": "initiative", "生門": "structure", "死門": "structure",
    "休門": "connection", "景門": "connection", "杜門": "reflection", "驚門": "adaptation",
}
QIMEN_DEITY_POLES = {
    "九天": "initiative", "白虎": "initiative", "值符": "structure", "九地": "structure",
    "六合": "connection", "太陰": "reflection", "玄武": "reflection", "騰蛇": "adaptation",
}
QIMEN_STAR_POLES = {
    "天沖": "initiative", "天英": "initiative", "天任": "structure", "天心": "structure", "天禽": "structure",
    "天輔": "connection", "天柱": "connection", "天芮": "reflection", "天蓬": "adaptation",
}
QIMEN_READINGS = {
    "開門": "개문", "傷門": "상문", "生門": "생문", "死門": "사문",
    "休門": "휴문", "景門": "경문", "杜門": "두문", "驚門": "경문",
    "九天": "구천", "白虎": "백호", "值符": "직부", "九地": "구지",
    "六合": "육합", "太陰": "태음", "玄武": "현무", "騰蛇": "등사",
    "天沖": "천충", "天英": "천영", "天任": "천임", "天心": "천심", "天禽": "천금",
    "天輔": "천보", "天柱": "천주", "天芮": "천예", "天蓬": "천봉",
}
LIMITATIONS = [
    "이 리포트는 출생 성향을 살펴보는 간략한 전통 해석이에요. 오늘·이번 달의 운세나 사건이 일어날 시기는 계산하지 않아요.",
    "계산된 간지·별 배치와 성향 해석은 서로 달라요. 해석 규칙은 서비스의 성찰용 분류이고, 과학적 성격 진단이나 예측 확률이 아니에요.",
    "여러 체계의 공통점은 같은 해석 주제가 반복된 거예요. 독립적인 증거가 늘거나 예측 정확도가 높아진 건 아니에요.",
    "체계마다 황도·역법·해석 기준이 달라서 강조점이 다를 수 있어요. 서로 다른 관점을 하나의 점수로 합치지 않아요.",
    "이 결과는 출생정보에서 나온 데이터라 익명화된 정보가 아니에요. 의학·투자·법률 결정을 대신하지 않아요.",
]


def _input(profile):
    """Validate without echoing raw input or consulting a saved profile store."""
    if not isinstance(profile, dict):
        raise ValueError("profile")
    birth_date = profile.get("birth_date")
    birth_time = "" if profile.get("unknown_time") is True else profile.get("birth_time", "")
    zone = profile.get("timezone")
    if not isinstance(birth_date, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", birth_date):
        raise ValueError("date")
    date.fromisoformat(birth_date)
    if not isinstance(birth_time, str) or (birth_time and not re.fullmatch(r"[0-9]{2}:[0-9]{2}", birth_time)):
        raise ValueError("time")
    if not isinstance(zone, str) or not zone:
        raise ValueError("zone")
    ZoneInfo(zone)
    if birth_time:
        from .birth_clock import resolve_wall_time
        # Python versions may normalize ISO 24:00 to the following day. A birth
        # clock must retain the supplied date and therefore rejects that spelling.
        wall = datetime(*map(int, birth_date.split("-")), *map(int, birth_time.split(":")))
        resolve_wall_time(wall, zone)
    gender = profile.get("gender", "unknown")
    if gender not in {"male", "female", "unknown", ""}:
        raise ValueError("gender")
    clean = {"birth_date": birth_date, "birth_time": birth_time, "timezone": zone, "gender": gender,
             "birth_time_precision": profile.get("birth_time_precision", "exact")}
    if profile.get("use_true_solar_time") is True:
        clean["use_true_solar_time"] = True
        clean["solar_longitude"] = profile.get("solar_longitude")
    lat, lon = profile.get("latitude"), profile.get("longitude")
    if lat is not None or lon is not None:
        if any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v)
               or not -limit <= v <= limit for v, limit in ((lat, 90), (lon, 180))):
            raise ValueError("location")
        clean.update(latitude=lat, longitude=lon)
    return clean


class _Findings:
    def __init__(self):
        self.evidence = {}
        self.claims = {key: [] for key in THEMES}

    def add(self, method, theme, anchor, label, value, pole, *, text=None):
        evidence_id = f"{method}.{anchor}"
        self.evidence[evidence_id] = {"id": evidence_id, "method": method, "label": label, "value": value}
        self.claims[theme].append({
            "id": f"{method}.{anchor}.{theme}", "method": method, "time_scope": "natal",
            "rule_id": f"{RULE_VERSION}/{method}/{anchor}/{pole}/{theme}",
            "evidence_ids": [evidence_id], "axis": "approach", "pole": pole,
            "text": text if text is not None else
                    f"{METHODS[method]}의 {label} 계산값을 {THEMES[theme]}에서 ‘{POLES[pole]}’ 주제로 풀었어요.",
        })


def _resource_counts(pillars, elements):
    """Validate adapter counts against all eight known characters, without repair."""
    if not isinstance(elements, dict) or not elements:
        return None
    expected = {element: 0 for element in ELEMENT_POLES}
    for key in ("year", "month", "day", "time"):
        pillar = pillars.get(key)
        if not is_valid_pillar(pillar):
            return None
        expected[STEMS[pillar[0]]] += 1
        expected[BRANCHES[pillar[1]]] += 1
    aliases = {key: element for element, char in zip("목화토금수", "木火土金水")
               for key in (element, f"{element}({char})")}
    counts = {element: 0 for element in ELEMENT_POLES}
    for key, value in elements.items():
        if key not in aliases or type(value) is not int or not 0 <= value <= 8:
            return None
        element = aliases[key]
        if value != expected[element]:
            return None
        counts[element] = value
    return counts if counts == expected else None


def _bazi(facts, out, *, time_known):
    pillars = facts.get("eight_char", {})
    if not isinstance(pillars, dict):
        return
    for theme, key, label, part, mapping in (
        ("temperament", "day", "일간 오행", 0, STEMS),
        ("relationships", "day", "일지 오행", 1, BRANCHES),
        ("work", "month", "월지 오행", 1, BRANCHES),
    ):
        pillar = pillars.get(key)
        if is_valid_pillar(pillar):
            element = mapping[pillar[part]]
            text = None
            if theme == "relationships":
                text = (
                    f"{BAZI_RELATIONSHIP_PRACTICE[element]} "
                    f"계산된 일지 {pillar[part]}({element})에서 ‘{POLES[ELEMENT_POLES[element]]}’ 주제를 읽은 제안이에요. "
                    "실제 관계나 성격을 확인한 결과는 아니에요.")
            out.add("bazi", theme, f"{key}_{part}", label, f"{pillar[part]} · {element}", ELEMENT_POLES[element], text=text)
    counts = _resource_counts(pillars, facts.get("elements")) if time_known else None
    if counts is not None:
        peak = max(counts.values())
        leaders = [element for element, count in counts.items() if count == peak]
        value = f"{'·'.join(leaders)} {'각 ' if len(leaders) > 1 else ''}{peak}개"
        # Share one display value while retaining a claim for each tied element.
        for element in leaders:
            out.add("bazi", "resources", f"elements_{element}", "팔자 오행 개수의 최다 항목",
                    value, ELEMENT_POLES[element])


def _ming_placements(facts):
    """Use the bridge's Ming selection, retaining palace lookup for older cards."""
    ming = facts.get("ming_gong")
    index = ming.get("index") if isinstance(ming, dict) else None
    if type(index) is not int or not 0 <= index < 12:
        return False, []
    borrowed = ming.get("is_empty")
    placements = ming.get("borrowed_stars" if borrowed else "main_stars")
    if type(borrowed) is not bool or not isinstance(placements, list):
        stars = facts.get("stars_full") or facts.get("stars", {})
        if not isinstance(stars, dict):
            return False, []
        entries = stars.get(str(index), [])
        if not isinstance(entries, list):
            return False, []
        if any(star in STAR_POLES for star in entries):
            return False, entries
        opposite = str((index + 6) % 12)
        if opposite in stars:
            entries = stars[opposite]
            return True, entries if isinstance(entries, list) else []
        borrowed, placements = True, ming.get("borrowed_stars", [])
    if not isinstance(placements, list):
        return borrowed, []
    return borrowed, [item["star"] for item in placements
                      if isinstance(item, dict) and isinstance(item.get("star"), str)]


def _ziwei(facts, out):
    borrowed, entries = _ming_placements(facts)
    for star in entries:
        if star in STAR_POLES:
            anchor = f"borrowed_ming_{star}" if borrowed else f"ming_{star}"
            label = "명궁 공궁 · 천이궁 차성" if borrowed else "명궁에 배치된 별"
            value = f"{star} (대궁 차성)" if borrowed else star
            for theme in ("temperament", "relationships"):
                out.add("ziwei", theme, anchor, label, value, STAR_POLES[star])
    sihua = facts.get("sihua", {})
    if isinstance(sihua, dict):
        for key, theme, label in (("權", "work", "화권의 별"), ("科", "work", "화과의 별"), ("祿", "resources", "화록의 별")):
            entry = sihua.get(key)
            star = entry.get("star") if isinstance(entry, dict) else None
            if star in STAR_POLES:
                out.add("ziwei", theme, f"sihua_{key}", label, star, STAR_POLES[star])


def _astrology(method, facts, out):
    positions = astrology_sign_positions(method, facts)
    for theme, planet in (("temperament", "Sun" if method == "western" else "Moon"),
                          ("relationships", "Venus"), ("work", "Mercury"), ("resources", "Saturn")):
        if planet not in positions:
            continue
        index, degree = positions[planet]
        if method == "western":
            sign = f"열대황도 {WESTERN_SIGNS[index]}"
        else:
            sign = f"항성황도 {RASHIS[index]}"
        value = f"{sign} {format_sign_degree(degree, 2)}"
        out.add(method, theme, planet.lower(), f"{PLANET_LABELS[planet]}의 별자리", value, SIGN_POLES[index])


def _qimen(facts, out):
    palaces = facts["palaces"]
    for theme, anchor, label, palace_key, poles in (
        ("temperament", "day_door", "출생국 일간 낙궁의 팔문", "day_palace_num", QIMEN_DOOR_POLES),
        ("relationships", "day_deity", "출생국 일간 낙궁의 팔신", "day_palace_num", QIMEN_DEITY_POLES),
        ("work", "zhi_fu_star", "출생국 직부성", "zhi_fu_palace", QIMEN_STAR_POLES),
        ("resources", "zhi_shi_door", "출생국 직사문", "zhi_shi_palace", QIMEN_DOOR_POLES),
    ):
        symbol = facts[anchor]
        pole, reading = poles[symbol], QIMEN_READINGS[symbol]
        number = facts[palace_key]
        trigram = facts["day_trigram"] if palace_key == "day_palace_num" else palaces[str(number)]["trigram"]
        if type(number) is not int or number not in (1, 2, 3, 4, 6, 7, 8, 9) or _TRIGRAMS[number] != trigram:
            raise ValueError("Invalid natal Qimen palace")
        place = f"{trigram} {number}궁"
        out.add("qimen", theme, anchor, label, f"{symbol}({reading}) · {place}", pole,
                text=f"기문둔갑은 {place}에 놓인 {reading}에서 ‘{POLES[pole]}’ 주제를 읽어요.")


def _compare(claims):
    groups = defaultdict(list)
    method_poles = defaultdict(set)
    for claim in claims:
        groups[claim["pole"]].append(claim)
        method_poles[claim["method"]].add(claim["pole"])
    agreements = []
    for pole, group in groups.items():
        methods = [m for m in METHODS if pole in method_poles.get(m, ())]
        if len(methods) >= 2:
            agreements.append({"text": f"{'·'.join(METHODS[m] for m in methods)}에서 ‘{POLES[pole]}’ 주제가 반복돼요.",
                               "methods": methods, "claim_ids": [c["id"] for c in group]})
    differences = []
    if len({frozenset(poles) for poles in method_poles.values()}) >= 2:
        # Name each system once, even when it reads two poles for one theme.
        # Particles follow the final syllable: "서양 점성술은", "‘소통’과 …".
        by_method = []
        for method in METHODS:
            poles = [pole for pole in groups if pole in method_poles.get(method, ())]
            if poles:
                label = METHODS[method]
                by_method.append(f"{label}{_topic_particle(label)} "
                                 + _join_with_and([f"‘{POLES[pole]}’" for pole in poles]))
        differences.append({"text": "강조점이 달라요. " + ", ".join(by_method) + ".",
                            "methods": [m for m in METHODS if m in method_poles],
                            "claim_ids": [c["id"] for c in claims]})
    return agreements, differences


def _input_exclusion(method, inp):
    if inp is None:
        return "유효한 출생일·시각 형식·시간대가 필요합니다. 원문 입력을 다시 확인해 주세요."
    if method in {"ziwei", "western", "vedic", "qimen"} and not inp.has_birth_time:
        return "출생시각 미상으로 시간에 의존하는 계산을 제외했습니다."
    if method == "ziwei" and inp.gender not in {"male", "female"}:
        return "전통 계산에 사용할 성별이 지정되지 않아 제외했습니다."
    return None


def _bazi_pillar_count(facts, *, time_known):
    """Count only confirmed pillars available to this reading."""
    pillars = facts.get("eight_char") if isinstance(facts, dict) else None
    if not isinstance(pillars, dict):
        return None
    keys = ("year", "month", "day", "time") if time_known else ("year", "month", "day")
    return sum(is_valid_pillar(pillars.get(key)) for key in keys)


DISPLAY_NAME_MAX = 30


def _reader_name(profile):
    """Optional name for addressing the reader as "OO님". Never required or calculated with.

    Control and format characters (including zero-width and bidi marks) are dropped,
    whitespace is collapsed, a trailing "님" is removed so the copy never prints
    "OO님님", and the result is capped at 30 characters. Anything else -> None.
    The name stays inside the returned report; this module logs nothing.
    """
    raw = profile.get("display_name") if isinstance(profile, dict) else None
    if not isinstance(raw, str):
        return None
    text = "".join(ch for ch in raw if not unicodedata.category(ch).startswith("C"))
    text = " ".join(text.split())
    if text.endswith("님"):
        text = text[:-1].rstrip()
    text = text[:DISPLAY_NAME_MAX].strip()
    return text or None


def _personal_fact(eight_char, *, time_known, time_basis=None):
    pillars, _, _ = confirmed_pillars(eight_char)
    clock = time_basis if isinstance(time_basis, dict) else {}
    uncertain = clock.get("uncertain_pillars", ())
    if not isinstance(uncertain, (list, tuple)):
        uncertain = ("year", "month")
    pillars = {key: value for key, value in pillars.items() if key not in uncertain}
    boundary = clock.get("shichen_boundary")
    if boundary in ("month", "year_month"):
        pillars.pop("month", None)
    if boundary == "year_month":
        pillars.pop("year", None)
    if not time_known:
        pillars.pop("time", None)
    if "day" not in pillars:
        return None

    stem = HEAVENLY_STEMS[pillars["day"][0]]
    symbol = {"목": "나무를", "화": "불을", "토": "흙을", "금": "쇠를", "수": "물을"}[stem["element"]]
    labels = {"year": "년", "month": "월", "day": "일", "time": "시"}
    names = []
    for key, pillar in pillars.items():
        korean = HEAVENLY_STEMS[pillar[0]]["kor"] + EARTHLY_BRANCHES[pillar[1]]["kor"]
        if key == "day":
            korean += f"({pillar})"
        names.append(f"{korean}{labels[key]}")
    first = stem["kor"]
    return f"태어난 때는 {' '.join(names)}이고, 날의 첫 글자 ‘{first}’{_topic_particle(first)} {symbol} 뜻해요."


def build_integrated_report(profile=None, *, include_personal_fact=False):
    """Return all five statuses and an evidence-linked natal report, without persistence."""
    reader_name = _reader_name(profile)
    valid = True
    try:
        clean = _input(profile)
        inp = from_profile(clean)
    except Exception:
        valid, clean, inp = False, {}, None
    # Keep eligibility tied to the validated caller input, even if an adapter
    # returns stale computed facts or mutates its own input object.
    exclusions = {method: _input_exclusion(method, inp) for method in METHODS}
    time_known = bool(inp and inp.has_birth_time)
    try:
        cards = adapt_all(inp, profile=clean, include_qimen_natal=True) if valid else []
    except Exception:
        cards = []
    if not isinstance(cards, (list, tuple)):
        cards = []
    by_method = {c.method: c for c in cards if isinstance(c, OracleMethodCard)
                 and isinstance(c.method, str) and c.method in METHODS}
    findings = _Findings()
    methods = []
    bazi_pillars = None
    personal_fact = None
    for method, label in METHODS.items():
        card = by_method.get(method)
        staged = _Findings()
        try:
            calculated = bool(not exclusions[method] and card and isinstance(card.backend, str)
                              and card.backend == METHOD_BACKENDS[method] and is_calculated_card(card))
        except (TypeError, ValueError, AttributeError, KeyError):
            calculated = False
        if calculated:
            try:
                if method == "bazi":
                    bazi_pillars = _bazi_pillar_count(card.facts, time_known=time_known)
                    _bazi(card.facts, staged, time_known=time_known)
                elif method == "ziwei":
                    _ziwei(card.facts, staged)
                elif method == "qimen":
                    _qimen(card.facts, staged)
                else:
                    _astrology(method, card.facts, staged)
            except (TypeError, ValueError, KeyError, AttributeError):
                # Atomic per-method findings: do not retain a half-extracted chart.
                staged = _Findings()
        used = any(staged.claims.values())
        findings.evidence.update(staged.evidence)
        for theme in THEMES:
            findings.claims[theme].extend(staged.claims[theme])
        status = ("ready" if all(staged.claims.values()) and card.status == "runnable"
                  else "partial" if used else "unavailable")
        reason = "계산된 출생 자료를 해석에 사용했어요."
        if exclusions[method]:
            reason = exclusions[method]
        elif not used:
            reason = "이 체계는 지금 계산하지 못했어요."
            if card and card.calculation_mode == "approximate":
                reason += " 근사 계산이라 통합 해석의 근거에는 넣지 않았어요."
            elif method in {"western", "vedic", "qimen"} and card:
                detail = exclusion_reason(card.blockers)
                if detail:
                    reason += f" {detail}"
        elif status == "partial":
            reason = "계산할 수 있는 출생 자료만 사용했어요. 시각·위치 또는 일부 계산 항목에 제한이 있어요."
        engine_status = card.status if card and isinstance(card.status, str) and card.status in {"runnable", "partial", "blocked"} else "blocked"
        mode = card.calculation_mode if card and isinstance(card.calculation_mode, str) and card.calculation_mode in {"computed", "approximate"} else "unknown"
        backend = card.backend if card and isinstance(card.backend, str) and card.backend == METHOD_BACKENDS[method] else "unavailable"
        calculation_basis = BASIS[method] if used else "해석에 사용하지 않았어요."
        if used and method == "ziwei":
            clock = card.facts.get("time_basis")
            if isinstance(clock, dict) and clock.get("true_solar_time") is True:
                calculation_basis = "iztro 양력→음력 변환과 경도·균시차로 보정한 진태양시 기준이에요."
                if clock.get("historical_dst"):
                    calculation_basis += " 당시 서머타임을 반영했어요."
        if used and method == "bazi":
            clock = card.facts.get("time_basis")
            if isinstance(clock, dict) and clock.get("true_solar_time") is True:
                calculation_basis = "년·월주는 출생 순간의 절기 기준이고, 일·시주는 경도와 균시차로 보정한 진태양시 기준이에요."
            boundary = shichen_boundary_notice(clock)
            if boundary:
                calculation_basis += " " + boundary
            if include_personal_fact:
                personal_fact = _personal_fact(card.facts["eight_char"], time_known=time_known, time_basis=clock)
            if not time_known:
                calculation_basis = "출생지 하루 전체에서 확인된 기둥만 써요. 시주는 제외했어요."
        methods.append({"method": method, "label": label, "status": status, "used_in_reading": used,
                        "engine_status": engine_status, "calculation_mode": mode, "backend": backend,
                        "calculation_basis": calculation_basis,
                        "reason": reason_haeyo(reason), "takeaway": method_takeaway(staged.claims, method=method) if used else ""})
    themes = []
    for theme_id, title in THEMES.items():
        claims = findings.claims[theme_id]
        agreements, differences = _compare(claims)
        themes.append({"id": theme_id, "title": title, "agreements": agreements,
                       "differences": differences, "claims": claims, "reflection": REFLECTIONS[theme_id] if claims else ""})
    used_count = sum(m["used_in_reading"] for m in methods)
    limitations = list(LIMITATIONS)
    limitation_methods = [()] * len(limitations)
    if any(m["used_in_reading"] and m["method"] == "ziwei" for m in methods):
        clock = by_method["ziwei"].facts.get("time_basis")
        if isinstance(clock, dict) and clock.get("true_solar_time") is True:
            note = ("자미두수는 경도와 균시차로 보정한 진태양시 날짜·시각을 iztro 양력→음력 변환에 적용했고, "
                    "보정 후 야자시(밤 11시~자정 전)는 익일 자시로 계산했어요.")
            if clock.get("historical_dst"):
                note += " 당시 서머타임도 반영했어요."
        else:
            note = ("자미두수는 입력한 현지 민간 날짜·시각을 iztro의 양력→음력 변환에 적용했고"
                    "(야자시·밤 11시~자정 전은 익일 자시), 진태양시 보정은 하지 않았어요.")
        if any(evidence_id.startswith("ziwei.borrowed_ming_") for evidence_id in findings.evidence):
            note += (" 자미두수 명궁에 주성이 없는 공궁이라, 기질·관계 풀이에서는 "
                     "맞은편 대궁(천이궁)의 주성을 빌려(대궁 차성) 참고했어요.")
        limitations.append(note)
        limitation_methods.append(("ziwei",))
    if any(m["used_in_reading"] and m["method"] == "qimen" for m in methods):
        limitation_methods.append(("qimen",))
        limitations.append("기문둔갑은 본래 질문 시각으로 보는 경우가 많지만, 이 성향 리포트에서는 출생지 현지 민간시 기준 본명국(拆補·轉盤·寄坤)을 성찰 참고로 함께 읽어요. 진태양시 보정은 적용하지 않았어요.")
    scopes = scopes_for(bazi_pillars, time_known=time_known)

    def story_parts(name):
        chapters = build_chapters(themes, methods, list(findings.evidence.values()), limitations, METHODS,
                                  scopes, limitation_methods, reader_name=name)
        present = {c["id"] for c in chapters if c["group"] == "themes"}
        missing = [t["id"] for t in themes if t["id"] not in present]
        return build_lead(chapters, reader_name=name, missing_themes=missing), chapters

    # The lead, intro and limits can address the reader on their own screen.
    # The shareable story and summary use the anonymous versions.
    plain_lead, plain_chapters = story_parts(None)
    lead, chapters = story_parts(reader_name) if reader_name else (plain_lead, plain_chapters)
    summary = [plain_lead["conclusion"]]
    # Shared interpretations include split systems. Only the chapter knows which
    # systems actually cast a vote, so use its counts in the list view as well.
    by_theme = {c["id"]: c["paragraph_blocks"][0] for c in plain_chapters if c["group"] == "themes"}
    for theme in themes:
        if not theme["claims"] or theme["id"] not in by_theme:
            theme["summary"] = "현재 계산 자료로 이 주제를 해석하지 않아요."
        else:
            core = by_theme[theme["id"]]
            if core["system_count"] == 1:
                theme["summary"] = "현재 한 체계의 근거만 있어 체계 간 공통점은 판단하지 않아요."
            else:
                prefix = f"{core['headline']} · " if core["mode"] == "tie" else ""
                theme["summary"] = prefix + core["basis_line"]
                if len(summary) < 3:
                    # The divided reading already names the chapter.
                    summary.append(theme["summary"] if core["mode"] == "divided" else f"{theme['title']}: {theme['summary']}")
    if len(summary) == 1:
        summary.append("공통 해석을 억지로 만들지 않고, 확인된 관점과 제한사항을 함께 보여 드릴게요.")
    # Change the presentation only. All participating systems still count in each chapter.
    supporting = [m for m in methods if m["used_in_reading"] and m["method"] in SUPPORTING_METHODS]
    primary = [m for m in methods if m not in supporting]
    cross_summary, cross_highlights = build_cross_summary_parts(themes, primary, findings.evidence)
    report = {"ok": used_count > 0, "computed": used_count > 0, "kind": "integrated", "schema_version": 1,
              "rule_version": RULE_VERSION, "scope": "natal", "title": report_title(methods), "used_count": used_count,
              "cross_summary": cross_summary,
              "cross_summary_block": cross_summary_block(cross_summary, primary, cross_highlights),
              "summary": summary, "lead": lead, "chapters": chapters,
              "glossary": glossary_for(bazi_pillars, time_known=time_known),
              "methods": methods, "themes": themes,
              "evidence": list(findings.evidence.values()), "limitations": limitations}
    if supporting:
        text, marks = build_cross_summary_parts(themes, supporting, findings.evidence)
        report["supporting_summary_block"] = dict(cross_summary_block(text, supporting, marks),
                                                   section_title=SUPPORTING_TITLE)
    report["text"] = render_story({**report, "lead": plain_lead, "chapters": plain_chapters})
    if personal_fact:
        report["lead"] = {**lead, "personal_fact": personal_fact}
    return report
