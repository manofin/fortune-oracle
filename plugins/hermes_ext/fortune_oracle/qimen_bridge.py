"""Map a Seoul question-time 拆補 board to the public Qimen result."""

from __future__ import annotations

from datetime import datetime

from . import ephemeris, qimen_chaibu
from .qimen_interpreter import detect_geju
from .qimen_schema import QimenChart, QimenPalace, QimenQuery, QimenResult


def _chart_from_board(board: dict) -> QimenChart:
    pillars = board["four_pillars"]
    palaces = {}
    for number in range(1, 10):
        cell = board["palaces"][str(number)]
        name = cell["trigram"]
        palaces[name] = QimenPalace(
            palace_name=name,
            palace_num=cell["palace_num"],
            sky_stem=cell["heaven_stem"],
            earth_stem=cell["earth_stem"],
            attached_heaven_stem=cell["attached_heaven_stem"],
            attached_earth_stem=cell["attached_earth_stem"],
            door=cell["door"],
            star=cell["star"],
            god=cell["deity"],
        )

    return QimenChart(
        method=board["method"],
        rule_version=board["rule_version"],
        solar_term_source=board["solar_term_source"],
        dun=board["dun"],
        ju=board["ju"],
        yuan=board["yuan"],
        conventions=board["conventions"],
        four_pillars_source=board["four_pillars_source"],
        four_pillars=pillars,
        ganzhi=f"{pillars['year']}年{pillars['month']}月{pillars['day']}日{pillars['hour']}時",
        xun_shou=board["xun_shou"],
        xun_kong="".join(board["void_branches"]),
        void_branches=board["void_branches"],
        void_palaces=board["void_palaces"],
        ju_day=board["ju_day"],
        pai_ju=board["pai_ju"],
        jie_qi=board["jie_qi"],
        zhi_fu_stem=board["xun_yin"],
        zhi_fu_star=board["zhi_fu_star"],
        zhi_fu_palace=board["zhi_fu_palace"],
        zhi_shi_door=board["zhi_shi_door"],
        zhi_shi_palace=board["zhi_shi_palace"],
        tian_yi=board["tian_yi"],
        horse_star={"時馬": board["horse_branch"], "宮": str(board["horse_palace"])},
        palaces=palaces,
        geju=detect_geju(board),
    )


def calculate_qimen(query: QimenQuery) -> QimenResult:
    """Calculate a 拆補 board, or return a bounded input or dependency failure."""
    try:
        error = query.validate()
        if error:
            return QimenResult.error("INVALID_INPUT", error)
        local = datetime(query.year, query.month, query.day, query.hour, query.minute,
                         query.second, query.microsecond, fold=query.fold)
    except (TypeError, ValueError):
        return QimenResult.error("INVALID_INPUT", "질문 시각의 날짜와 시간을 확인해 주세요.")

    for selector in (query.method, query.option, query.pan_style):
        if selector is None:
            continue
        style = str(selector).strip().lower()
        if style in ("置閏", "zhirun", "2"):
            return QimenResult.error("UNSUPPORTED_METHOD", "置閏(2) 판식은 지원하지 않습니다. 拆補(1)를 선택해 주세요.")
        if style not in ("拆補", "chaibu", "1"):
            return QimenResult.error("UNSUPPORTED_METHOD", "지원하는 기문둔갑 판식은 拆補(1)입니다.")

    try:
        board = qimen_chaibu.calculate_qimen_at(local, four_pillars=query.four_pillars)
        return QimenResult(ok=True, chart=_chart_from_board(board), query=query)
    except ephemeris.EphemerisUnavailable as error:
        return QimenResult.error("DEPENDENCY_MISSING", error.public_blocker())
    except ValueError:
        return QimenResult.error("INVALID_INPUT", "질문 시각과 사주 간지를 확인해 주세요.")
    except Exception:
        return QimenResult.error("CALCULATION_ERROR", "기문둔갑 판을 계산하지 못했습니다.")


def bridge_available() -> bool:
    """Check the same offline ephemeris used to resolve the board's solar term."""
    return ephemeris.backend_info()["status"] == "computed"
