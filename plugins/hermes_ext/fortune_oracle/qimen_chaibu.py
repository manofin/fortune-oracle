"""Question-time 時家奇門, calculated by the 拆補 method on a rotating 轉盤.

The conventions below are frozen for qimen-chaibu-v1. A future rule version
may choose different conventions. The caller supplies the four pillars and
the current solar term to the deterministic board calculation.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime, timezone, tzinfo
from types import MappingProxyType
from zoneinfo import ZoneInfo

from .solar_terms import SolarTermInstant, current_solar_term

SCHEMA_VERSION = 1
RULE_VERSION = "qimen-chaibu-v1"

_STEMS = "甲乙丙丁戊己庚辛壬癸"
_BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
_GANZHI = tuple(_STEMS[i % 10] + _BRANCHES[i % 12] for i in range(60))
_EARTH_STEMS = "戊己庚辛壬癸丁丙乙"
_RING = (1, 8, 3, 4, 9, 2, 7, 6)
_TRIGRAMS = "　坎坤震巽中乾兌艮離"
_HOME_STARS = (None, "天蓬", "天芮", "天沖", "天輔", "天禽", "天心", "天柱", "天任", "天英")
_HOME_DOORS = (None, "休門", "死門", "傷門", "杜門", None, "開門", "驚門", "生門", "景門")
_DEITIES = ("值符", "騰蛇", "太陰", "六合", "白虎", "玄武", "九地", "九天")
_BRANCH_PALACES = (1, 8, 8, 3, 4, 4, 9, 2, 2, 7, 6, 6)

# Signed upper-yuan ju. The middle/lower yuan move three more steps against
# the dun direction each time, wrapping in the nine-palace sequence.
_UPPER_JU = MappingProxyType({
    "冬至": 1, "小寒": 2, "大寒": 3, "立春": 8, "雨水": 9, "驚蟄": 1,
    "春分": 3, "清明": 4, "穀雨": 5, "立夏": 4, "小滿": 5, "芒種": 6,
    "夏至": -9, "小暑": -8, "大暑": -7, "立秋": -2, "處暑": -1, "白露": -9,
    "秋分": -7, "寒露": -6, "霜降": -5, "立冬": -6, "小雪": -5, "大雪": -4,
})


def _host(palace: int) -> int:
    """The center's rotating layers lodge with the Kun palace."""
    return 2 if palace == 5 else palace


def _earth_plate(ju: int, direction: int) -> dict[int, str]:
    return {
        (ju - 1 + direction * step) % 9 + 1: stem
        for step, stem in enumerate(_EARTH_STEMS)
    }


def _rotating_palaces(earth, chief_home, star_palace, door_palace, direction):
    # Read each layer's home position by unwinding its rotation. Stems and
    # stars rotate together; the doors rotate to a separate duty position.
    home_index = _RING.index(_host(chief_home))
    star_index = _RING.index(star_palace)
    door_index = _RING.index(door_palace)
    palaces = {}
    for number in range(1, 10):
        palace = {
            "palace_num": number, "trigram": _TRIGRAMS[number],
            "earth_stem": earth[number], "heaven_stem": None,
            "attached_earth_stem": earth[5] if number == 2 else None,
            "attached_heaven_stem": None, "door": None, "star": None, "deity": None,
        }
        if number != 5:
            index = _RING.index(number)
            star_home = _RING[(index - star_index + home_index) % 8]
            door_home = _RING[(index - door_index + home_index) % 8]
            palace.update({
                "heaven_stem": earth[star_home],
                "attached_heaven_stem": earth[5] if star_home == 2 else None,
                "star": _HOME_STARS[star_home], "door": _HOME_DOORS[door_home],
                "deity": _DEITIES[((index - star_index) * direction) % 8],
            })
        palaces[str(number)] = palace
    return palaces


