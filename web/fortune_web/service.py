"""Explicit profile input; reuse the existing engines without gateway globals."""
from datetime import date, timedelta
import re

from hermes_ext.fortune_oracle.bazi_bridge import BaziInput, SHICHEN_HOURS, calculate_bazi_from_profile, shichen_boundary_notice
from hermes_ext.fortune_oracle.daily_reading import prepare_daily_reading, prepare_kline_reading
from hermes_ext.fortune_oracle.daily_fortune_engine import (
    build_personalized_daily, daily_display_lines, daily_display_sections,
)
from hermes_ext.fortune_oracle.bazi_relations import SAN_HE
from hermes_ext.fortune_oracle.compatibility import build_compatibility
from hermes_ext.fortune_oracle.dayun_report import build_dayun_report
from hermes_ext.fortune_oracle.localization import local_today, reading_zone
from hermes_ext.fortune_oracle.seun_report import build_seun_report
from hermes_ext.fortune_oracle.natal_summary import build_natal_summary
from hermes_ext.fortune_oracle.yongshen import calculate_yongshen
from hermes_ext.fortune_oracle.natal_profile import build_natal_profile
from hermes_ext.fortune_oracle.natal_marker_narrative import build_natal_marker_reading
from hermes_ext.fortune_oracle.natal_markers import evaluate_natal_markers
from hermes_ext.fortune_oracle.qimen_report import build_qimen_now_report
from hermes_ext.fortune_oracle.ziwei_bridge import calculate_ziwei_chart
from hermes_ext.fortune_oracle.ziwei_report import build_ziwei_report

from .chart_boundary import (
    free_dayun, free_natal_marker_reading, free_natal_markers, free_natal_summary, free_qimen_now, free_seun,
    free_solar_time_correction, free_ziwei,
)
from . import premium_intro


ZONE_LABELS = {"Asia/Seoul": "한국 시간", "Asia/Tokyo": "일본 시간",
               "America/New_York": "미국 동부 시간", "America/Los_Angeles": "미국 서부 시간",
               "Europe/London": "영국 시간"}
ZONE_VALUES = {label: zone for zone, label in ZONE_LABELS.items()}

