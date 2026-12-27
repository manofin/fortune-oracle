"""Public chart projections. New engine fields require explicit opt-in."""

from hermes_ext.harujido.dayun_report import BRANCH_KOREAN, STEM_KOREAN
from hermes_ext.harujido.natal_pillars import is_valid_pillar
from hermes_ext.harujido.ziwei_report import ming_only_reading

from .time_frame import YEAR

_COMMON = ("schema_version", "rule_version", "status", "reason")
_PILLAR = ("pillar", "pillar_korean", "stem", "branch", "stem_element", "branch_element", "ten_god")
_PERIOD = ("index", "order", "is_current")
_DATES = ("start_date", "end_date")
_MING = (
    "order", "id", "name", "hanja", "domain", "branch_index", "branch", "branch_korean",
    "ganzhi", "ganzhi_korean", "is_body_palace", "is_empty",
    "daxian_age_from", "daxian_age_to", "daxian_ganzhi",
    "daxian_ganzhi_korean", "is_current_daxian",
)
_STAR = ("hanja", "korean", "brightness", "brightness_label", "sihua")
_NATAL_MARKER_RULE = (
    "id", "status", "label", "hanja", "reference_position", "reference_positions",
    "reference_branch", "reference_stem", "reference_pillar", "target_kind", "target_branch",
    "target_stem",
)
_NATAL_MARKER_EVIDENCE = (
    "position", "positions", "branch", "branches", "stem", "stems", "reference_position",
    "reference_stem", "kind", "adjacent", "pillar",
)
_NATAL_RELATION_COVERAGE = (
    "expected_positions", "available_positions", "missing_positions", "invalid_positions", "complete",
)
_NATAL_RELATION_ITEM = (
    "id", "row", "group", "kind", "label", "short_label",
    "positions", "chars", "chars_korean", "summary",
)
_NATAL_RELATION_LISTS = ("positions", "chars", "chars_korean")
_PREVIEW_VERSION = "premium-intro-v2"
_PREVIEW_TITLE = "대운 정밀 풀이 미리보기"
_PREVIEW_UNAVAILABLE = "대운 미리보기에 사용할 계산 결과가 없습니다."
_PREVIEW_INPUT_REQUIRED = "출생시각과 성별이 있어야 대운 미리보기를 계산할 수 있습니다."
_PREVIEW_SHICHEN_BOUNDARY = "시진 안에 절입이 있어 대운 미리보기를 보류했어요."
_NO_CURRENT_DAYUN = "기준 연도에 해당하는 대운 구간이 없습니다."


def _fields(source, names):
    return {key: source[key] for key in names if key in source}


def _qimen_values(source, names, *, lists=()):
    # A structural value may acquire an attached reading in a future engine.
    # Only primitive values are part of the free v1 contract.
    public = {key: value for key, value in _fields(source, names).items()
              if type(value) in (str, int)}
    for key, item_type in lists:
        items = source.get(key)
        if isinstance(items, list):
            public[key] = [item for item in items if type(item) is item_type]
    return public


def free_qimen_now(report):
    """Expose only the calculation basis and structural values of a ready board."""
    public = _qimen_values(report, (
        "schema_version", "rule_version", "status", "basis_note",
        "reference_time_kst", "next_shichen_start_kst",
    ))
    if report["status"] != "ready":
        public.update(_qimen_values(report, ("error_code", "reason")))
        return public
    public.update(_qimen_values(report, (
        "solar_term_source", "dun", "ju", "yuan", "jie_qi", "pai_ju", "xun_shou",
        "zhi_fu_star", "zhi_fu_palace", "zhi_shi_door", "zhi_shi_palace",
        "horse_branch", "horse_palace",
    ), lists=(("void_branches", str), ("void_palaces", int))))
    pillars = report.get("four_pillars")
    if isinstance(pillars, dict):
        public["four_pillars"] = _qimen_values(pillars, ("year", "month", "day", "hour"))
    conventions = report.get("conventions")
    if isinstance(conventions, dict):
        public["conventions"] = _qimen_values(conventions, (
            "chart_type", "method", "plate", "center", "horse", "void",
        ), lists=(("deities", str),))
    return public


