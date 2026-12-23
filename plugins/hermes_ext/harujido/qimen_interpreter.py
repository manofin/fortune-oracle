#!/usr/bin/env python3
"""Format question-time Qimen charts and their formations in Korean."""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from .birth_clock import resolve_wall_time
from .qimen_chaibu import RULE_VERSION, detect_qimen_formations
from .qimen_schema import (
    EIGHT_PALACES,
    PALACE_GRID,
    QIMEN_DISCLAIMER,
    QimenChart,
    QimenGeju,
    QimenPalace,
    QimenQuery,
    QimenResult,
)

# sanitize 금지 패턴 (raw repr/traceback/내부 구조 노출 방지)
_SANITIZE_PATTERNS = [
    re.compile(r"QimenChart\("),
    re.compile(r"QimenResult\("),
    re.compile(r"QimenPalace\("),
    re.compile(r"QimenQuery\("),
    re.compile(r"dataclass"),
    re.compile(r"default_factory"),
    re.compile(r"traceback", re.IGNORECASE),
    re.compile(r'File\s+\"[^\"]+\.py\", line \d+'),
    re.compile(r"^\s*<[^>]+>$", re.MULTILINE),
]

# 궁위 한글 매핑
PALACE_KR: dict = {
    "巽": "손(동남)",
    "離": "이(남)",
    "坤": "곤(서남)",
    "震": "진(동)",
    "中": "중(중앙)",
    "兌": "태(서)",
    "艮": "간(북동)",
    "坎": "감(북)",
    "乾": "건(서북)",
}

# 8문 한글 매핑
DOOR_KR: dict = {
    "開": "개문",
    "休": "휴문",
    "生": "생문",
    "傷": "상문",
    "杜": "두문",
    "景": "경문(景)",
    "死": "사문",
    "驚": "경문(驚)",
}

# 9성 한글 매핑 (일관된 '성' 표기)
STAR_KR: dict = {
    "蓬": "천봉성",
    "芮": "천예성",
    "沖": "천충성",
    "輔": "천보성",
    "禽": "천금성",
    "心": "천심성",
    "柱": "천주성",
    "任": "천임성",
    "英": "천영성",
}

# 신의 한글 이름 (기존 한 글자 표기도 지원).
GOD_KR: dict = {
    "符": "직부",
    "蛇": "등사",
    "陰": "태음",
    "合": "육합",
    "勾": "구진",
    "雀": "백작",
    "虎": "백호",
    "玄": "현무",
    "天": "구천",
    "地": "구지",
}

_DEITY_ABBREVIATIONS = {
    "值符": "符", "騰蛇": "蛇", "太陰": "陰", "六合": "合",
    "白虎": "虎", "玄武": "玄", "九地": "地", "九天": "天",
}

_FORMATION_NAMES = {
    "fuyin": "복음(伏吟)",
    "fanyin": "반음(反吟)",
    "qinglong_fanshou": "청룡반수(青龍返首)",
    "feiniao_diexue": "비조질혈(飛鳥跌穴)",
    "sanqi_deshi": "삼기득사(三奇得使)",
    "wubuyushi": "오불우시(五不遇時)",
    "menpo": "문박(門迫)",
}

_XUN_BY_STEM = {
    "戊": "甲子",
    "己": "甲戌",
    "庚": "甲申",
    "辛": "甲午",
    "壬": "甲辰",
    "癸": "甲寅",
}


def _xun_label(stem: str) -> str:
    name = _XUN_BY_STEM.get(stem)
    return f"{name}({stem})" if name else stem


def detect_geju(board: dict) -> QimenGeju:
    """Preserve all seven findings and describe each matching formation once."""
    formations = detect_qimen_formations(board)
    readings = {}
    for key, row in formations.items():
        if row["present"]:
            label = _FORMATION_NAMES[key]
            if 0 < len(row["palaces"]) < len(EIGHT_PALACES):
                label += " " + "·".join(f"{num}궁" for num in row["palaces"])
            readings[key] = f"{label} — {row['description']}"
    return QimenGeju(
        fuyin=formations["fuyin"]["present"],
        fanyin=formations["fanyin"]["present"],
        detected_ji_ge=[
            readings[key] for key in ("qinglong_fanshou", "feiniao_diexue", "sanqi_deshi")
            if key in readings
        ],
        detected_xiong_ge=[readings[key] for key in ("wubuyushi", "menpo") if key in readings],
        summary="\n".join(readings.values()),
        formations=formations,
    )


