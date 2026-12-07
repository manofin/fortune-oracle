"""Factual placements relative to the confirmed natal day master."""
from .bazi_reference import HEAVENLY_STEMS, get_ten_god
from .bazi_strength_tables import HIDDEN_STEMS
from .natal_pillars import BRANCHES, STEMS, confirmed_pillars

_GROUPS = {
    "비겁": ("비견", "겁재"), "식상": ("식신", "상관"), "재성": ("편재", "정재"),
    "관성": ("편관", "정관"), "인성": ("편인", "정인"),
}
_STEM_IMAGES = dict(zip(STEMS, (
    "큰 나무", "풀·덩굴", "태양", "촛불·등화", "산", "논밭", "쇠·바위", "보석", "강·바다", "비·이슬",
)))
# Adjacent pairs share a name, starting with 甲子 and 乙丑.
_NAYIN_PAIRS = (
    ("海中金", "해중금", "바닷속 쇠"), ("爐中火", "노중화", "화로 안의 불"),
    ("大林木", "대림목", "큰 숲의 나무"), ("路傍土", "노방토", "길가의 흙"),
    ("劍鋒金", "검봉금", "칼날의 쇠"), ("山頭火", "산두화", "산마루의 불"),
    ("澗下水", "간하수", "골짜기의 물"), ("城頭土", "성두토", "성벽 위의 흙"),
    ("白蠟金", "백랍금", "흰 밀랍 같은 쇠"), ("楊柳木", "양류목", "버드나무"),
    ("泉中水", "천중수", "샘물"), ("屋上土", "옥상토", "지붕 위의 흙"),
    ("霹靂火", "벽력화", "벼락불"), ("松柏木", "송백목", "소나무·잣나무"),
    ("長流水", "장류수", "길게 흐르는 물"), ("沙中金", "사중금", "모래 속 쇠"),
    ("山下火", "산하화", "산 아래의 불"), ("平地木", "평지목", "평지의 나무"),
    ("壁上土", "벽상토", "벽면의 흙"), ("金箔金", "금박금", "얇은 금박"),
    ("覆燈火", "복등화", "등잔불"), ("天河水", "천하수", "은하의 물"),
    ("大驛土", "대역토", "큰 역참의 흙"), ("釵釧金", "차천금", "비녀와 팔찌의 쇠"),
    ("桑柘木", "상자목", "뽕나무·꾸지뽕나무"), ("大溪水", "대계수", "큰 시냇물"),
    ("沙中土", "사중토", "모래 속 흙"), ("天上火", "천상화", "하늘의 불"),
    ("石榴木", "석류목", "석류나무"), ("大海水", "대해수", "큰 바닷물"),
)
_NAYIN = {STEMS[i % 10] + BRANCHES[i % 12]: _NAYIN_PAIRS[i // 2] for i in range(60)}
_STAGES = (
    ("장생", "長生"), ("목욕", "沐浴"), ("관대", "冠帶"), ("건록", "建祿"),
    ("제왕", "帝旺"), ("쇠", "衰"), ("병", "病"), ("사", "死"),
    ("묘", "墓"), ("절", "絶"), ("태", "胎"), ("양", "養"),
)
# 火土同宮: 戊 follows 丙 and 己 follows 丁. Yin stems run backwards.
_BIRTH_BRANCH = dict(zip(STEMS, "亥午寅酉寅酉巳子申卯"))


def build_natal_profile(eight_char):
    pillars, _, _ = confirmed_pillars(eight_char)
    if "day" not in pillars:
        return None
    day = pillars["day"]
    master = day[0]
    stem_info = HEAVENLY_STEMS[master]
    direction = 1 if stem_info["polarity"] == "양" else -1
    start = BRANCHES.index(_BIRTH_BRANCH[master])
    counts = {god: 0 for group in _GROUPS.values() for god in group}
    placements = {}
    for position, (stem, branch) in pillars.items():
        main_qi = HIDDEN_STEMS[branch][0]
        branch_god = get_ten_god(master, main_qi)["name"]
        counts[branch_god] += 1
        stem_god = "일간"
        if position != "day":
            stem_god = get_ten_god(master, stem)["name"]
            counts[stem_god] += 1
        stage, hanja = _STAGES[((BRANCHES.index(branch) - start) * direction) % 12]
        placements[position] = {
            "stem_ten_god": stem_god, "branch_main_qi": main_qi, "branch_ten_god": branch_god,
            "stage": {"name": stage, "hanja": hanja},
        }
    hanja, name, image = _NAYIN[day]
    return {
        "pillars": placements,
        "ten_god_counts": counts,
        "group_counts": {group: sum(counts[g] for g in gods) for group, gods in _GROUPS.items()},
        "day_master": {"stem": master, "name": stem_info["kor"] + stem_info["element"],
                       "element": stem_info["element"], "image": _STEM_IMAGES[master]},
        "day_pillar_nayin": {"name": name, "hanja": hanja, "element": name[-1], "image": image},
    }
