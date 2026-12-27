"""Explicit profile input; reuse the existing engines without gateway globals."""
from datetime import date, datetime, timedelta
from functools import lru_cache
import logging
import re

from hermes_ext.harujido.bazi_bridge import BaziInput, SHICHEN_HOURS, calculate_bazi_from_profile, shichen_boundary_notice
from hermes_ext.harujido.daily_reading import prepare_daily_reading, prepare_kline_reading
from hermes_ext.harujido.daily_fortune_engine import (
    build_personalized_daily, daily_display_lines, daily_display_sections,
)
from hermes_ext.harujido.bazi_relations import SAN_HE
from hermes_ext.harujido.compatibility import build_compatibility
from hermes_ext.harujido.dayun_report import BRANCH_KOREAN, STEM_KOREAN, build_dayun_report
from hermes_ext.harujido.natal_pillars import is_valid_pillar
from hermes_ext.harujido.new_year_monthly import day_branch_contacts, localize_seun
from hermes_ext.harujido.localization import local_today, reading_zone
from hermes_ext.harujido.seun_report import build_seun_report
from hermes_ext.harujido.natal_summary import build_natal_summary
from hermes_ext.harujido.yongshen import calculate_yongshen
from hermes_ext.harujido.natal_profile import build_natal_profile
from hermes_ext.harujido.natal_marker_narrative import build_natal_marker_reading
from hermes_ext.harujido.natal_markers import evaluate_natal_markers
from hermes_ext.harujido.natal_relations import evaluate_natal_relations
from hermes_ext.harujido.qimen_report import build_qimen_now_report
from hermes_ext.harujido.ziwei_bridge import calculate_ziwei_chart
from hermes_ext.harujido.ziwei_solar import resolve_ziwei_birth_clock
from hermes_ext.harujido.ziwei_report import build_ziwei_report

from .chart_boundary import (
    ZIWEI_SOLAR_BASIS, ziwei_clock_limits,
    free_dayun, free_natal_marker_reading, free_natal_markers, free_natal_relations,
    free_natal_summary, free_premium_intro,
    free_qimen_now, free_seun, free_solar_time_correction, free_time_frame, free_ziwei,
)
from .concern_preview import build_concern_preview
from .dday_copy import SCENARIO_CAUTIONS, SCENARIO_PRACTICES, ScenarioPractice
from .time_frame import YEAR, annual_contacts


LOGGER = logging.getLogger("harujido_web.service")


ZONE_LABELS = {"Asia/Seoul": "한국 시간", "Asia/Tokyo": "일본 시간",
               "America/New_York": "미국 동부 시간", "America/Los_Angeles": "미국 서부 시간",
               "Europe/London": "영국 시간"}
ZONE_VALUES = {label: zone for zone, label in ZONE_LABELS.items()}

FIELDS = {"birth_date", "birth_time", "display_name", "timezone", "gender"}
CALENDAR_FIELDS = {"birth_calendar", "birth_leap_month"}
LOCATION_FIELDS = {"birthplace_text", "latitude", "longitude"}
NON_STRING_FIELDS = {
    "latitude", "longitude", "birth_leap_month", "unknown_time", "use_true_solar_time", "solar_longitude",
}


class InvalidProfile(ValueError):
    def __init__(self, message, field=None):
        super().__init__(message)
        self.field = field


def _validate_birth_payload(payload, *, allow_location):
    """Ensure the request object has allowed keys, valid string types, and valid UTF-8."""
    accepted = FIELDS | CALENDAR_FIELDS | {"birth_time_precision", "unknown_time", "use_true_solar_time",
                                         "solar_longitude"}
    if allow_location is True:
        accepted |= LOCATION_FIELDS
    if not isinstance(payload, dict) or set(payload) - accepted:
        raise InvalidProfile("출생정보 입력 항목을 확인해 주세요.")
    if any(not isinstance(value, str) for key, value in payload.items() if key not in NON_STRING_FIELDS):
        raise InvalidProfile("입력값의 형식을 확인해 주세요.")
    try:
        for value in payload.values():
            if isinstance(value, str):
                value.encode("utf-8")
    except UnicodeEncodeError:
        raise InvalidProfile("입력값의 문자를 확인해 주세요.") from None


def _validate_birth_time(payload, profile):
    """Normalize unknown_time, HH:MM format, and optional shichen precision."""
    unknown_time = payload.get("unknown_time", False)
    if type(unknown_time) is not bool:
        raise InvalidProfile("출생시각 모름 여부를 확인해 주세요.", "birth_time")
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
    return clock


