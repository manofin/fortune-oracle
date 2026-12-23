"""삼합파(三合派) 격국, iztro v2.5.8 전서(全書) 생년 사화표 기준.

비성사화(飛星)·중주파 변형은 구현하지 않는다. 명궁 삼방사정은 명궁·재백궁·
관록궁·천이궁 본래의 별자리로 본다. 대궁 차성, 대한·세운 사화는 쓰지 않는다.
군신경회는 좌보·우필 한 쌍 또는 천괴·천월 한 쌍을, 화탐·령탐은 동궁과 회조를
인정한다. 격국의 명칭은 별 배치를 설명하며 생활 성찰의 참고 자료로 삼는다.
"""

from collections import defaultdict
from typing import NamedTuple


SCHEMA_VERSION = 1
RULE_VERSION = "ziwei-formations-v2"

_MING_TRIAD = ("ming", "wealth", "career", "travel")
_PALACE_IDS = frozenset((*_MING_TRIAD, "brothers", "spouse", "children", "health",
                         "friends", "property", "fortune", "parents"))
STAR_KOREAN = {
    "紫微": "자미",
    "天機": "천기",
    "太陽": "태양",
    "武曲": "무곡",
    "天同": "천동",
    "廉貞": "염정",
    "天府": "천부",
    "太陰": "태음",
    "貪狼": "탐랑",
    "巨門": "거문",
    "天相": "천상",
    "天梁": "천량",
    "七殺": "칠살",
    "破軍": "파군",
}
_MAIN_STAR_NAMES = frozenset(STAR_KOREAN.values())
AUX_STAR_NAMES = frozenset(("좌보", "우필", "천괴", "천월", "문창", "문곡", "녹존",
                            "천마", "화성", "영성", "경양", "타라", "지공", "지겁"))
_STAR_NAMES = _MAIN_STAR_NAMES | AUX_STAR_NAMES
_BRIGHT = {"廟", "旺"}
_BRIGHTNESS_GRADES = _BRIGHT | {"得", "利", "平", "不", "陷"}
_LU = "생년 화록"


class _Rule(NamedTuple):
    id: str
    label: str
    hanja: str
    description: str
    reflection: str
    # Each alternative is a conjunction of observed placements.
    alternatives: tuple = ()
    same_palace: bool = False


_BODY = _Rule("ming_body_same", "신명동궁", "身命同宮",
              "명궁과 신궁이 한자리에 놓이는 배치를 가리킵니다.",
              "내가 중요하게 여기는 기준을 오늘의 행동에 어떻게 담았는지 돌아보세요.")
_EMPTY = _Rule("ming_empty", "명무정요", "命無正曜",
               "명궁에 주성이 없는 배치를 가리킵니다.",
               "최근 선택을 떠올리고 그때 스스로 세운 기준을 한 줄로 적어 보세요.")