def calculate_qimen_board(
    *, jie_qi: str, year_pillar: str, month_pillar: str, day_pillar: str,
    hour_pillar: str, solar_term_source: str = "provided",
) -> dict:
    """Calculate a board from a Traditional Chinese term and four Ganzhi.

    Palace keys are the JSON strings "1" through "9". A null layer is empty.
    Center 5 retains its earth stem. Kun 2 hosts that stem on the earth plate,
    and the moving 天芮 carries it on the heaven plate along with 天禽.
    """
    if jie_qi not in _UPPER_JU:
        raise ValueError(f"Unknown solar term: {jie_qi!r}")
    four_pillars = {
        "year": year_pillar, "month": month_pillar,
        "day": day_pillar, "hour": hour_pillar,
    }
    for name, pillar in four_pillars.items():
        if pillar not in _GANZHI:
            raise ValueError(f"Invalid {name} pillar: {pillar!r}")

    day = _GANZHI.index(day_pillar)
    # A 符頭 starts each five-day group, beginning with 甲子 in the upper yuan.
    yuan_index = day // 5 % 3
    yuan = ("上元", "中元", "下元")[yuan_index]
    upper = _UPPER_JU[jie_qi]
    direction = 1 if upper > 0 else -1
    ju = (abs(upper) - 1 - 3 * direction * yuan_index) % 9 + 1
    earth = _earth_plate(ju, direction)
    stem_palace = {stem: palace for palace, stem in earth.items()}

    hour = _GANZHI.index(hour_pillar)
    xun, hour_in_xun = divmod(hour, 10)
    xun_shou = _GANZHI[10 * xun]
    xun_yin = _EARTH_STEMS[xun]
    chief_home = stem_palace[xun_yin]
    # 六甲 is hidden under its 六儀 on the earth plate. The duty star follows
    # the hour stem, while the duty door counts the hours from the xun head.
    star_landing = stem_palace[xun_yin if hour_in_xun == 0 else hour_pillar[0]]
    star_palace = _host(star_landing)
    door_palace = _host((chief_home - 1 + direction * hour_in_xun) % 9 + 1)
    palaces = _rotating_palaces(earth, chief_home, star_palace, door_palace, direction)

    branch_index = _BRANCHES.index(hour_pillar[1])
    horse = "寅亥申巳"[branch_index % 4]
    void_start = (10 * xun + 10) % 12
    void_branches = list(_BRANCHES[void_start:void_start + 2])
    day_group = day % 5
    traditional_dun = "陽遁" if direction == 1 else "陰遁"
    return {
        "rule_version": RULE_VERSION, "schema_version": SCHEMA_VERSION,
        "conventions": {
            "chart_type": "時家奇門（問事時刻）", "method": "拆補", "plate": "轉盤",
            "center": "寄坤", "deities": list(_DEITIES), "horse": "時支", "void": "時旬",
        },
        "method": "拆補", "solar_term_source": solar_term_source,
        "four_pillars_source": "provided",
        "dun": "阳遁" if direction == 1 else "阴遁", "ju": ju, "yuan": yuan,
        "jie_qi": jie_qi, "pai_ju": f"{traditional_dun}{'一二三四五六七八九'[ju - 1]}局{yuan}",
        "ju_day": f"{_STEMS[day_group]}{_STEMS[day_group + 5]}日",
        "four_pillars": four_pillars, "xun_shou": xun_shou, "xun_yin": xun_yin,
        "zhi_fu_star": _HOME_STARS[chief_home], "zhi_fu_palace": star_palace,
        "zhi_shi_door": _HOME_DOORS[_host(chief_home)], "zhi_shi_palace": door_palace,
        "tian_yi": _HOME_STARS[star_landing], "palaces": palaces,
        "horse_branch": horse, "horse_palace": _BRANCH_PALACES[_BRANCHES.index(horse)],
        "void_branches": void_branches,
        "void_palaces": sorted({_BRANCH_PALACES[_BRANCHES.index(b)] for b in void_branches}),
    }