FIELDS = {"birth_date", "birth_time", "display_name", "timezone", "gender"}
CALENDAR_FIELDS = {"birth_calendar", "birth_leap_month"}
LOCATION_FIELDS = {"birthplace_text", "latitude", "longitude"}
SCENARIO_PRACTICES = {
    "meeting": {
        "비견": ("만날 곳을 정할 때 상대의 추천을 듣기 전에 내가 가고 싶은 곳부터 말해요.",
               "가고 싶은 곳과 그곳을 고른 이유를 함께 말해 보세요."),
        "겁재": ("약속을 잡는 사람과 예약하는 사람이 매번 같은지 살펴요.",
               "지난번에 상대가 예약했다면 이번에는 내가 맡겠다고 제안해 보세요."),
        "식신": ("근황을 묻는 말에 최근 직접 만든 것부터 보여 줘요.",
               "사진이 있다면 만들면서 가장 오래 걸린 부분을 짚어 주세요."),
        "상관": ("마주 앉아 질문만 주고받게 되면 자리를 바꿔요.",
               "산책을 제안하고 길에서 눈에 띈 가게를 화제로 꺼내 보세요."),
        "편재": ("만날 장소 후보를 각자 돌아가는 길에 맞춰 좁혀요.",
               "두 사람이 모두 갈아타지 않고 갈 수 있는 역을 찾아보세요."),
        "정재": ("함께 쓴 돈을 나눌 때 각자 따로 주문한 것부터 구분해요.",
               "영수증에서 같이 먹은 메뉴를 짚고 어떻게 나눌지 물어보세요."),
        "편관": ("약속에 늦게 되면 이유를 설명하기 전에 도착 시각부터 알려요.",
               "상대가 이미 출발했다면 어디서 기다릴 수 있는지 확인하세요."),
        "정관": ("약속 장소에 입구가 여럿이면 어느 문 앞에서 만날지 정해요.",
               "약속을 알리는 글에 입구 이름과 지도 위치를 같이 넣어 주세요."),
        "편인": ("같은 영화를 보고도 서로 다르게 해석한 장면을 찾아요.",
               "상대가 고른 장면에서 어떤 대사가 단서였는지 물어보세요."),
        "정인": ("지난번에 상대가 준비 중이라던 일을 다시 화제로 꺼내요.",
               "그때 들은 계획을 짚고 지금은 어디까지 왔는지 물어보세요."),
    },
    "exam": {
        "비견": ("모범 답안을 읽기 전에 혼자 끝까지 답을 써요.",
               "답안을 나란히 놓고 내 풀이에만 있는 근거를 표시해 보세요."),
        "겁재": ("같은 질문에 각자 답한 뒤 답안을 바꿔 읽어요.",
               "상대의 답에서 근거가 빠진 대목을 찾아 왜 그렇게 답했는지 물어보세요."),
        "식신": ("외운 정의를 말하는 대신 직접 만든 예로 설명해요.",
               "예시의 어느 부분이 정의와 맞는지 소리 내어 짚어 보세요."),
        "상관": ("설명이 길어지면 답의 마지막 문장을 앞으로 옮겨요.",
               "결론을 먼저 말한 뒤 그 결론과 무관한 설명은 빼 보세요."),
        "편재": ("연습 자료를 고를 때 실제 질문 형식과 다른 예제는 뒤로 돌려요.",
               "비교를 요구하는 시험이라면 차이를 설명하는 문제부터 골라 보세요."),
        "정재": ("답을 다 쓰고 나면 검토할 시간이 얼마나 남았는지 기록해요.",
               "시간을 넘긴 답변에서 같은 내용을 반복한 대목을 줄여 보세요."),
        "편관": ("시간이 얼마 안 남으면 막힌 문제를 건너뛰고 다음 문제로 넘어가요.",
               "건너뛴 문제에는 다시 시작할 지점을 표시해 두세요."),
        "정관": ("제출 형식이 정해져 있으면 연습할 때도 그 양식을 써요.",
               "안내문과 연습 답안을 대조해 필수 항목이 모두 있는지 확인하세요."),
        "편인": ("익숙한 문제의 조건을 바꿔 기존 풀이가 통하는지 시험해요.",
               "조건이 달라져서 더는 쓸 수 없는 단계를 찾아 이유를 설명해 보세요."),
        "정인": ("자료를 덮고 기억나는 순서대로 설명한 뒤 원문과 대조해요.",
               "빠뜨린 내용을 원문에서 찾아 앞뒤 문장과 함께 다시 읽어 보세요."),
    },
}
SCENARIO_CAUTIONS = {
    "exam": "풀이 점수로 시험 결과를 예상하거나, 준비 계획을 무리하게 바꾸지 마세요.",
    "meeting": "풀이 점수로 상대의 마음이나 만남의 결과를 단정하지 말고, 상대의 뜻은 대화로 확인하세요.",
}


class InvalidProfile(ValueError):
    def __init__(self, message, field=None):
        super().__init__(message)
        self.field = field