def _current_period(rows, index, fields):
    for row in rows:
        if row["is_current"] and row["index"] == index:
            return [_fields(row, fields)]
    return []


def free_solar_time_correction(correction):
    """Project the calculation basis for the owner of this browser session."""
    public = _fields(correction, (
        "applied", "reason", "civil_time", "true_solar_time", "longitude", "standard_meridian",
        "longitude_offset_minutes", "equation_of_time_minutes", "daylight_saving_minutes",
        "total_offset_minutes", "pillars_changed",
    ))
    changes = correction["pillar_changes"]
    public["pillar_changes"] = {key: _fields(changes[key], ("before", "after"))
                                for key in ("day", "hour") if key in changes}
    return public


def free_dayun(report):
    result = _fields(report, _COMMON + ("direction", "direction_label", "start_date", "start_age",
                                        "current_year", "current_index"))
    fields = _PILLAR + _PERIOD + ("start_year", "end_year", "age_from", "age_to")
    result["limits"] = [
        "대운은 절기 기반 정밀 계산(lunar-javascript, sect 2) 결과입니다.",
        "구간은 연도 단위이며 연 나이는 해당 연도에서 출생 연도를 뺀 값입니다.",
        "대운 시작일과 구간을 계산할 때 진태양시·경도 보정은 적용하지 않았습니다. 대운은 사건의 시기나 결과를 예측하지 않습니다.",
    ]
    result["cycles"] = _current_period(report["cycles"], report["current_index"], fields)
    result["summary"] = []
    if report["status"] == "ready":
        if not report["cycles"]:
            result.update(status="unavailable", reason="대운 구간 계산 결과가 없습니다.", current_index=None)
            return result
        start = report["start_date"] or f"{report['cycles'][0]['start_year']}년"
        result["summary"].append(f"대운 방향은 {report['direction_label']}이며 첫 대운은 "
                                 f"{start}(연 나이 {report['start_age']}세)에 시작합니다.")
        if not result["cycles"]:
            result["reason"] = _NO_CURRENT_DAYUN
            result["summary"].append(result["reason"])
    return result


def _single_line(value):
    return type(value) is str and bool(value.strip()) and value == value.strip() and value.splitlines() == [value]


def free_premium_intro(dayun, public_dayun, *, shichen_boundary=False):
    """Project the first paragraph of the PDF's dayun page."""
    intro = {
        "schema_version": 1, "rule_version": _PREVIEW_VERSION, "status": "unavailable",
        "title": _PREVIEW_TITLE, "paragraphs": [], "basis": "", "reason": _PREVIEW_UNAVAILABLE,
    }
    if shichen_boundary:
        intro["reason"] = _PREVIEW_SHICHEN_BOUNDARY
    elif public_dayun["status"] == "insufficient_input":
        intro["reason"] = _PREVIEW_INPUT_REQUIRED
    elif (public_dayun["status"] == "ready" and not public_dayun["cycles"]
          and public_dayun["current_index"] is None):
        intro["reason"] = _NO_CURRENT_DAYUN
    elif (public_dayun["status"] == "ready" and len(public_dayun["cycles"]) == 1
          and isinstance(dayun, dict)
          and type(dayun.get("schema_version")) is int and dayun["schema_version"] == 1
          and dayun.get("rule_version") == "dayun-display-v1"):
        summary = dayun.get("summary")
        if type(summary) is list and summary and _single_line(summary[0]):
            intro.update(status="ready", paragraphs=[summary[0]], reason="")
    return intro


def valid_premium_intro(intro):
    if (not isinstance(intro, dict) or set(intro) != set(_COMMON) | {"title", "paragraphs", "basis"}
            or type(intro["schema_version"]) is not int or intro["schema_version"] != 1
            or intro["rule_version"] != _PREVIEW_VERSION or intro["title"] != _PREVIEW_TITLE
            or intro["basis"] != "" or type(intro["paragraphs"]) is not list):
        return False
    paragraphs = intro["paragraphs"]
    if intro["status"] == "ready":
        return len(paragraphs) == 1 and _single_line(paragraphs[0]) and intro["reason"] == ""
    return (intro["status"] == "unavailable" and not paragraphs
            and intro["reason"] in (_PREVIEW_UNAVAILABLE, _PREVIEW_INPUT_REQUIRED,
                                    _PREVIEW_SHICHEN_BOUNDARY, _NO_CURRENT_DAYUN))


