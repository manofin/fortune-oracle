"""Explicit profile input; reuse the existing engines without gateway globals."""
from datetime import date, timedelta
import re

from hermes_ext.harujido.bazi_bridge import BaziInput, SHICHEN_HOURS, calculate_bazi_from_profile, shichen_boundary_notice
from hermes_ext.harujido.daily_reading import prepare_daily_reading, prepare_kline_reading
from hermes_ext.harujido.daily_fortune_engine import (
    build_personalized_daily, daily_display_lines, daily_display_sections,
)
from hermes_ext.harujido.bazi_relations import SAN_HE
from hermes_ext.harujido.compatibility import build_compatibility
from hermes_ext.harujido.dayun_report import build_dayun_report
from hermes_ext.harujido.localization import local_today, reading_zone
from hermes_ext.harujido.seun_report import build_seun_report
from hermes_ext.harujido.natal_summary import build_natal_summary
from hermes_ext.harujido.yongshen import calculate_yongshen
from hermes_ext.harujido.natal_profile import build_natal_profile
from hermes_ext.harujido.natal_marker_narrative import build_natal_marker_reading
from hermes_ext.harujido.natal_markers import evaluate_natal_markers
from hermes_ext.harujido.qimen_report import build_qimen_now_report
from hermes_ext.harujido.ziwei_bridge import calculate_ziwei_chart
from hermes_ext.harujido.ziwei_report import build_ziwei_report

from .chart_boundary import (
    free_dayun, free_natal_marker_reading, free_natal_markers, free_natal_summary, free_qimen_now, free_seun,
    free_solar_time_correction, free_ziwei,
)
from . import premium_intro
from .concern_preview import build_concern_preview


ZONE_LABELS = {"Asia/Seoul": "한국 시간", "Asia/Tokyo": "일본 시간",
               "America/New_York": "미국 동부 시간", "America/Los_Angeles": "미국 서부 시간",
               "Europe/London": "영국 시간"}
ZONE_VALUES = {label: zone for zone, label in ZONE_LABELS.items()}

FIELDS = {"birth_date", "birth_time", "display_name", "timezone", "gender"}
CALENDAR_FIELDS = {"birth_calendar", "birth_leap_month"}
LOCATION_FIELDS = {"birthplace_text", "latitude", "longitude"}
SCENARIO_PRACTICES = {
    "meeting": {
        "비견": ("만날 곳을 정할 때 가 보고 싶던 곳을 먼저 말해요.",
               "“여긴 조용해서 얘기 나누기 좋아요”처럼 고른 이유도 들려주세요."),
        "겁재": ("이번에도 같은 사람이 식당을 찾고 예약까지 맡는지 살펴요.",
               "지난번에 친구가 예약했다면 “이번엔 내가 할게” 하고 먼저 나서 보세요."),
        "식신": ("최근에 직접 만들거나 해 본 일이 있다면 근황을 물을 때 그 얘기를 꺼내요.",
               "사진이나 기록이 있다면 가장 오래 손이 간 부분을 짚어 보세요."),
        "상관": ("마주 앉아 묻고 답하기만 한다면 나란히 걸어 봐요.",
               "눈에 띈 가게 앞에서 “여기 들어가 볼까요?” 하고 말을 건네 보세요."),
        "편재": ("만날 곳을 고를 때는 헤어진 뒤 각자 집에 갈 길도 봐요.",
               "후보를 두 곳쯤 놓고 각자 집에 가는 데 시간이 얼마나 걸리는지 살펴보세요."),
        "정재": ("함께 낸 비용이 있다면 같이 쓴 몫과 각자 쓴 몫을 구분해요.",
               "영수증이 있다면 함께 보며 어떻게 나눌지 물어보세요."),
        "편관": ("약속에 늦으면 도착 시각부터 알려요.",
               "친구가 벌써 도착했다면 “먼저 들어가 있을래?” 하고 물어보세요."),
        "정관": ("‘역 앞’에서 만나기로 했다면 어느 출구인지도 정해요.",
               "만날 출구 번호와 그 앞에 보이는 가게 이름을 함께 보내세요."),
        "편인": ("“또 보자”가 다시 만나자는 뜻인지, 헤어질 때 건넨 인사인지 헷갈릴 때가 있어요.",
               "다시 만나자는 뜻인지 알고 싶다면 “다음에 언제 볼까요?” 하고 물어보세요."),
        "정인": ("지난번에 친구가 준비하던 일이 있다면 그 얘기부터 꺼내요.",
               "“그때 말한 일은 어떻게 됐어?” 하고 안부를 건네 보세요."),
    },
    "exam": {
        "비견": ("모범 답안을 펼치기 전에 내 힘으로 마지막 줄까지 써요.",
               "두 답을 나란히 놓고 내 풀이에만 있는 근거를 표시해 보세요."),
        "겁재": ("같은 문제를 각자 풀고 답안지를 바꿔 읽어요.",
               "답이 같아도 풀이가 갈린 줄이 있다면 그 대목을 서로 설명해 보세요."),
        "식신": ("외운 뜻을 내 주변에서 찾은 예로 풀어내요.",
               "왜 그 예가 들어맞는지 책을 덮고 소리 내어 말해 보세요."),
        "상관": ("설명이 길어지면 맨 끝에 쓴 결론을 첫 줄로 옮겨요.",
               "첫 줄을 뒷받침하지 않는 문장은 덜어내 보세요."),
        "편재": ("연습 문제를 고를 때 질문의 끝말을 눈여겨봐요.",
               "‘비교하라’는 문제라면 같은 점과 다른 점을 나눠 적어 보세요."),
        "정재": ("연습할 땐 마지막 답을 쓴 시각도 적어 둬요.",
               "시간이 모자랐다면 같은 말을 두 번 쓴 곳부터 줄여 보세요."),
        "편관": ("같은 줄에서 또 막히면 다음 문제로 넘어가요.",
               "돌아와서 이어 풀 자리에 표시해 두세요."),
        "정관": ("정해진 답변 형식이나 발표 순서가 있다면 그대로 연습해요.",
               "안내문과 대조해 빠뜨린 항목이 있는지 살펴보세요."),
        "편인": ("익숙한 문제도 조건 하나를 바꾸면 같은 풀이가 어디까지 통하는지 보여요.",
               "원래 풀이에서 처음으로 막히는 줄을 짚고 이유를 말해 보세요."),
        "정인": ("책을 덮고 배운 내용을 말하다 막히면 거기서 멈춰요.",
               "말이 끊긴 곳의 앞뒤 두 문장만 다시 읽어 보세요."),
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
    from hermes_ext.harujido.integrated_report import build_integrated_report
    return build_integrated_report(profile)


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