def validate_birth(payload, *, allow_location=False):
    accepted = FIELDS | CALENDAR_FIELDS | {"birth_time_precision", "unknown_time", "use_true_solar_time",
                                         "solar_longitude"}
    if allow_location is True:
        accepted |= LOCATION_FIELDS
    if not isinstance(payload, dict) or set(payload) - accepted:
        raise InvalidProfile("출생정보 입력 항목을 확인해 주세요.")
    if any(not isinstance(value, str) for key, value in payload.items()
           if key not in {"latitude", "longitude", "birth_leap_month", "unknown_time", "use_true_solar_time",
                          "solar_longitude"}):
        raise InvalidProfile("입력값의 형식을 확인해 주세요.")
    try:
        for value in payload.values():
            if isinstance(value, str):
                value.encode("utf-8")
    except UnicodeEncodeError:
        raise InvalidProfile("입력값의 문자를 확인해 주세요.") from None
    unknown_time = payload.get("unknown_time", False)
    if type(unknown_time) is not bool:
        raise InvalidProfile("출생시각 모름 여부를 확인해 주세요.", "birth_time")
    profile = {field: payload.get(field, "").strip() for field in FIELDS}
    if unknown_time:
        profile["birth_time"] = ""
    clock = profile["birth_time"]
    if clock and not re.fullmatch(r"[0-9]{2}:[0-9]{2}", clock):
        raise InvalidProfile("출생시각은 숫자 HH:MM 형식으로 입력해 주세요.", "birth_time")
    precision = "exact" if unknown_time else payload.get("birth_time_precision", "exact")
    if precision not in ("exact", "shichen") or (precision == "shichen" and clock not in SHICHEN_HOURS):
        raise InvalidProfile("출생시각 입력 방식과 시진의 대표 시각을 확인해 주세요.", "birth_time")
    if precision == "shichen":
        profile["birth_time_precision"] = precision
    if len(profile["display_name"]) > 30:
        raise InvalidProfile("날짜·시각·별명의 길이를 확인해 주세요.")
    if any(ord(ch) < 32 for ch in profile["display_name"]):
        raise InvalidProfile("별명에는 줄바꿈이나 제어 문자를 사용할 수 없습니다.")
    profile["timezone"] = ZONE_VALUES.get(profile["timezone"], profile["timezone"]) or "Asia/Seoul"
    from zoneinfo import ZoneInfo
    try:
        if len(profile["timezone"]) > 64:
            raise ValueError
        ZoneInfo(profile["timezone"])
    except (ValueError, KeyError):
        raise InvalidProfile("올바른 IANA 시간대를 입력해 주세요.", "timezone") from None
    if clock and (int(clock[:2]) > 23 or int(clock[3:]) > 59):
        raise InvalidProfile("올바른 출생시각을 입력해 주세요.", "birth_time")
    profile["gender"] = profile["gender"] or "unknown"
    if profile["gender"] not in ("male", "female", "unknown"):
        raise InvalidProfile("성별 항목을 다시 선택해 주세요.")
    from korean_lunar_calendar import KoreanLunarCalendar

    calendar = payload.get("birth_calendar", "solar")
    leap = payload.get("birth_leap_month", False)
    if calendar not in ("solar", "lunar") or type(leap) is not bool or (calendar == "solar" and leap):
        raise InvalidProfile("양력·음력과 윤달 여부를 확인해 주세요.", "birth_date")
    original = profile["birth_date"]
    if calendar == "lunar":
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", original):
            raise InvalidProfile("음력 날짜는 YYYY-MM-DD 형식으로 입력해 주세요.", "birth_date")
        year, month, day = map(int, original.split("-"))
        converter = KoreanLunarCalendar()
        if not "1900-01-01" <= original <= "2050-11-18":
            raise InvalidProfile("지원하는 음력 범위는 1900-01-01부터 2050-11-18까지입니다.", "birth_date")
        if leap and 1 <= month <= 12:
            converter.setLunarDate(year, month, 1, True)
            if not converter.isIntercalation:
                raise InvalidProfile("선택한 해의 해당 월은 윤달이 아닙니다. 윤달 표시를 확인해 주세요.", "birth_date")
        if not converter.setLunarDate(year, month, day, leap):
            raise InvalidProfile("해당 음력 월에 존재하는 날짜를 입력해 주세요.", "birth_date")
        profile["birth_date"] = converter.SolarIsoFormat()
    try:
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", profile["birth_date"]):
            raise ValueError
        parsed_date = date.fromisoformat(profile["birth_date"])
    except ValueError:
        raise InvalidProfile("실제 달력에 있는 날짜를 입력해 주세요.", "birth_date") from None
    if not 1900 <= parsed_date.year <= 2100:
        raise InvalidProfile("지원하는 양력 범위는 1900년부터 2100년까지입니다.", "birth_date")
    if parsed_date > date.today():
        raise InvalidProfile("미래의 출생일은 입력할 수 없습니다.", "birth_date")
    profile.update(birth_calendar=calendar, birth_leap_month=leap, birth_date_input=original)
    error = BaziInput(birth_date=profile["birth_date"], birth_time=profile["birth_time"],
                      timezone=profile["timezone"], gender=profile["gender"]).validate()
    if error:
        raise InvalidProfile("해당 시간대에서 유효한 출생시각을 입력해 주세요.", "birth_time")
    place = payload.get("birthplace_text", "").strip()
    if len(place) > 80 or any(ord(ch) < 32 for ch in place):
        raise InvalidProfile("출생지는 줄바꿈 없이 80자 이내로 입력해 주세요.")
    # The solar option needs only longitude. A stored location for a separate
    # feature never opts the owner into correction, or supplies its longitude.
    solar = payload.get("use_true_solar_time", False)
    if type(solar) is not bool:
        raise InvalidProfile("진태양시 보정 사용 여부를 확인해 주세요.", "use_true_solar_time")
    if solar:
        profile["use_true_solar_time"] = True
    if "solar_longitude" in payload:
        solar_lon = payload["solar_longitude"]
        if not solar or not _valid_coordinate(solar_lon, 180):
            raise InvalidProfile("진태양시 보정을 선택하고 경도를 -180~180 범위의 숫자로 입력해 주세요.", "solar_longitude")
        profile["solar_longitude"] = float(solar_lon)
    lat, lon = payload.get("latitude"), payload.get("longitude")
    if (lat is None) != (lon is None):
        raise InvalidProfile("위도와 경도를 함께 입력하거나 둘 다 비워 주세요.")
    if lat is not None:
        if not _valid_coordinate(lat, 90) or not _valid_coordinate(lon, 180):
            raise InvalidProfile("위도는 -90~90, 경도는 -180~180 범위의 숫자로 입력해 주세요.")
        profile.update(latitude=float(lat), longitude=float(lon))
    if place:
        profile["birthplace_text"] = place
    profile.update(language="ko", birth_year=int(profile["birth_date"][:4]))
    return profile