def _valid_months(months):
    return (type(months) is list and len(months) <= 12
            and all(type(month) is int and 1 <= month <= 12 for month in months)
            and len(set(months)) == len(months))


def _free_annual(annual):
    if not isinstance(annual, dict) or type(annual.get("year")) is not int or annual["year"] != YEAR:
        return None
    pillar, korean = annual.get("pillar"), annual.get("pillar_korean")
    if (type(pillar) is not str or not is_valid_pillar(pillar) or type(korean) is not str
            or korean != STEM_KOREAN[pillar[0]] + BRANCH_KOREAN[pillar[1]]):
        return None
    clash, harmony = annual.get("clash_months"), annual.get("harmony_months")
    if _valid_months(clash) and _valid_months(harmony):
        clash, harmony = list(clash), list(harmony)
    elif not ("clash_months" in annual and "harmony_months" in annual and clash is None and harmony is None):
        return None
    return {"year": YEAR, "pillar": pillar, "pillar_korean": korean,
            "clash_months": clash, "harmony_months": harmony}


def _valid_change_year(year):
    return type(year) is int and 1800 <= year <= 2200


def free_time_frame(dayun, public_dayun, annual, *, shichen_boundary=False):
    """Add one transition year and the localized annual contact month numbers."""
    next_year = None
    if not shichen_boundary and public_dayun["status"] == "ready" and public_dayun["cycles"]:
        current = public_dayun["cycles"][0]
        index, end = current.get("index"), current.get("end_year")
        if type(index) is int and _valid_change_year(end):
            for cycle in dayun["cycles"]:
                if type(cycle.get("index")) is int and cycle["index"] == index + 1:
                    start = cycle.get("start_year")
                    if _valid_change_year(start) and start > end:
                        next_year = start
                    break
    return {"next_change_year": next_year, "annual": _free_annual(annual)}


def cacheable_time_frame(frame):
    if not isinstance(frame, dict) or set(frame) != {"next_change_year", "annual"}:
        return False
    year, annual = frame["next_change_year"], frame["annual"]
    clean = _free_annual(annual)
    return (year is None or _valid_change_year(year)) and clean is not None and clean == annual


def free_seun(report):
    result = _fields(report, _COMMON + ("as_of", "current_month_index"))
    result["limits"] = [
        "세운·월운은 입춘·절기 기반 정밀 계산(lunar-javascript) 결과입니다.",
        "기간은 중국 표준시(UTC+8)의 절입일 기준으로, 현지 절입 날짜와 하루 차이가 날 수 있습니다.",
        "세운·월운의 절입일을 계산할 때 진태양시·경도 보정은 적용하지 않았습니다. 세운·월운은 사건의 시기나 결과를 예측하지 않습니다.",
        "통합 성향 리포트에는 대운·세운을 쓰지 않습니다.",
    ]
    year = report["seun"]
    result["seun"] = _fields(year, _PILLAR + _DATES + ("year",)) if year else None
    result["months"] = _current_period(report["months"], report["current_month_index"],
                                       _PILLAR + _DATES + _PERIOD + ("label",))
    result["summary"] = ([f"{year['year']}년 세운은 입춘부터 다음 입춘 전날까지 "
                          f"{year['pillar']}({year['pillar_korean']})입니다."] if year else [])
    return result


ZIWEI_SOLAR_BASIS = "iztro_12palaces_true_solar_time"


def ziwei_clock_limits(basis):
    if basis.startswith(ZIWEI_SOLAR_BASIS):
        return [
            "명궁의 배치·주성·대한은 iztro 양력→음력 변환과 진태양시 보정 시각 계산 결과입니다.",
            "밝기(묘왕리함)는 《자미두수전서》 권2 묘왕표 기준이며 진태양시 보정 후 야자시(23:00~23:59)는 익일 자시로 계산합니다.",
            ("입력 출생지의 진태양시·경도 보정과 당시 서머타임을 반영했습니다."
             if "서머타임" in basis else "입력 출생지의 진태양시·경도 보정을 적용했습니다."),
        ]
    return [
        "명궁의 배치·주성·대한은 iztro 양력→음력 변환과 현지 민간시 계산 결과입니다.",
        "밝기(묘왕리함)는 《자미두수전서》 권2 묘왕표 기준이며 야자시(23:00~23:59)는 익일 자시로 계산합니다.",
        "진태양시·경도 보정은 적용하지 않았습니다.",
    ]