_MULTI_RULES = (
    _Rule("form_zuogui_xianggui", "좌귀향귀", "坐貴向貴",
          "명궁과 천이궁에 천괴와 천월이 하나씩 놓입니다.",
          "도움을 청하고 싶은 일과 내가 도울 수 있는 일은 무엇인가요?",
          (("ming 천괴", "travel 천월"), ("ming 천월", "travel 천괴"))),
    _Rule("form_quanlu_xunfeng", "권록순봉", "權祿巡逢",
          "명궁 삼방사정에 생년 화권과 화록이 함께 놓입니다.",
          "맡은 역할에 맞게 시간을 어떻게 배분하고 싶나요?",
          (("생년 화권", _LU),)),
    _Rule("form_luma_jiaochi", "록마교치", "祿馬交馳",
          "명궁 삼방사정에 천마와 녹존 또는 생년 화록이 함께 놓입니다.",
          "이동이나 변화에 대비해 어떤 여유를 두고 싶나요?",
          (("천마", "녹존"), ("천마", _LU))),
    _Rule("form_zifu", "자부동궁·자부조원", "紫府同宮·紫府朝垣",
          "명궁 삼방사정에서 자미와 천부가 한 궁에 놓이거나 서로 다른 궁에서 만나는 배치입니다.",
          "함께하는 일에서 방향을 정하는 역할과 자원을 챙기는 역할을 어떻게 나누고 싶나요?",
          (("자미", "천부"),)),
    _Rule("form_jiyuetongliang", "기월동량", "機月同梁",
          "명궁 삼방사정에 천기·태음·천동·천량이 모이는 배치입니다.",
          "계획을 고쳐 본 경험을 떠올리고, 당시 도움이 된 사람이나 습관을 적어 보세요.",
          (("천기", "태음", "천동", "천량"),)),
    _Rule("form_shapalang", "살파랑", "殺破狼",
          "명궁 삼방사정에서 칠살·파군·탐랑을 함께 보는 배치입니다.",
          "새로 시도하고 싶은 일 하나를 고르고 부담 없이 해볼 첫 단계를 정해 보세요.",
          (("칠살", "파군", "탐랑"),)),
    _Rule("form_riyue_bingming", "해와 달이 함께 밝은 배치", "日月並明",
          "명궁 삼방사정에 있는 태양과 태음의 밝기가 각각 묘 또는 왕인 배치입니다.",
          "다른 사람과 생각을 나누는 시간과 혼자 정리하는 시간을 어떻게 배분하고 싶나요?",
          (("태양 묘왕", "태음 묘왕"),)),
    _Rule("form_juri", "거일동궁", "巨日同宮",
          "명궁 삼방사정의 한 궁에 거문과 태양이 나란히 놓이는 배치입니다.",
          "최근 대화에서 떠올랐던 질문을 상대가 이해하기 쉬운 말로 적어 보세요.",
          (("거문", "태양"),), same_palace=True),
    _Rule("form_yangliang_changlu", "양량창록", "陽梁昌祿",
          "명궁 삼방사정에 태양·천량·문창이 있고 녹존이나 생년 화록이 함께 놓이는 배치입니다.",
          "배운 것을 다른 사람에게 설명해 본 경험에서 다시 활용할 만한 방법을 찾아보세요.",
          (("태양", "천량", "문창", "녹존"), ("태양", "천량", "문창", _LU))),
    _Rule("form_fuxiang_chaoyuan", "부상조원", "府相朝垣",
          "명궁 삼방사정에서 천부와 천상을 함께 보는 배치입니다.",
          "여럿이 함께 쓰는 시간이나 물건에 대해 어떤 약속을 세우면 좋을까요?",
          (("천부", "천상"),)),
    _Rule("form_junchen_qinghui", "군신경회", "君臣慶會",
          "명궁 삼방사정에서 자미가 좌보·우필이나 천괴·천월 한 쌍과 만나는 배치입니다.",
          "함께 일할 때 누구의 어떤 도움이 있었는지 떠올리고 내 몫도 적어 보세요.",
          (("자미", "좌보", "우필"), ("자미", "천괴", "천월"))),
    _Rule("form_huatan_lingtan", "화탐·령탐", "火貪·鈴貪",
          "명궁 삼방사정에서 탐랑이 화성이나 영성과 같은 궁 또는 서로 다른 궁에 놓이는 배치입니다.",
          "갑자기 관심이 생긴 일 하나를 떠올리고, 시간을 얼마나 써볼지 정해 보세요.",
          (("탐랑", "화성"), ("탐랑", "영성"))),
    _Rule("form_shuanglu", "쌍록교치", "雙祿交馳",
          "명궁 삼방사정에 녹존과 생년 화록을 지닌 별이 함께 놓이는 배치입니다.",
          "지금 쓸 수 있는 시간과 자원 가운데 먼저 어디에 여유를 두고 싶은지 적어 보세요.",
          (("녹존", _LU),)),
)