def _valid_coordinate(value, limit):
    return type(value) in (int, float) and -limit <= value <= limit


def integrated(profile):
    """Natal report: no date forecasts, remote model, or additional persistence."""
    from hermes_ext.fortune_oracle.integrated_report import build_integrated_report
    return build_integrated_report(profile)


def qimen_now(now=None, *, pan_style="拆補"):
    return free_qimen_now(build_qimen_now_report(dt=now, pan_style=pan_style))


def daily(profile, day, now=None):
    from hermes_ext.fortune_oracle.bazi_runtime import reuse_runtime
    with reuse_runtime():
        result = prepare_daily_reading(profile, day=day, now=now)
    if result.get("kind") == "daily" and "sections" in result.get("reading", {}):
        result["sections"] = daily_display_sections(result["reading"])
    # The library's missing-profile hint mentions a Telegram command.
    if not profile:
        result["text"] = "계산 결과가 아님\n출생정보를 먼저 등록해 주세요."
    return result


def chart(profile, now=None):
    today = local_today(profile, now=now)
    result = calculate_bazi_from_profile(profile, reference_date=today.isoformat())
    if result.ok is not True or not result.eight_char or not result.elements:
        return {"ok": False, "computed": False, "text": "계산 결과가 아님\n팔자 계산을 완료하지 못했습니다. 출생정보를 확인해 주세요."}
    ziwei_raw = None
    if profile.get("birth_time") and profile.get("gender") in ("male", "female"):
        try:
            ziwei_raw = calculate_ziwei_chart(
                birth_date=profile["birth_date"],
                birth_time=profile["birth_time"],
                gender=profile["gender"],
                target_date=today.isoformat(),
            )
        except Exception:
            ziwei_raw = None
    dayun = build_dayun_report(result.eight_char, result.dayun, profile.get("birth_date"),
                               profile.get("gender"), current_year=today.year)
    seun = build_seun_report(result.eight_char, result.seun, today.isoformat())
    ziwei = build_ziwei_report(ziwei_raw, birth_date=profile.get("birth_date"),
                               birth_time=profile.get("birth_time"), gender=profile.get("gender"),
                               reference_date=today.isoformat())
    free = {"dayun": free_dayun(dayun), "seun": free_seun(seun), "ziwei": free_ziwei(ziwei)}
    notice = {}
    warnings = result.warnings
    text = shichen_boundary_notice(result.time_basis)
    if text:
        notice["shichen_boundary_notice"] = text
        warnings = [*warnings, text]
    natal_profile = build_natal_profile(result.eight_char)
    natal_markers = evaluate_natal_markers(result.eight_char)
    confirmed = {key: result.eight_char[key] for key in natal_markers["coverage"]["available_positions"]}
    summary = build_natal_summary(confirmed, natal_profile, natal_markers, calculate_yongshen(confirmed))
    return {"ok": True, "computed": True, "pillars": result.eight_char,
            "solar_time_correction": free_solar_time_correction(result.solar_time_correction),
            "elements": result.elements, "warnings": warnings, **notice,
            "natal_summary": free_natal_summary(summary),
            "natal_profile": natal_profile,
            "natal_markers": free_natal_markers(natal_markers),
            "natal_marker_reading": free_natal_marker_reading(build_natal_marker_reading(natal_markers)),
            **free,
            # Chapter 01 of the paid reading is built from the projected free
            # reports only, so it cannot widen the free boundary (issue #20).
            "premium_intro": premium_intro.build(free["dayun"], free["seun"], free["ziwei"]),
            "text": "간지는 출생정보로 계산했습니다. 성향과 조언은 전통적 해석입니다."}