def _validate_birth_identity(profile, clock):
    """Validate nickname limits, IANA timezone, clock range, and gender."""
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


LUNAR_FIRST, LUNAR_LAST = "1900-01-01", "2050-11-18"


@lru_cache(maxsize=1)
def lunar_preview_table():
    """Public month starts for local previews. Never pass a user's date to this cache."""
    from korean_lunar_calendar import KoreanLunarCalendar

    # The same offline converter validates submissions. A year row contains the
    # leap month (0 for none) and the one-based solar day of each lunar month
    # start, relative to January 1. The final offset is exclusive.
    converter = KoreanLunarCalendar()
    rows = {}
    for year in range(int(LUNAR_FIRST[:4]), int(LUNAR_LAST[:4]) + 1):
        jan1 = date(year, 1, 1)
        starts = []
        leap = 0
        for month in range(1, 13):
            for intercalary in (False, True):
                if not converter.setLunarDate(year, month, 1, intercalary):
                    continue
                if intercalary:
                    leap = month
                starts.append((date.fromisoformat(converter.SolarIsoFormat()) - jan1).days + 1)
        rows[year] = (leap, starts)
    for year, (_, starts) in rows.items():
        if year + 1 in rows:
            starts.append((date(year + 1, 1, 1) - date(year, 1, 1)).days + rows[year + 1][1][0])
        else:
            starts.append(starts[-1] + int(LUNAR_LAST[-2:]))
    # Rows are in year order. Only the two range bounds need to be transmitted.
    return {"first": LUNAR_FIRST, "last": LUNAR_LAST, "years": list(rows.values())}


def _birth_today():
    """The birth forms use the Korean calendar day, including on UTC hosts."""
    return local_today(reading_timezone="Asia/Seoul")


def _validate_birth_date(payload, profile):
    """Validate solar/lunar calendar dates and Bazi clock consistency in timezone."""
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
        if not LUNAR_FIRST <= original <= LUNAR_LAST:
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
    if parsed_date > _birth_today():
        raise InvalidProfile("미래의 출생일은 입력할 수 없습니다.", "birth_date")
    profile.update(birth_calendar=calendar, birth_leap_month=leap, birth_date_input=original)
    if BaziInput(birth_date=profile["birth_date"], birth_time=profile["birth_time"],
                 timezone=profile["timezone"], gender=profile["gender"]).validate():
        raise InvalidProfile("해당 시간대에서 유효한 출생시각을 입력해 주세요.", "birth_time")


def _validate_birth_location(payload, profile):
    """Validate optional true-solar-time longitude and optional birth location."""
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


def validate_birth(payload, *, allow_location=False):
    _validate_birth_payload(payload, allow_location=allow_location)
    profile = {field: payload.get(field, "").strip() for field in FIELDS}
    clock = _validate_birth_time(payload, profile)
    _validate_birth_identity(profile, clock)
    _validate_birth_date(payload, profile)
    _validate_birth_location(payload, profile)
    profile.update(language="ko", birth_year=int(profile["birth_date"][:4]))
    return profile


def _valid_coordinate(value, limit):
    return type(value) in (int, float) and -limit <= value <= limit


def integrated(profile):
    """Natal report: no date forecasts, remote model, or additional persistence."""
    from hermes_ext.harujido.integrated_report import build_integrated_report
    return build_integrated_report(profile, include_personal_fact=True)


def qimen_now(now=None, *, pan_style="拆補"):
    return free_qimen_now(build_qimen_now_report(dt=now, pan_style=pan_style))


def daily(profile, day, now=None):
    from hermes_ext.harujido.bazi_runtime import reuse_runtime
    with reuse_runtime():
        result = prepare_daily_reading(profile, day=day, now=now)
    if result.get("kind") == "daily" and "sections" in result.get("reading", {}):
        result["sections"] = daily_display_sections(result["reading"])
    # The library's missing-profile hint mentions a Telegram command.
    if not profile:
        result["text"] = "계산 결과가 아님\n출생정보를 먼저 등록해 주세요."
    return result


def concern_preview(profile, payload, now=None):
    try:
        return build_concern_preview(profile, payload, now=now)
    except ValueError as exc:
        raise InvalidProfile(str(exc)) from exc