def _door_name(door: str) -> str:
    return DOOR_KR.get(door.removesuffix("門"), door)


def _star_name(star: str) -> str:
    return STAR_KR.get(star.removeprefix("天"), star)


def _sanitize(text: str) -> str:
    for pattern in _SANITIZE_PATTERNS:
        text = pattern.sub("[SANITIZED]", text)
    return text


def _format_palace_line(palace: QimenPalace) -> str:
    name = PALACE_KR.get(palace.palace_name, palace.palace_name)
    parts = [f"  {name}"]
    if palace.sky_stem:
        parts.append(f"천{palace.sky_stem}")
    if palace.earth_stem:
        parts.append(f"지{palace.earth_stem}")
    if palace.door:
        parts.append(_door_name(palace.door))
    if palace.star:
        parts.append(_star_name(palace.star))
    if palace.god:
        abbreviation = _DEITY_ABBREVIATIONS.get(palace.god, palace.god)
        parts.append(GOD_KR.get(abbreviation, palace.god))
    if palace.attached_earth_stem:
        parts.append(f"지반 기탁 {palace.attached_earth_stem}")
    if palace.attached_heaven_stem:
        parts.append(f"천반 기탁 {palace.attached_heaven_stem}·천금성")
    if palace.life_phase:
        parts.append(f"생운{palace.life_phase}")
    return " | ".join(parts)


def _format_pai_ju_grid(chart: QimenChart) -> str:
    lines: list = []
    for row in PALACE_GRID:
        parts = []
        for palace_name in row:
            palace = chart.get_palace(palace_name)
            if palace:
                name = PALACE_KR.get(palace_name, palace_name)
                info = f"{palace.sky_stem}/{palace.earth_stem}" if palace.sky_stem else f"지{palace.earth_stem}"
                if palace.door:
                    info += f" {_door_name(palace.door)}"
                parts.append(f"{name}:{info}")
            else:
                parts.append(palace_name)
        lines.append("  ".join(parts))
    return "\n".join(lines)


def format_qimen_result(result: QimenResult) -> str:
    if not result.ok:
        return _sanitize(_format_error(result))

    chart = result.chart
    query = result.query
    if not chart or not any(p.door or p.star for p in chart.palaces.values()):
        return "계산 결과가 아님\n기문둔갑 판 데이터가 없습니다. 잠시 후 다시 시도해 주세요."

    lines: list = []
    lines.append("🔮 기문둔갑 질문 시각 판")
    lines.append(f"판식: {chart.method}")

    if query:
        time_str = f"{query.year}년 {query.month}월 {query.day}일 {query.hour}시 {query.minute}분"
        lines.append(f"질문 시각: {time_str} · Asia/Seoul (KST)")

    lines.append("---")
    if chart.jie_qi:
        lines.append(f"절기: {chart.jie_qi}")
    if chart.pai_ju:
        lines.append(f"배국: {chart.pai_ju}")
    if chart.ganzhi:
        lines.append(f"간지: {chart.ganzhi}")
    if chart.rule_version == RULE_VERSION:
        lines.append(f"시순수 {chart.xun_shou}({chart.zhi_fu_stem})")
    else:
        xun_parts = []
        if chart.xun_shou:
            xun_parts.append(f"일순수 {_xun_label(chart.xun_shou)}")
        if chart.zhi_fu_stem:
            xun_parts.append(f"시순수 {_xun_label(chart.zhi_fu_stem)}")
        if xun_parts:
            lines.append(" / ".join(xun_parts))
    if chart.xun_kong:
        label = "시순공" if chart.rule_version == RULE_VERSION else "순공"
        lines.append(f"{label}: {chart.xun_kong}")
    if chart.ju_day:
        lines.append(f"국일: {chart.ju_day}")

    zf_parts = []
    if chart.zhi_fu_stem:
        zf_parts.append(f"직부: {chart.zhi_fu_stem}")
    if chart.zhi_fu_star:
        palace = f" {chart.zhi_fu_palace}궁" if chart.zhi_fu_palace else ""
        zf_parts.append(f"성: {_star_name(chart.zhi_fu_star)}{palace}")
    if chart.zhi_shi_door:
        palace = f" {chart.zhi_shi_palace}궁" if chart.zhi_shi_palace else ""
        zf_parts.append(f"직사: {_door_name(chart.zhi_shi_door)}{palace}")
    if zf_parts:
        lines.append(f"직부직사: {' · '.join(zf_parts)}")

    if chart.tian_yi:
        lines.append(f"천을(天乙): {_star_name(chart.tian_yi)}")
    if chart.horse_star:
        hs_parts = [f"{k}:{v}" for k, v in chart.horse_star.items()]
        lines.append(f"마성: {' · '.join(hs_parts)}")

    lines.append("---")
    lines.append("구궁:")
    lines.append(_format_pai_ju_grid(chart))

    lines.append("---")
    for palace_name in EIGHT_PALACES:
        palace = chart.get_palace(palace_name)
        if palace:
            lines.append(_format_palace_line(palace))

    if chart.geju and chart.geju.summary:
        lines.extend(["---", "격국 참고", chart.geju.summary])

    if result.warnings:
        lines.append("---")
        for w in result.warnings:
            lines.append(f"⚠ {w}")

    lines.append("---")
    lines.append(QIMEN_DISCLAIMER)

    text = "\n".join(lines)
    return _sanitize(text)