def _row(rule, scope, evidence, complete):
    labels = dict(ming="명궁", travel="천이궁", wealth="재백궁", career="관록궁")
    required = []
    if evidence:
        if scope == "ming_only":
            required = [rule.description]
        else:
            required = [" ".join(filter(None, (labels[e["palace_id"]], e["star"],
                        "생년 " + e["sihua"] if "sihua" in e else "",
                        "묘왕" if "brightness" in e else ""))) for e in evidence]
    return {
        "conditions": dict(required=required, bonus=[], tensions=[]),
        "grade_hint": "clear" if evidence else None,
        "source": "《자미두수전서》 삼합 격국 규칙",
        "id": rule.id, "label": rule.label, "hanja": rule.hanja, "scope": scope,
        "status": "detected" if evidence else "not_detected" if complete else "insufficient_input",
        "evidence": evidence, "description": rule.description, "reflection": rule.reflection,
    }


def _known_name(value, names):
    return isinstance(value, str) and value in names


def _valid_aux_list(value):
    return isinstance(value, list) and all(_known_name(name, AUX_STAR_NAMES) for name in value)


def _palace_index(palaces):
    """A duplicate ID cannot establish a unique placement."""
    index = {}
    if not isinstance(palaces, (list, tuple)):
        return index
    for palace in palaces:
        if isinstance(palace, dict) and _known_name(palace.get("id"), _PALACE_IDS):
            palace_id = palace["id"]
            index[palace_id] = None if palace_id in index else palace
    return index


def _main_stars(palace):
    stars = palace.get("main_stars") if palace else None
    if isinstance(stars, list) and all(
        isinstance(star, dict) and _known_name(star.get("korean"), _MAIN_STAR_NAMES)
        for star in stars
    ):
        return stars
    return None


def _placements(triad):
    """Index observed facts. Keep absent measurements distinct from a known miss."""
    facts = defaultdict(list)
    unknown = set()
    for palace in triad:
        palace_id = palace["id"]
        # An empty string means the report found birth-year Lu elsewhere.
        # An absent value means the natal table was unavailable.
        natal_lu = palace.get("natal_lu_star")
        found_lu = False
        for star in palace["main_stars"]:
            name = star["korean"]
            entry = {"palace_id": palace_id, "star": name}
            facts[name].append(entry)
            if star.get("sihua") == "화록" or name == natal_lu:
                facts[_LU].append({**entry, "sihua": "화록"})
                found_lu = True
            if star.get("sihua") == "화권":
                facts["생년 화권"].append({**entry, "sihua": "화권"})
            elif "sihua" not in star:
                unknown.add("생년 화권")
            if name in ("태양", "태음"):
                grade = star.get("brightness")
                bright_key = name + " 묘왕"
                if _known_name(grade, _BRIGHT):
                    facts[bright_key].append({**entry, "brightness": grade})
                elif not _known_name(grade, _BRIGHTNESS_GRADES):
                    unknown.add(bright_key)

        aux = palace.get("aux_stars")
        if _valid_aux_list(aux):
            for name in aux:
                facts[name].append({"palace_id": palace_id, "star": name})
                facts[palace_id + " " + name].append(facts[name][-1])
            unlocated = palace.get("unknown_aux_stars", [])
            if not _valid_aux_list(unlocated):
                unlocated = AUX_STAR_NAMES
        else:
            unlocated = AUX_STAR_NAMES
        unknown.update(unlocated)
        for name in ("천괴", "천월"):
            if name in unlocated:
                unknown.add(palace_id + " " + name)
        if not found_lu and natal_lu != "":
            unknown.add(_LU)
    return facts, unknown