# Use the annual ten-god label from page 2, with separate copy for the free result.
_YEAR_KEYWORDS = {
    "비견": ("步 제걸음", "매주 무리 없이 해낼 분량을 정해 볼 때예요."),
    "겁재": ("分 품앗이", "함께하는 일의 준비와 뒷정리를 나눠 맡을 때예요."),
    "식신": ("芽 움트기", "한동안 덮어 둔 작업을 다시 펼쳐 볼 때예요."),
    "상관": ("改 고침", "두 번 하던 일을 한 번에 끝내도록 순서를 바꿔 볼 때예요."),
    "편재": ("擇 가림", "준비에 드는 시간까지 따져 제안을 고를 때예요."),
    "정재": ("節 줄임", "지난달에 쓰지 않은 유료 구독을 점검할 때예요."),
    "편관": ("先 먼저", "마감이 겹치는 일 중 먼저 끝낼 일을 정할 때예요."),
    "정관": ("結 갈무리", "다음 사람에게 넘길 자료를 목록으로 정리할 때예요."),
    "편인": ("觀 견주기", "같은 일을 다르게 본 두 사람의 의견을 비교할 때예요."),
    "정인": ("習 익힘", "최근에 배운 방법을 하던 일에 써 볼 때예요."),
}


def _keyword_period(day_branch, seun):
    """Pick the same 일지 합 as the free annual card and the PDF's Korean solar calendar."""
    try:
        months = localize_seun(seun)["months"]
    except (ValueError, OverflowError):
        return None
    matches = []
    for i, (raw, month) in enumerate(zip(seun["months"], months, strict=True)):
        if month["branch"] != month["pillar"][1]:
            return None
        # A shift from the bridge's UTC+8 calendar to KST can only advance a date by one day.
        for field in ("start_date", "end_date"):
            shift = date.fromisoformat(month[field]) - date.fromisoformat(raw[field])
            if shift.days not in (0, 1):
                return None
        _, harmony = day_branch_contacts(day_branch, month["branch"])
        if harmony:
            matches.append(i)
    if len(matches) != 1:
        return None
    index, = matches
    month = months[index]
    start = date.fromisoformat(month["start_date"])
    end = date.fromisoformat(month["end_date"])
    end_year = f"{end.year}년 " if start.year != end.year else ""
    period = f"{start.year}년 {start.month}월 {start.day}일부터 {end_year}{end.month}월 {end.day}일까지"
    # The next boundary after 소한 is the following year's 입춘.
    next_term = months[(index + 1) % len(months)]["term"]
    pair = f"{BRANCH_KOREAN[day_branch]}·{BRANCH_KOREAN[month['branch']]}"
    basis = (f"태어난 날과 그달의 둘째 글자가 짝을 이루는 시기(육합, {pair})를 골랐어요. "
             f"한국 시간으로 {month['term']}부터 {next_term} 전날까지예요.")
    return period, basis


def new_year_keyword(payload):
    if (not isinstance(payload, dict) or "birth_date" not in payload
            or set(payload) - ({"birth_date"} | CALENDAR_FIELDS)):
        raise InvalidProfile("생년월일과 달력 정보만 입력해 주세요.")
    profile = validate_birth(payload)
    # As in the PDF builder, choose a day safely inside the first solar month.
    reference = f"{YEAR}-02-06"
    chart = calculate_bazi_from_profile(profile, reference_date=reference)
    if (chart.ok is not True or not isinstance(chart.eight_char, dict)
            or not is_valid_pillar(chart.eight_char.get("day"))):
        return None
    report = build_seun_report(chart.eight_char, chart.seun, reference)
    if report["status"] != "ready":
        return None
    annual = report["seun"]
    name = annual["ten_god"]
    if annual["year"] != YEAR or annual["pillar"] != "丁未" or name not in _YEAR_KEYWORDS:
        return None
    day = chart.eight_char["day"]
    timing = _keyword_period(day[1], chart.seun)
    if timing is None:
        return None
    period, basis = timing
    keyword, action = _YEAR_KEYWORDS[name]
    # Keep the existing wire key for clients that already render "question".
    return {"keyword": keyword, "question": f"{period}는 {action}",
            "basis": f"태어난 날의 첫 글자가 ‘{STEM_KOREAN[day[0]]}’일 때 정미년의 ‘정’은 ‘{name}’에 해당해요. {basis}"}


_SUNDIAL_FIELDS = {"birth_date", "birth_time", "timezone", "solar_longitude"}