def _civil_pillars(local: datetime, event: SolarTermInstant) -> dict[str, str]:
    """Use the solar year/month and the Bazi bridge's civil day/hour convention."""
    # 寅 month opens at 315° (立春). Each subsequent 節 opens the next month.
    longitude = event.term.longitude
    month_offset = ((longitude - 315) % 360) // 30
    solar_year = event.instant.year
    if longitude in (285, 300):  # 小寒 and 大寒 still belong to the previous solar year.
        solar_year -= 1
    year_index = (solar_year - 1984) % 60  # 1984 立春 began a 甲子 year.
    month_stem = ((year_index % 5 + 1) * 2 + month_offset) % 10
    month_branch = (2 + month_offset) % 12

    day_index = (local.date() - date(2000, 1, 7)).days % 60  # Gregorian 甲子 day
    hour_branch = ((local.hour + 1) // 2) % 12
    # At 23:xx LunarTime already bases the 子 hour on the following civil day.
    hour_day = day_index + int(local.hour == 23)
    hour_stem = (2 * hour_day + hour_branch) % 10
    return {
        "year": _GANZHI[year_index],
        "month": _STEMS[month_stem] + _BRANCHES[month_branch],
        "day": _GANZHI[day_index],
        "hour": _STEMS[hour_stem] + _BRANCHES[hour_branch],
    }


def calculate_qimen_at(
    dt: datetime, *, four_pillars: Mapping[str, str] | None = None,
    tz: str | tzinfo = "Asia/Seoul",
) -> dict:
    """Resolve the question instant with DE440s and return a rotating board.

    tz is the civil clock for local day/hour pillars. A naive dt is read in
    that zone (fold selects the occurrence of a repeated hour). An aware dt
    denotes an instant and is converted to tz. Missing local times raise ValueError.

    Supply year/month/day/hour Ganzhi to preserve the caller's exact Bazi
    rules. The optional fallback starts the year at 立春 and each month at
    its 節, changes the day at local midnight, and starts the new 子 hour
    stem at 23:00. Its late-Zi choice is recorded as local-civil provenance.
    """
    if not isinstance(dt, datetime):
        raise TypeError("dt must be a datetime")
    zone = ZoneInfo(tz) if isinstance(tz, str) else tz
    if not isinstance(zone, tzinfo):
        raise TypeError("tz must be an IANA timezone name or tzinfo")
    if four_pillars is not None and (
        not isinstance(four_pillars, Mapping)
        or set(four_pillars) != {"year", "month", "day", "hour"}
    ):
        raise ValueError("four_pillars must contain year, month, day and hour")

    if dt.utcoffset() is None:
        local = dt.replace(tzinfo=zone)
        if local.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) != dt:
            raise ValueError("dt falls in a gap in the local civil clock")
    else:
        local = dt.astimezone(timezone.utc).astimezone(zone)
    event = current_solar_term(local)
    pillars = _civil_pillars(local, event) if four_pillars is None else four_pillars
    board = calculate_qimen_board(
        jie_qi=event.term.hanja, year_pillar=pillars["year"], month_pillar=pillars["month"],
        day_pillar=pillars["day"], hour_pillar=pillars["hour"], solar_term_source="skyfield-de440s",
    )
    if four_pillars is None:
        board["four_pillars_source"] = "local-civil"
    return board


# 《遁甲演義》卷二, 五不遇時. Indexed by day stem, each entry is a full hour pillar.
_WUBUYUSHI_HOURS = ("庚午", "辛巳", "壬辰", "癸卯", "甲寅", "乙丑", "丙子", "丁酉", "戊申", "己未")

# Indexed by receiving palace. The door's element controls the palace's element.
_MENPO_DOORS = (
    (),
    ("生門", "死門"),  # 1 坎, earth over water
    ("傷門", "杜門"),  # 2 坤, wood over earth
    ("開門", "驚門"),  # 3 震, metal over wood
    ("開門", "驚門"),  # 4 巽, metal over wood
    (),              # 5 hosts no door
    ("景門",),       # 6 乾, fire over metal
    ("景門",),       # 7 兌, fire over metal
    ("傷門", "杜門"),  # 8 艮, wood over earth
    ("休門",),       # 9 離, water over fire
)