def free_ziwei(report):
    result = _fields(report, _COMMON + ("basis", "wuxing_ju", "wuxing_ju_korean", "ming_branch",
                                        "ming_branch_korean", "reference_date", "nominal_age"))
    # Keep formations paid even if shared metadata fields expand. A rule's
    # status alone can disclose a star in another palace.
    result.pop("formations", None)
    basis = str(result.get("basis") or "")
    if basis.startswith(ZIWEI_SOLAR_BASIS):
        result["basis"] = ZIWEI_SOLAR_BASIS + (" (당시 서머타임 적용 기간)" if "서머타임" in basis else "")
    elif "basis" in result:
        result["basis"] = "iztro_12palaces_civil_clock"
    result["limits"] = [
        *ziwei_clock_limits(basis),
        "대한 나이 구간은 허세 기준입니다. 태어난 해를 1세로 세고 음력 설마다 1세 증가합니다.",
        "명궁 풀이는 전통적 해석이며 외모·질병·사건을 예측하지 않습니다.",
    ]
    result["palaces"] = []
    for palace in report["palaces"]:
        if palace["id"] == "ming":
            ming = _fields(palace, _MING)
            ming["main_stars"] = [_fields(star, _STAR) for star in palace["main_stars"]]
            ming["reading"] = ming_only_reading(ming["main_stars"])
            result["palaces"].append(ming)
            break
    return result


def free_natal_markers(markers):
    public = _fields(markers, ("schema_version", "rule_version"))
    public["coverage"] = _fields(markers["coverage"], (
        "expected_positions", "available_positions", "missing_positions", "invalid_positions", "complete",
    ))
    public["rules"] = []
    for rule in markers["rules"]:
        projected = _fields(rule, _NATAL_MARKER_RULE)
        projected["evidence"] = [_fields(item, _NATAL_MARKER_EVIDENCE) for item in rule["evidence"]]
        public["rules"].append(projected)
    return public


def free_natal_relations(relations):
    public = _fields(relations, ("schema_version", "rule_version"))
    coverage = relations["coverage"]
    public["coverage"] = {
        key: list(coverage[key]) if isinstance(coverage[key], list) else coverage[key]
        for key in _NATAL_RELATION_COVERAGE if key in coverage
    }
    items = []
    for item in relations["items"]:
        projected = _fields(item, _NATAL_RELATION_ITEM)
        for key in _NATAL_RELATION_LISTS:
            if key in projected and isinstance(projected[key], list):
                projected[key] = list(projected[key])
        items.append(projected)
    public["items"] = items
    return public


def free_natal_summary(summary):
    if summary is None:
        return None
    public = _fields(summary, ("schema_version", "rule_version", "headline", "disclaimer"))
    public["lines"] = []
    for line in summary["lines"]:
        row = _fields(line, ("id", "label", "text", "basis"))
        if line["id"] == "balance" and isinstance(line.get("detail"), str) and line["detail"].strip():
            row["detail"] = line["detail"]
        public["lines"].append(row)
    return public


def free_natal_marker_reading(reading):
    public = _fields(reading, ("schema_version", "rule_version"))
    summary = reading["summary"]
    public["summary"] = _fields(summary, ("headline", "text"))
    public["summary"]["parts"] = _fields(summary["parts"], ("bucket_lead", "pillar_focus", "action_closing"))
    public["groups"] = []
    for group in reading["groups"]:
        projected = _fields(group, ("id", "title"))
        items = []
        for item in group["items"]:
            row = _fields(item, ("id", "label", "pillar_label", "reading"))
            if isinstance(item.get("title"), str) and item["title"].strip():
                row["title"] = item["title"]
            items.append(row)
        projected["items"] = items
        public["groups"].append(projected)
    return public