def kline(profile, now=None):
    result = prepare_kline_reading(profile, now=now)
    if not result["ok"]:
        result["text"] = "계산 결과가 아님\n월간 흐름을 계산하지 못했습니다. 출생정보를 확인해 주세요."
    return result


def reading_window(profile=None, now=None):
    today = local_today(profile, now=now)
    return {"min": today.isoformat(), "max": (today + timedelta(days=365)).isoformat(),
            "timezone": reading_zone(profile).key}


def dated_reading(profile, payload, now=None):
    if (not isinstance(payload, dict) or set(payload) - {"date", "scenario"}
            or not isinstance(payload.get("date"), str)
            or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", payload["date"])
            or not isinstance(payload.get("scenario", "general"), str)
            or payload.get("scenario", "general") not in ("general", *SCENARIO_PRACTICES)):
        raise InvalidProfile("날짜와 상황을 다시 선택해 주세요.")
    try:
        target = date.fromisoformat(payload["date"])
    except ValueError:
        raise InvalidProfile("실제 달력에 있는 날짜를 입력해 주세요.") from None
    today = local_today(profile, now=now)
    if not today <= target <= today + timedelta(days=365):
        raise InvalidProfile("내 시간대의 오늘부터 365일 이내 날짜를 선택해 주세요.")
    try:
        reading = build_personalized_daily(profile, target_date=target, language="ko")
    except Exception:
        reading = None
    if not reading:
        return {"ok": False, "computed": False, "error": "calculation_unavailable",
                "text": "계산 결과가 아님\n선택한 날의 풀이를 계산하지 못했습니다. 출생정보를 확인해 주세요."}
    scenario = payload.get("scenario", "general")
    overrides = {}
    reflection = "그날 내가 직접 선택할 수 있는 작은 일은 무엇일까요?"
    if scenario in SCENARIO_PRACTICES:
        theme, action = SCENARIO_PRACTICES[scenario][reading["ten_god"]]
        reflection = action
        overrides = dict(theme_override=theme, action_override=action, caution_override=SCENARIO_CAUTIONS[scenario])
    text = "\n".join([
        "계산된 사주·일진을 바탕으로 한 해석입니다.",
        f"{target.isoformat()} · {reading_zone(profile).key}",
        *daily_display_lines(reading, **overrides),
        reading["disclaimer"],
    ])
    return {"ok": True, "computed": True, "kind": "dated", "date": target.isoformat(),
            "reading_timezone": reading_zone(profile).key, "reading": reading,
            "scenario": scenario, "reflection": reflection, "text": text,
            "sections": daily_display_sections(reading, **overrides)}


def validate_compat_partner(payload):
    if not isinstance(payload, dict) or set(payload) != {"partner"}:
        raise InvalidProfile("비교할 상대의 출생정보만 입력해 주세요.")
    # A nickname is unnecessary for comparison and is not accepted at this boundary.
    partner = payload["partner"]
    if not isinstance(partner, dict) or set(partner) - ((FIELDS | CALENDAR_FIELDS) - {"display_name"}):
        raise InvalidProfile("상대 이름이나 사용자 ID는 받지 않습니다. 출생정보만 입력해 주세요.")
    return validate_birth(partner)


def _compare_profiles(profile, partner):
    try:
        return build_compatibility(profile, partner)
    except Exception:
        return {"ok": False}