def _modifiers(cards):
    bonus, tensions = [], []
    harsh = []
    for card in cards:
        aux = card.get("aux_stars")
        local = []
        if _valid_aux_list(aux):
            for name in aux:
                if name in ("경양", "타라", "화성", "영성", "지공", "지겁"):
                    local.append(name)
                else:
                    bonus.append(name)
        if local:
            harsh.append("·".join(local))
        if local and (card["id"] == "ming" or len(local) > 1 or card.get("main_stars")):
            tensions.append("·".join(local) + " 동궁")
        for star in _main_stars(card) or []:
            name = star["korean"]
            if _known_name(star.get("brightness"), _BRIGHT):
                bonus.append(name + " 묘왕")
            elif star.get("brightness") == "陷":
                tensions.append(name + " 함지")
            change = star.get("sihua")
            if change in ("화록", "화권", "화과", "화기"):
                (tensions if change == "화기" else bonus).append(name + " 생년 " + change)
    if len(harsh) > 1 and len(cards) > 1:
        tensions.append("·".join(harsh) + " 회조")
    return bonus, tensions


def _match(rule, facts, unknown):
    evidence = {}
    possible = False
    for group in rule.alternatives:
        missing = [key for key in group if not facts[key]]
        if missing:
            # A known absent requirement rules out this entire alternative.
            possible |= all(key in unknown for key in missing)
            continue
        entries = [entry for key in group for entry in facts[key]]
        if rule.same_palace:
            common = set.intersection(*({e["palace_id"] for e in facts[key]} for key in group))
            entries = [entry for entry in entries if entry["palace_id"] in common]
        for entry in entries:
            # A transformed star can also satisfy a named-star requirement.
            key = (_MING_TRIAD.index(entry["palace_id"]), entry["star"])
            evidence.setdefault(key, {}).update(entry)
    return _row(rule, "multi_palace", [evidence[k] for k in sorted(evidence)], not possible)


def evaluate_ziwei_formations(palaces, *, body_palace_id=None, soul_star=None, body_star=None):
    """Evaluate normalized report palaces. The result belongs to the full report.

    Ming markers use only Ming and the supplied identity of the body palace.
    Multi-palace rules require four distinct cards with confirmed main-star
    lists, including explicitly empty lists. Only observed placements count.
    A partial auxiliary map lists observed local stars in aux_stars and names
    with unavailable locations in unknown_aux_stars. Missing data leaves a still-possible
    rule unresolved. Soul/body stars are Korean labels, independent of location.
    """
    index = _palace_index(palaces)
    ming = index.get("ming")
    ming_stars = _main_stars(ming)
    body_known = ming is not None and _known_name(body_palace_id, _PALACE_IDS)
    rules = [
        _row(_BODY, "ming_only", [{"palace_id": "ming"}] if body_known and body_palace_id == "ming" else [],
             body_known),
        _row(_EMPTY, "ming_only", [{"palace_id": "ming"}] if ming_stars == [] else [],
             ming_stars is not None),
    ]
    available = [pid for pid in _MING_TRIAD if _main_stars(index.get(pid)) is not None]
    missing = [pid for pid in _MING_TRIAD if pid not in available]
    if not missing:
        facts, unknown = _placements([index[pid] for pid in _MING_TRIAD])
        rules.extend(_match(rule, facts, unknown) for rule in _MULTI_RULES)
    else:
        rules.extend(_row(rule, "multi_palace", [], False) for rule in _MULTI_RULES)
    for row in rules:
        if row["evidence"]:
            cards = [ming] if row["scope"] == "ming_only" else [index[k] for k in _MING_TRIAD]
            bonus, tensions = _modifiers(cards)
            row["conditions"].update(bonus=bonus, tensions=tensions)
            row["grade_hint"] = "tempered" if tensions else "reinforced" if bonus else "clear"
    return {
        "schema_version": SCHEMA_VERSION, "rule_version": RULE_VERSION,
        "coverage": {"expected_palace_ids": list(_MING_TRIAD), "available_palace_ids": available,
                     "missing_palace_ids": missing, "complete": not missing},
        "soul_star": soul_star if _known_name(soul_star, _STAR_NAMES) else None,
        "body_star": body_star if _known_name(body_star, _STAR_NAMES) else None,
        "rules": rules,
    }