def _format_error(result: QimenResult) -> str:
    lines = ["계산 결과가 아님", "현재 기문둔갑 판을 준비하지 못했습니다."]
    if result.error_code == "DEPENDENCY_MISSING":
        lines.append("질문 시각의 절기를 계산하려면 Skyfield와 DE440s 천체력이 필요합니다.")
    elif result.error_code == "UNSUPPORTED_METHOD":
        lines.append("현재 지원하는 판식은 拆補입니다. 置閏 판은 지원하지 않습니다.")
    elif result.error_code == "INVALID_INPUT":
        lines.append("실제 달력 날짜와 시각을 확인해 주세요. 질문 시각은 KST 기준입니다.")
        lines.append("올바른 형식: /qimen YYYY-MM-DD HH:MM [질문]")
    else:
        lines.append("잠시 후 다시 시도해 주세요.")
    lines.append("---")
    lines.append(QIMEN_DISCLAIMER)
    return "\n".join(lines)


def format_qimen_now(question: str = "") -> str:
    from .qimen_bridge import calculate_qimen
    now = datetime.now(ZoneInfo("Asia/Seoul"))
    query = QimenQuery(year=now.year, month=now.month, day=now.day, hour=now.hour, minute=now.minute, question=question)
    result = calculate_qimen(query)
    return format_qimen_result(result)


def format_qimen_at(datetime_str: str, question: str = "") -> str:
    from .qimen_bridge import calculate_qimen
    try:
        value = datetime_str.strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}", value):
            raise ValueError("날짜/시간 형식 오류")
        at = datetime.strptime(value.replace("T", " "), "%Y-%m-%d %H:%M")
        # Reject skipped or repeated Seoul wall times (historical DST).
        resolve_wall_time(at, "Asia/Seoul")
    except (ValueError, OverflowError):
        return _format_error(QimenResult.error("INVALID_INPUT", ""))

    query = QimenQuery(year=at.year, month=at.month, day=at.day, hour=at.hour, minute=at.minute, question=question)
    result = calculate_qimen(query)
    return format_qimen_result(result)


def format_qimen_empty() -> str:
    return (
        "🔮 기문둔갑 참고\n"
        "현재 질문 시각(Asia/Seoul, KST)의 기문둔갑 판을 참고로 제공합니다.\n"
        "질문 시각을 지정하려면: /qimen YYYY-MM-DD HH:MM [질문]\n"
        "예: /qimen 2026-05-28 21:30 이사 방향 참고\n"
        "---\n"
        "참고: 현재 시각 기준 판을 계산합니다."
    )