def sundial(payload):
    """Compare one birth on the civil and true solar clocks without saving either."""
    if (not isinstance(payload, dict) or _SUNDIAL_FIELDS - set(payload)
            or set(payload) - (_SUNDIAL_FIELDS | CALENDAR_FIELDS)):
        raise InvalidProfile("생년월일, 태어난 시각, 도시를 모두 입력해 주세요.")
    profile = validate_birth({**payload, "use_true_solar_time": True})
    if not profile["birth_time"]:
        raise InvalidProfile("태어난 시각을 입력해 주세요.", "birth_time")
    result = calculate_bazi_from_profile(profile)
    if result.ok is not True or not isinstance(result.eight_char, dict):
        return None
    evidence = result.solar_time_correction
    after = {"day": result.eight_char.get("day"), "hour": result.eight_char.get("time")}
    if not evidence or evidence["applied"] is not True or not all(map(is_valid_pillar, after.values())):
        return None
    before = {key: evidence["pillar_changes"].get(key, {}).get("before", value) for key, value in after.items()}

    def face(moment, pillars):
        clock = datetime.fromisoformat(moment)
        return {"time": clock.strftime("%H:%M"), "hour": BRANCH_KOREAN[pillars["hour"][1]],
                **{f"{key}_pillar": STEM_KOREAN[pillar[0]] + BRANCH_KOREAN[pillar[1]]
                   for key, pillar in pillars.items()}}

    civil, solar = evidence["civil_time"], evidence["true_solar_time"]
    return {
        "clock": face(civil, before), "sundial": face(solar, after),
        "day_shift": (date.fromisoformat(solar[:10]) - date.fromisoformat(civil[:10])).days,
        "offsets": {"longitude": evidence["longitude_offset_minutes"],
                    "equation": evidence["equation_of_time_minutes"],
                    "daylight": -evidence["daylight_saving_minutes"],
                    "total": evidence["total_offset_minutes"]},
        "standard_meridian": evidence["standard_meridian"],
    }


def solar_comparison(profile, payload):
    """Calculate only the alternate clock on a copy of the saved civil birth."""
    if (not profile.get("birth_time") or profile.get("birth_time_precision", "exact") != "exact"
            or not isinstance(payload, dict) or set(payload) != {"solar_longitude"}):
        raise InvalidProfile("정확한 출생시각과 경도를 확인해 주세요.")
    alternate = profile.copy()
    _validate_birth_location({"use_true_solar_time": True, **payload}, alternate)
    result = calculate_bazi_from_profile(alternate)
    if result.ok is not True or not result.eight_char:
        return {"ok": False}
    return {"ok": True, "pillars": {key: result.eight_char.get(key) for key in ("day", "time")},
            "solar_time_correction": free_solar_time_correction(result.solar_time_correction)}


