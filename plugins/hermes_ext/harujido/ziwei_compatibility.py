"""Compare two Ziwei charts without retaining personal input."""
from collections.abc import Mapping
from datetime import date, datetime
import math
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import ziwei_bridge
from .ziwei_report import STAR_KOREAN, build_ziwei_report
from .ziwei_solar import resolve_ziwei_birth_clock

_AUX = {"文昌": "문창", "文曲": "문곡", "左輔": "좌보", "右弼": "우필", "左辅": "좌보"}
_MEANINGS = {
    "lu": ("화록", "여유와 호의가 모이는 영역"),
    "quan": ("화권", "주도권과 기준 조율이 두드러지는 영역"),
    "ke": ("화과", "존중과 신뢰로 풀리기 쉬운 영역"),
    "ji": ("화기", "신경이 쓰이거나 대화가 필요한 영역"),
}
_DISCLAIMER = "전통 해석을 활용한 자기성찰용 참고 자료입니다. 관계의 결과를 예측하지 않습니다."


def _valid_date(value):
    try:
        return (isinstance(value, str) and date.fromisoformat(value).isoformat() == value
                and 1800 <= int(value[:4]) <= 2100)
    except ValueError:
        return False


def _valid(profile):
    if not isinstance(profile, Mapping) or profile.get("unknown_time"):
        return False
    zone = profile.get("timezone", "Asia/Seoul")
    if not isinstance(zone, str):
        return False
    try:
        ZoneInfo(zone)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    use_tst = profile.get("use_true_solar_time", False)
    if not isinstance(use_tst, bool):
        return False
    lon = profile.get("solar_longitude")
    if use_tst and lon is not None and not (
            isinstance(lon, (int, float)) and not isinstance(lon, bool)
            and -180 <= lon <= 180 and math.isfinite(lon)):
        return False
    return (_valid_date(profile.get("birth_date"))
            and isinstance(profile.get("birth_time"), str)
            and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", profile["birth_time"])
            and profile.get("gender") in ("male", "female"))


def _chart(profile, day):
    fields = {k: profile[k] for k in ("birth_date", "birth_time", "gender")}
    clock = resolve_ziwei_birth_clock(
        profile["birth_date"], profile["birth_time"], timezone_name=profile.get("timezone") or "Asia/Seoul",
        longitude=profile.get("solar_longitude"), use_true_solar_time=profile.get("use_true_solar_time") is True,
        birth_time_precision=profile.get("birth_time_precision", "exact"),
    )
    raw = ziwei_bridge.calculate_ziwei_chart(clock["effective_birth_date"], clock["effective_birth_time"],
                                             profile["gender"], target_date=day)
    report = build_ziwei_report(raw, **fields, reference_date=day)
    if report["status"] != "ready":
        raise ValueError("unavailable")
    return raw["sihua"], {p["id"]: p for p in report["palaces"]}, report["current_daxian"]


def _side(palace):
    stars = palace["main_stars"] or palace["borrowed_stars"]
    return {"palace_id": palace["id"], "palace_name": palace["name"],
            "stars": [s["korean"] for s in stars], "borrowed": bool(stars and not palace["main_stars"])}


def _pair(first, second):
    a, b = _side(first), _side(second)
    return {"a": a, "b": b, "common_stars": sorted(set(a["stars"]).intersection(b["stars"]))}


def _cross(source, target):
    # Borrowed stars never change their actual palace.
    locations = {}
    for p in target.values():
        for star in p["main_stars"]:
            locations[star["korean"]] = p
        for name in p["aux_stars"] or []:
            locations[name] = p
    rows = []
    for key, (label, meaning) in _MEANINGS.items():
        raw = source[key]["star"]
        star = STAR_KOREAN.get(raw, _AUX.get(raw, raw))
        p = locations[star]
        rows.append({"sihua": label, "star": star, "palace_id": p["id"],
                     "palace_name": p["name"], "domain": p["domain"], "meaning": meaning})
    return rows


def _cycle(current):
    if not current:
        return {"ok": False, "reason": "기준일에 해당하는 대한 구간을 확인할 수 없어요."}
    return {"ok": True, **{k: current[k] for k in (
        "palace_id", "palace_name", "ganzhi", "domain", "age_from", "age_to", "nominal_age")}}


def _describe(side):
    return side["palace_name"] + (" 차성 " if side["borrowed"] else " ") + ("·".join(side["stars"]) or "공궁")


def build_ziwei_compatibility(profile_a, profile_b, *, reference_date=None) -> dict:
    if not all(_valid(p) for p in (profile_a, profile_b)):
        return {"ok": False, "status": "insufficient_input",
                "reason": "두 사람의 생년월일과 출생시각, 성별을 확인해 주세요."}
    day = datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat() if reference_date is None else reference_date
    if not _valid_date(day):
        return {"ok": False, "status": "insufficient_input", "reason": "기준일을 확인해 주세요."}
    try:
        sa, a, ca = _chart(profile_a, day)
        sb, b, cb = _chart(profile_b, day)
        pairs = [_pair(a[x], b[y]) for x, y in (("spouse", "ming"), ("ming", "spouse"),
                                                ("ming", "ming"), ("fortune", "fortune"))]
        cross = {"a_to_b": _cross(sa, b), "b_to_a": _cross(sb, a)}
        cycles = {"a": _cycle(ca), "b": _cycle(cb)}
    except Exception:
        # Never return adapter diagnostics, which can include request fields.
        return {"ok": False, "status": "unavailable", "reason": "두 명반의 계산 자료가 부족해요."}

    questions = ["각자 편하게 쉬는 방식은 어떻게 다른가요?",
                 "서로 먼저 의견을 묻고 싶은 결정은 무엇인가요?"]
    lines = [f'A {_describe(p["a"])} ↔ B {_describe(p["b"])} · 공통 주성 '
             + ("·".join(p["common_stars"]) or "없음") for p in pairs]
    for direction, rows in zip(("A → B", "B → A"), cross.values()):
        lines.append(direction + " · " + ", ".join(f'{r["sihua"]} {r["star"]}({r["palace_name"]})' for r in rows))
    for side, c in cycles.items():
        lines.append(side.upper() + " 대한 · " + (
            f'{c["palace_name"]} {c["ganzhi"]} 허세 {c["age_from"]}~{c["age_to"]}세 · {c["domain"]}'
            if c["ok"] else c["reason"]))
    return {"ok": True, "status": "ready", "palace_pairings": pairs, "cross_sihua": cross,
            "daxian_alignment": cycles, "reflections": questions, "disclaimer": _DISCLAIMER,
            "text": "\n".join(lines + questions + [_DISCLAIMER])}