def _comparison_unavailable():
    return {"ok": False, "computed": False, "error": "calculation_unavailable",
            "text": "계산 결과가 아님\n두 사람의 비교를 완료하지 못했습니다. 출생정보를 확인해 주세요."}


def compatibility(profile, payload):
    result = _compare_profiles(profile, validate_compat_partner(payload))
    if not result.get("ok"):
        return _comparison_unavailable()
    # Translate presentation only; structured calculation time zones stay canonical.
    text = result["text"]
    for zone, label in ZONE_LABELS.items():
        text = text.replace("출생 시간대: " + zone + "\n", "출생 시간대: " + label + "\n")
    return {**result, "text": text, "computed": True, "kind": "compatibility"}


def invite_compatibility(profile, partner):
    result = _compare_profiles(profile, partner)
    if not result.get("ok"):
        return _comparison_unavailable()
    # Use the same two calculated charts and their known pillars. A full 삼합
    # must span both charts, with each person supplying at least one missing branch.
    relations = {match["relation"] for match in result["cross_relations"]}
    charts = result.get("charts", ())
    if len(charts) == 2:
        first, second = ({pillar[1] for pillar in chart["pillars"].values()} for chart in charts)
        if any(group <= (first | second) and (group & first) - second and (group & second) - first
               for group in SAN_HE):
            relations.add("삼합")

    lines = []
    if "육합" in relations:
        lines.append("두 사람의 지지에서 육합이 보였어요. 각자 가고 싶은 장소를 한 곳씩 적고, 같은 장소가 있으면 첫날 일정에 넣어 보세요.")
    if "삼합" in relations:
        lines.append("두 사람의 지지를 합쳐 보니 삼합이 보였어요. 숙소 예약, 교통편 확인, 식당 찾기를 나눠 맡고 출발 전에 한 목록으로 모아 보세요.")
    if "육충" in relations:
        lines.append("두 사람의 지지에서 육충이 보였어요. 출발 시각을 각자 적어 비교하고, 다르면 함께 출발할 시각을 정해 보세요.")
    if not lines:
        lines.append("비교한 지지에서 육합·삼합·육충이 보이지 않았어요. 각자 고른 장소의 영업시간과 이동 시간을 지도에서 확인해 보세요.")

    element_action = {
        "same": "일간이 같은 오행이에요. 각자 짠 동선에서 겹치는 구간을 표시해 보세요.",
        "output": "초대한 분의 일간 오행이 내 일간 오행을 생하는 관계예요. 초대한 분이 후보를 적으면, 내가 이동 시간을 확인해 보세요.",
        "input": "내 일간 오행이 초대한 분의 일간 오행을 생하는 관계예요. 내가 후보를 적고, 초대한 분에게 이동 시간을 확인해 달라고 해 보세요.",
        "wealth": "초대한 분의 일간 오행이 내 일간 오행을 극하는 관계예요. 내가 일정을 제안하고, 초대한 분에게 예산 상한과 맞는지 확인해 달라고 해 보세요.",
        "pressure": "내 일간 오행이 초대한 분의 일간 오행을 극하는 관계예요. 초대한 분이 제안한 일정이 예산 상한과 맞는지 확인해 보세요.",
    }.get(result.get("day_master_relation"))
    if element_action:
        lines.append(element_action)
    parts = {"year": "태어난 해", "month": "태어난 달", "time": "태어난 시각"}
    if len(charts) == 2:
        omitted = [{key for key in parts if key not in chart["pillars"] or key in chart.get("uncertain_pillars", ())}
                   for chart in charts]
        if omitted[1]:
            missing = "·".join(label for key, label in parts.items() if key in omitted[1])
            lines.append(f"내 출생정보에서 확인하기 어려운 {missing}에 해당하는 부분을 빼고, 확인된 부분만 비교했어요.")
        elif omitted[0]:
            lines.append("태어난 시각이나 절기가 바뀌는 시점에 따라 달라지는 부분은 빼고, 확인된 부분만 비교했어요.")
    lines.append("이 풀이는 관계의 미래를 예측하지 않아요.")
    return {"ok": True, "computed": True, "text": "\n\n".join(lines)}