def chart(profile, now=None):
    today = local_today(profile, now=now)
    result = calculate_bazi_from_profile(profile, reference_date=today.isoformat())
    if result.ok is not True or not result.eight_char or not result.elements:
        return {"ok": False, "computed": False, "text": "계산 결과가 아님\n팔자 계산을 완료하지 못했습니다. 출생정보를 확인해 주세요."}
    ziwei_raw = None
    clock = None
    if profile.get("birth_time") and profile.get("gender") in ("male", "female"):
        try:
            clock = resolve_ziwei_birth_clock(
                profile["birth_date"], profile["birth_time"], timezone_name=profile.get("timezone") or "Asia/Seoul",
                longitude=profile.get("solar_longitude"), use_true_solar_time=profile.get("use_true_solar_time"),
                birth_time_precision=profile.get("birth_time_precision", "exact"),
            )
            ziwei_raw = calculate_ziwei_chart(
                birth_date=clock["effective_birth_date"],
                birth_time=clock["effective_birth_time"],
                gender=profile["gender"],
                target_date=today.isoformat(),
            )
        except Exception as exc:
            # Never log exception strings or profile inputs; record only the exception class.
            LOGGER.warning("harujido-web: ziwei calculation failed (%s)", type(exc).__name__)
            ziwei_raw = None
    dayun = build_dayun_report(result.eight_char, result.dayun, profile.get("birth_date"),
                               profile.get("gender"), current_year=today.year)
    seun = build_seun_report(result.eight_char, result.seun, today.isoformat())
    ziwei = build_ziwei_report(ziwei_raw, birth_date=profile.get("birth_date"),
                               birth_time=profile.get("birth_time"), gender=profile.get("gender"),
                               reference_date=today.isoformat())
    if clock and clock["applied"] and ziwei.get("status") == "ready":
        ziwei["basis"] = ZIWEI_SOLAR_BASIS
        if clock["dst_notice"]:
            ziwei["basis"] += " (" + clock["dst_notice"]["message"] + ")"
        ziwei["limits"][:3] = ziwei_clock_limits(ziwei["basis"])
    free = {"dayun": free_dayun(dayun), "seun": free_seun(seun), "ziwei": free_ziwei(ziwei)}
    notice = {}
    warnings = result.warnings
    boundary_notice = shichen_boundary_notice(result.time_basis)
    if boundary_notice:
        notice["shichen_boundary_notice"] = boundary_notice
        warnings = [*warnings, boundary_notice]
    natal_profile = build_natal_profile(result.eight_char)
    natal_markers = evaluate_natal_markers(result.eight_char)
    natal_relations = evaluate_natal_relations(result.eight_char)
    confirmed = {key: result.eight_char[key] for key in natal_markers["coverage"]["available_positions"]}
    summary = build_natal_summary(confirmed, natal_profile, natal_markers, calculate_yongshen(confirmed))
    return {"ok": True, "computed": True, "pillars": result.eight_char,
            "solar_time_correction": free_solar_time_correction(result.solar_time_correction),
            "elements": result.elements, "warnings": warnings, **notice,
            "natal_summary": free_natal_summary(summary),
            "natal_profile": natal_profile,
            "natal_markers": free_natal_markers(natal_markers),
            "natal_relations": free_natal_relations(natal_relations),
            "natal_marker_reading": free_natal_marker_reading(build_natal_marker_reading(natal_markers)),
            **free,
            "time_frame": free_time_frame(dayun, free["dayun"], annual_contacts(result.eight_char.get("day")),
                                          shichen_boundary=bool(boundary_notice)),
            "premium_intro": free_premium_intro(dayun, free["dayun"], shichen_boundary=bool(boundary_notice)),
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
    except Exception as exc:
        LOGGER.warning("harujido-web: dated reading calculation failed (%s)", type(exc).__name__)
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
    except Exception as exc:
        LOGGER.warning("harujido-web: compatibility calculation failed (%s)", type(exc).__name__)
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
        lines.append("두 사람의 지지에서 육합이 보였어요. 첫날 가고 싶은 곳을 한 군데씩 적어 보세요. 같은 곳을 썼다면 거기서 여행을 시작해 볼까요?")
    if "삼합" in relations:
        lines.append("두 사람의 지지를 합쳐 보니 삼합이 보였어요. 한 사람이 숙소를 찾고 다른 사람이 가는 길을 알아본 뒤 한 일정에 모아 보세요.")
    if "육충" in relations:
        lines.append("두 사람의 지지에서 육충이 보였어요. 각자 떠나고 싶은 시각을 말하고, 다르면 둘 다 지킬 수 있는 시각을 골라 보세요.")
    if not lines:
        lines.append("비교한 지지에서 육합·삼합·육충이 보이지 않았어요. 각자 고른 곳을 지도에 찍고 두 곳 사이에 오가는 시간까지 살펴보세요.")

    element_action = {
        "same": "일간이 같은 오행이에요. 각자 짠 여행길을 지도에 그려 보고 두 길이 만나는 곳을 찾아보세요.",
        "output": "초대한 분의 일간 오행이 내 일간 오행을 생하는 관계예요. 초대한 분이 갈 곳을 고르면 거기까지 얼마나 걸리는지 찾아서 알려 주세요.",
        "input": "내 일간 오행이 초대한 분의 일간 오행을 생하는 관계예요. 가고 싶은 곳을 고른 뒤 초대한 분에게 “여기까지 얼마나 걸릴까요?” 하고 물어보세요.",
        "wealth": "초대한 분의 일간 오행이 내 일간 오행을 극하는 관계예요. 먼저 일정을 짜고 초대한 분에게 정해 둔 예산 안에서 다녀올 수 있을지 물어보세요.",
        "pressure": "내 일간 오행이 초대한 분의 일간 오행을 극하는 관계예요. 초대한 분이 일정을 짰다면 드는 비용을 더해 두 분이 정한 예산과 맞춰 보세요.",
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
