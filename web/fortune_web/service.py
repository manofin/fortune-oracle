"""Explicit profile input; reuse the existing engines without gateway globals."""
from datetime import date, timedelta
import re

from hermes_ext.fortune_oracle.bazi_bridge import BaziInput, SHICHEN_HOURS, calculate_bazi_from_profile, shichen_boundary_notice
from hermes_ext.fortune_oracle.daily_reading import prepare_daily_reading, prepare_kline_reading
from hermes_ext.fortune_oracle.daily_fortune_engine import (
    build_personalized_daily, daily_display_lines, daily_display_sections,
)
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
        "비견": ("만남에서 내 취향을 꺼내는 것도 대화의 시작이에요.",
               "가고 싶은 곳이 있다면 한 곳을 제안하고 상대가 끌리는 곳도 물어보세요."),
        "겁재": ("함께 정하는 약속에는 두 사람의 몫이 있어요.",
               "약속 준비가 한쪽에 몰렸다면 장소와 시간을 하나씩 나눠 정해 보세요."),
        "식신": ("작은 일상 이야기가 만남의 첫 화제가 될 수 있어요.",
               "첫마디가 어렵다면 최근에 웃었던 일을 짧게 들려주세요."),
        "상관": ("만남의 형식을 바꾸면 이야기를 나눌 자리도 달라져요.",
               "마주 앉는 게 어색하다면 나란히 걸으며 이야기하자고 해 보세요."),
        "편재": ("만날 장소를 고를 때는 서로의 동선도 살펴봐요.",
               "후보가 여럿이라면 둘 다 돌아가기 편한 곳부터 골라 보세요."),
        "정재": ("편하게 만날 수 있는 약속에는 현실적인 부담도 중요해요.",
               "만날 때마다 지출이 부담됐다면 “이번엔 커피 한 잔 들고 걸을까?” 하고 제안해 보세요."),
        "편관": ("만남을 앞두고 긴장된다면 대화 사이에 여유를 둬도 좋아요.",
               "침묵이 신경 쓰인다면 다음 질문을 서두르지 말고 상대의 말을 기다려 보세요."),
        "정관": ("약속의 기준을 맞춰 두면 만남을 준비하기 편해요.",
               "만나는 곳이 모호하다면 눈에 잘 띄는 입구 하나를 정해 알려 주세요."),
        "편인": ("서로 다르게 본 장면도 만남의 이야깃거리가 돼요.",
               "뜻밖의 대답을 들었다면 어떤 점이 그렇게 느껴졌는지 물어보세요."),
        "정인": ("지난 대화를 떠올리면 만남에서 이어 갈 이야기가 생겨요.",
               "전에 들은 이야기가 궁금하다면 요즘은 어떤지 가볍게 물어보세요."),
    },
    "exam": {
        "비견": ("시험이나 발표 준비는 혼자 해 볼 분량부터 정해 봐요.",
               "연습을 시작한다면 도움 없이 한 문제를 풀거나 첫 문단을 말해 보세요."),
        "겁재": ("함께 연습한다면 질문과 답변을 나눠 맡아 봐요.",
               "연습 상대가 있다면 서로 질문 하나씩을 내고 답을 들어 보세요."),
        "식신": ("준비한 내용을 소리 내어 설명하는 것도 복습이 돼요.",
               "개념을 익혔다면 자료를 덮고 예시 하나를 말해 보세요."),
        "상관": ("연습이 막힐 때는 설명 순서를 바꿔 볼 수 있어요.",
               "답이 길어진다면 결론을 먼저 말하고 이유를 덧붙여 보세요."),
        "편재": ("준비할 자료가 여럿이라면 쓸 곳부터 살펴봐요.",
               "예제가 많다면 시험이나 발표 형식에 맞는 것부터 골라 보세요."),
        "정재": ("시험이나 발표를 준비할 때는 연습 시간도 나눠 쓸 수 있어요.",
               "준비 시간이 빠듯하다면 복습할 분량을 줄이고 마지막 점검 시간을 남겨 보세요."),
        "편관": ("긴장될 때는 시험이나 발표의 첫 단계에 집중해 봐요.",
               "시작이 부담스럽다면 첫 문제나 첫 문장만 시간을 재고 연습해 보세요."),
        "정관": ("시험이나 발표의 안내문은 준비 범위를 정하는 기준이에요.",
               "안내문이 있다면 제한 시간과 답변 형식을 표시해 두세요."),
        "편인": ("낯선 질문도 익숙한 예와 연결해 연습할 수 있어요.",
               "어려운 개념이 있다면 다른 예시에 대입해 설명해 보세요."),
        "정인": ("복습할 때는 기억한 내용과 원문을 차분히 대조해 봐요.",
               "헷갈리는 대목이 있다면 기억나는 대로 적고 자료에서 확인해 보세요."),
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
    if not 1800 <= parsed_date.year <= 2100:
        raise InvalidProfile("지원하는 양력 범위는 1800년부터 2100년까지입니다.", "birth_date")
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
    # Engine prose, charts and individual matches contain private natal data.
    # Only the presence of each cross-chart relation selects the public reading.
    relations = {match["relation"] for match in result["cross_relations"]}
    lines = []
    if "육합" in relations:
        lines.append("두 사람의 지지를 비교했을 때 육합이 보였어요. 전통적으로 서로 어울리는 조합으로 읽어요. "
                     "함께할 때 자연스럽게 손발이 맞았던 순간을 하나씩 떠올려 보세요.")
    if "육충" in relations:
        lines.append("두 사람의 지지를 비교했을 때 육충이 보였어요. 전통적으로 서로 다른 방향이 만나는 조합으로 읽어요. "
                     "의견이 다를 때 각자 생각할 시간이 얼마나 필요한지 이야기해 보세요.")
    if not lines:
        lines.append("비교한 두 사람의 지지에서는 육합이나 육충이 보이지 않았어요. "
                     "서로 편안함을 느끼는 일상의 습관을 하나씩 나눠 보세요.")
    lines.append("육합과 육충은 사주에서 두 사람을 비교하는 한 가지 기준이에요. 관계의 미래를 예측하는 풀이는 아니에요.")
    return {"ok": True, "computed": True, "text": "\n\n".join(lines)}
