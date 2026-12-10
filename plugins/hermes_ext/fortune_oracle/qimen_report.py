"""Build the question-time Qimen report from one Seoul clock reading."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import asdict
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from . import qimen_bridge
from .qimen_chaibu import RULE_VERSION, SCHEMA_VERSION
from .qimen_schema import QimenQuery

KST = ZoneInfo("Asia/Seoul")
BASIS_NOTE = "질문 시각 기준의 전통 기문둔갑(拆補·轉盤) 배치값이며, 출생 성향이나 사건 예측이 아닙니다."


def build_qimen_now_report(
    dt: datetime | None = None, *, now_provider: Callable[[], datetime] | None = None,
    four_pillars: Mapping[str, str] | None = None, pan_style: str = "拆補",
) -> dict:
    """Use the supplied instant or the server clock. A naive datetime is Seoul local time."""
    if dt is None:
        dt = now_provider() if now_provider is not None else datetime.now(KST)
    local = dt.replace(tzinfo=KST) if dt.utcoffset() is None else dt.astimezone(KST)
    # Shichen start on odd hours, including 23:00 to 01:00 across midnight.
    hour_start = local.replace(minute=0, second=0, microsecond=0)
    next_start = hour_start + timedelta(hours=2 if local.hour % 2 else 1)
    report = {
        "schema_version": SCHEMA_VERSION,
        "rule_version": RULE_VERSION,
        "basis_note": BASIS_NOTE,
        "reference_time_kst": local.isoformat(),
        "next_shichen_start_kst": next_start.isoformat(),
    }
    query = QimenQuery(
        year=local.year, month=local.month, day=local.day, hour=local.hour,
        minute=local.minute, second=local.second, microsecond=local.microsecond, fold=local.fold,
        four_pillars=four_pillars, pan_style=pan_style,
    )
    result = qimen_bridge.calculate_qimen(query)
    if not result.ok:
        return {
            **report, "status": result.error_code.lower(),
            "error_code": result.error_code, "reason": result.message,
        }

    chart = result.chart
    return {
        **report,
        "status": "ready",
        "solar_term_source": chart.solar_term_source,
        "conventions": chart.conventions,
        "dun": chart.dun,
        "ju": chart.ju,
        "yuan": chart.yuan,
        "jie_qi": chart.jie_qi,
        "pai_ju": chart.pai_ju,
        "four_pillars_source": chart.four_pillars_source,
        "four_pillars": chart.four_pillars,
        "xun_shou": chart.xun_shou,
        "zhi_fu_star": chart.zhi_fu_star,
        "zhi_fu_palace": chart.zhi_fu_palace,
        "zhi_shi_door": chart.zhi_shi_door,
        "zhi_shi_palace": chart.zhi_shi_palace,
        "horse_branch": chart.horse_star["時馬"],
        "horse_palace": int(chart.horse_star["宮"]),
        "void_branches": chart.void_branches,
        "void_palaces": chart.void_palaces,
        "palaces": {name: asdict(cell) for name, cell in chart.palaces.items()},
        "formations": chart.geju.formations,
    }