def _wheel_alignment(palaces, *, opposite):
    stems = stars = doors = True
    for num in _RING:
        home = 10 - num if opposite else num
        cell = palaces[str(num)]
        origin = palaces[str(home)]
        stems = stems and (
            cell["heaven_stem"] == origin["earth_stem"]
            and cell["attached_heaven_stem"] == origin["attached_earth_stem"]
        )
        stars = stars and cell["star"] == _HOME_STARS[home]
        doors = doors and cell["door"] == _HOME_DOORS[home]
    present = stems and stars and doors
    return {
        "present": present, "stems": stems, "stars": stars, "doors": doors,
        "palaces": sorted(_RING) if present else [],
    }


def _palace_formation(numbers, description):
    return {"present": bool(numbers), "palaces": numbers, "description": description}


def detect_qimen_formations(board: dict) -> dict:
    """Evaluate the seven v1 formations on a board from calculate_qimen_board.

    Fuyin and fanyin record full alignments of the stem, star and door wheels
    separately. Their `present` flag means all three wheels align with their
    homes or opposites respectively. The hosted center stem moves with 天芮.
    青龍 and 飛鳥 use primary stems as in the golden witnesses. 三奇得使
    counts either heavenly stem physically sharing the duty door's palace.
    Palace IDs are sorted Luo Shu numbers. Wubuyushi is a time-only rule.
    """
    palaces = board["palaces"]
    ring = [(num, palaces[str(num)]) for num in sorted(_RING)]
    fuyin = _wheel_alignment(palaces, opposite=False)
    fanyin = _wheel_alignment(palaces, opposite=True)
    fuyin["description"] = "간과 별과 문이 제자리로 돌아오는 배치예요. 익숙한 일 중 어떤 것을 지금처럼 이어 가고 싶나요?"
    fanyin["description"] = "간과 별과 문이 본래 자리의 맞은편에 놓이는 배치예요. 지금의 선택을 다른 쪽에서 보면 무엇이 보일까요?"

    dragon = [n for n, p in ring if p["heaven_stem"] == "戊" and p["earth_stem"] == "丙"]
    bird = [n for n, p in ring if p["heaven_stem"] == "丙" and p["earth_stem"] == "戊"]
    menpo = [n for n, p in ring if p["door"] in _MENPO_DOORS[n]]
    duty_num = board["zhi_shi_palace"]
    duty = palaces[str(duty_num)]
    duty_stems = (duty["heaven_stem"], duty["attached_heaven_stem"])
    sanqi = duty["door"] == board["zhi_shi_door"] and any(stem in ("乙", "丙", "丁") for stem in duty_stems)
    pillars = board["four_pillars"]
    day_stem = pillars["day"][0]
    hour = pillars["hour"]
    return {
        "fuyin": fuyin,
        "fanyin": fanyin,
        "qinglong_fanshou": _palace_formation(
            dragon, "천반의 무와 지반의 병이 만나요. 전에 시도했던 일에서 다시 써 볼 만한 방법이 있나요?",
        ),
        "feiniao_diexue": _palace_formation(
            bird, "천반의 병과 지반의 무가 만나요. 떠올린 생각을 작게 시험해 볼 자리는 어디일까요?",
        ),
        "sanqi_deshi": _palace_formation(
            [duty_num] if sanqi else [],
            "을·병·정 가운데 하나가 직사문과 같은 궁에 놓여요. 지금 맡은 일에 어떤 재주를 보탤 수 있을까요?",
        ),
        "wubuyushi": {
            "present": hour == _WUBUYUSHI_HOURS[_STEMS.index(day_stem)],
            "palaces": [], "day_stem": day_stem, "hour_pillar": hour,
            "description": "일간과 시주의 천간을 나란히 살피는 배치예요. 오늘 세운 계획과 지금 할 수 있는 일을 나란히 놓아 보세요.",
        },
        "menpo": _palace_formation(
            menpo, "문의 오행이 그 문이 놓인 궁의 오행을 극하는 배치예요. 지금 쓰는 방법이 상황에 맞는지 살펴보세요.",
        ),
    }
