#!/usr/bin/env python3
"""Build the /samples "같은 상황, 다른 사주" block from the real engine (issue #20).

Two invented adults face the same dilemma on the same reference date. Every
pillar, ten god, period, palace and star in the block is calculated here by the
repository's own modules (bazi_bridge, natal_profile, natal_markers, yongshen,
dayun_report, seun_report, ziwei_report, plus service.chart for the free
chapter). Western Mercury positions are included when the local Skyfield/DE440s backend
is available. The committed example is generated with no kernel installed.

The only text this script writes itself is labels and the clearly marked
``issue20-dilemma-lens-v1`` rule table, which maps already calculated ten-god
groups to reflection prompts. It never predicts an outcome or tells the reader
to quit or stay.

The block lives between two comment markers in
``web/fortune_web/static/samples.html``:

    python scripts/build_fortune_web_sample_comparison.py --check   # committed block == engine output
    python scripts/build_fortune_web_sample_comparison.py --write   # regenerate the block in place

The Node bridges need ``npm ci --prefix plugins/hermes_ext/fortune_oracle/scripts``.
"""
from __future__ import annotations

import argparse
import difflib
import html
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SAMPLES = REPO / "web/fortune_web/static/samples.html"
START = "<!-- sample-comparison:start"
END = "<!-- sample-comparison:end -->"
ANCHOR = '    <section class="sample-footer-notes"'
INDENT = "    "

REFERENCE_DATE = "2026-12-07"  # same 기준일 as the ‘하루’ sample above it
NOW = datetime(2026, 12, 7, 3, 0, tzinfo=timezone.utc)  # 2026-12-07 12:00 KST
TIMEZONE = "Asia/Seoul"
DILEMMA = "지금 직장에서 역할을 넓힐지, 이직을 준비할지 고민 중입니다."

# Invented adults. The birth data exists only for this sample; no real person.
CHARACTERS = (
    {"key": "A", "nickname": "누리", "birth_date": "1987-02-25", "birth_time": "08:00",
     "gender": "female", "gender_label": "여성"},
    {"key": "B", "nickname": "다온", "birth_date": "1991-08-30", "birth_time": "16:20",
     "gender": "male", "gender_label": "남성"},
)

GROUPS = ("비겁", "식상", "재성", "관성", "인성")
SHENG = {"목": "화", "화": "토", "토": "금", "금": "수", "수": "목"}
KE = {"목": "토", "화": "금", "토": "수", "금": "목", "수": "화"}
POS_LABEL = {"year": "년주", "month": "월주", "day": "일주", "time": "시주"}
POSITIONS = ("time", "day", "month", "year")  # traditional right-to-left order
SCENE_PALACES = ("career", "wealth", "travel")

# ---------------------------------------------------------------------------
# 주제 연결 규칙 (written by this script, NOT engine output).
# Inputs are calculated ten gods / groups only; outputs are reflection prompts.
# The same table applies to both people.
# ---------------------------------------------------------------------------
RULE_VERSION = "issue20-dilemma-lens-v1"
PERIOD_LENS = {
    "비견": "역할을 넓히든 옮기든, 내가 맡고 싶은 몫을 내 기준으로 먼저 적어 보는 시기로 연결합니다.",
    "겁재": "같은 자리를 두고 겹치는 사람·자원이 있는지, 나눌 몫과 경쟁 구도를 먼저 확인하는 시기로 연결합니다.",
    "식신": "지금 자리에서 만든 결과물을 쌓아 두는 시기로 연결합니다. 결정 전에 보여 줄 수 있는 것을 늘립니다.",
    "상관": "익숙한 방식을 바꿔 보고 싶은 마음이 커지는 시기로 연결합니다. 바꾸고 싶은 것을 지금 자리에서 작게 먼저 시험해 볼 수 있는지 봅니다.",
    "편재": "바깥 기회가 여러 방향에서 눈에 띄는 시기로 연결합니다. 기회마다 금액·기간·조건을 같은 표에 적어 비교합니다.",
    "정재": "생활 기반과 고정 계획을 점검하는 시기로 연결합니다. 결정이 지출·시간표에 주는 변화부터 적습니다.",
    "편관": "책임과 압박이 커지는 장면을 다루는 시기로 연결합니다. 늘어나는 일 가운데 먼저 끝낼 하나를 고릅니다.",
    "정관": "맡은 역할과 평가 기준이 선명해지는 시기로 연결합니다. 넓힐 역할의 범위와 기준을 문서로 확인합니다.",
    "편인": "새 정보를 파고드는 시기로 연결합니다. 조사 주제를 하나로 좁히고 조사 기간의 끝을 정합니다.",
    "정인": "배움·자격을 생활에 붙이는 시기로 연결합니다. 결정에 필요한 학습 하나를 고르고 조언을 구할 사람을 정합니다.",
}
FAVORABLE_LENS = {  # group the rule-based 용신 marks as 보완
    "비겁": ("내 몫·기준을 스스로 세우는 쪽을 보완으로 읽습니다.", "‘내가 맡고 싶은 몫’ 한 문장을 먼저 씁니다."),
    "식상": ("생각을 결과물로 내보내는 쪽을 보완으로 읽습니다.", "보여 줄 결과물 1건을 마감일과 함께 정합니다."),
    "재성": ("조건·자원을 구체적으로 다루는 쪽을 보완으로 읽습니다.", "보수·기간·조건을 한 표에 적습니다."),
    "관성": ("역할·책임·기준의 틀을 보완으로 읽습니다.", "넓힐 역할의 범위·권한·평가 기준을 문서로 확인합니다."),
    "인성": ("배움·조언을 보완으로 읽습니다.", "결정에 필요한 학습 1개와 조언 구할 사람 1명을 정합니다."),
}
CAUTION_LENS = {  # group whose element the rule marks as 평균보다 강해 주의
    "비겁": ("내 방식과 비교·경쟁에 힘이 쏠릴 수 있다고 읽습니다.", "동료와의 비교만으로 결정하지 않습니다."),
    "식상": ("바꾸려는 마음이 약속보다 앞설 수 있다고 읽습니다.", "불만을 표현하는 것으로 결정을 대신하지 않습니다."),
    "재성": ("조건 계산이 다른 기준을 덮을 수 있다고 읽습니다.", "숫자 외 기준 하나를 함께 적습니다."),
    "관성": ("책임을 모두 떠안는 쪽으로 기울 수 있다고 읽습니다.", "기준 확인 없이 새 역할을 전부 수락하지 않습니다."),
    "인성": ("준비·자료 수집에 머물 수 있다고 읽습니다.", "조사 기간의 상한을 정하고 그 뒤에는 한 가지를 실행합니다."),
}

CHAPTERS = (  # same titles as the representative product outline above
    ("01", "서장, 지금 계산된 시기 세 가지"),
    ("02", "주제에 맞춰 원국 근거 다시 읽기"),
    ("03", "생활 장면과 확인 질문"),
    ("04", "실천 방향과 멈출 지점"),
    ("05", "근거·범위·다음에 확인할 것"),
)
CONFIDENCE = {"rule_based_low": "낮음(규칙 기반 참고)"}
BLOCK_LABEL = {"calc": "계산값", "trad": "전통 해석", "refl": "성찰 제안", "scope": "범위"}


# ---------------------------------------------------------------------------
# Engine calls
# ---------------------------------------------------------------------------
def bootstrap() -> None:
    for path in (str(REPO / "web"), str(REPO / "plugins")):
        if path not in sys.path:
            sys.path.insert(0, path)


def element_group(day_element: str, element: str) -> str:
    if element == day_element:
        return "비겁"
    if SHENG[day_element] == element:
        return "식상"
    if KE[day_element] == element:
        return "재성"
    if KE[element] == day_element:
        return "관성"
    return "인성"


def compute(character: dict) -> dict:
    bootstrap()
    from fortune_web import service
    from hermes_ext.fortune_oracle.bazi_bridge import calculate_bazi_from_profile
    from hermes_ext.fortune_oracle.bazi_reference import HEAVENLY_STEMS
    from hermes_ext.fortune_oracle.dayun_report import TEN_GOD_PRACTICE, TEN_GOD_REFLECTION, build_dayun_report
    from hermes_ext.fortune_oracle.natal_markers import evaluate_natal_markers
    from hermes_ext.fortune_oracle.natal_profile import build_natal_profile
    from hermes_ext.fortune_oracle.seun_report import MONTH_PRACTICE, build_seun_report
    from hermes_ext.fortune_oracle.yongshen import calculate_yongshen
    from hermes_ext.fortune_oracle.ziwei_bridge import calculate_ziwei_chart
    from hermes_ext.fortune_oracle.ziwei_report import build_ziwei_report

    profile = service.validate_birth({
        "birth_date": character["birth_date"], "birth_time": character["birth_time"],
        "gender": character["gender"], "timezone": TIMEZONE,
        "display_name": f"가상 인물 {character['key']}"})
    # Chapter 01 uses exactly what the free /api/chart path returns.
    free_chart = service.chart(profile, now=NOW)
    if free_chart.get("ok") is not True:
        raise RuntimeError(f"free chart failed for {character['key']}")

    bazi = calculate_bazi_from_profile(profile, reference_date=REFERENCE_DATE)
    if bazi.ok is not True:
        raise RuntimeError(f"bazi calculation failed for {character['key']}")
    eight = bazi.eight_char
    ziwei_raw = calculate_ziwei_chart(birth_date=profile["birth_date"], birth_time=profile["birth_time"],
                                      gender=profile["gender"], target_date=REFERENCE_DATE)
    dayun = build_dayun_report(eight, bazi.dayun, profile["birth_date"], profile["gender"],
                               current_year=int(REFERENCE_DATE[:4]))
    seun = build_seun_report(eight, bazi.seun, REFERENCE_DATE)
    ziwei = build_ziwei_report(ziwei_raw, birth_date=profile["birth_date"], birth_time=profile["birth_time"],
                               gender=profile["gender"], reference_date=REFERENCE_DATE)
    for name, report in (("dayun", dayun), ("seun", seun), ("ziwei", ziwei)):
        if report["status"] != "ready":
            raise RuntimeError(f"{name} report not ready for {character['key']}: {report.get('reason')}")
    # The reports carry the current period's sentences; other periods use the
    # same public engine tables those sentences come from.
    for cycle in dayun["cycles"]:
        cycle["reading"] = TEN_GOD_REFLECTION.get(cycle["ten_god"], "")
        cycle["practice"] = TEN_GOD_PRACTICE.get(cycle["ten_god"], "")
    for month in seun["months"]:
        month["practice"] = MONTH_PRACTICE.get(month["ten_god"], "")
    yong = calculate_yongshen(eight)
    day_element = HEAVENLY_STEMS[eight["day"][0]]["element"]
    return {
        "western": western_work(profile),
        "character": character,
        "eight_char": eight,
        "warnings": list(bazi.warnings),
        "natal": build_natal_profile(eight),
        "markers": evaluate_natal_markers(eight),
        "yongshen": {
            "strength": yong.strength, "strength_score": dict(yong.strength_score),
            "day_master_element": yong.day_master_element, "confidence": yong.confidence,
            "reasoning": list(yong.reasoning), "disclaimer": yong.disclaimer,
            "favorable": [(e, element_group(day_element, e)) for e in yong.favorable_elements],
            "caution": [(e, element_group(day_element, e)) for e in yong.caution_elements],
        },
        "day_master": {k: HEAVENLY_STEMS[eight["day"][0]][k] for k in ("kor", "element", "polarity", "traits", "tendency")},
        "dayun": dayun, "seun": seun, "ziwei": ziwei,
        "free": {k: free_chart[k] for k in ("dayun", "seun", "ziwei", "premium_intro")},
    }


def western_work(profile):
    from hermes_ext.fortune_oracle.ephemeris import exclusion_reason
    from hermes_ext.fortune_oracle.oracle_input import from_profile
    from hermes_ext.fortune_oracle.western_bridge import calculate_western_chart

    birth = from_profile(profile)
    if not birth.has_birth_time:
        return {"reason": "출생시각 미상으로 제외했습니다."}
    chart = calculate_western_chart(birth.to_astro_birth_input())
    if chart.ok:
        for planet in chart.planets:
            if planet.name == "Mercury":
                return {"position": planet.format_kr()}
    return {"reason": exclusion_reason(chart.blockers) or "수성 위치를 계산할 수 없어 제외했습니다."}


def comparison_summary(a, b):
    summary = ("역할 확대와 이직을 두고, 사주는 올해 각자에게 붙는 십성"
               f"({nick(a)} {a['seun']['seun']['ten_god']}, {nick(b)} {b['seun']['seun']['ten_god']})을 살피고 "
               "자미두수는 일터를 다루는 관록궁의 별 배치를 살핍니다.")
    if a["western"] == b["western"] and "reason" in a["western"]:
        return summary + " 서양 점성술은 " + a["western"]["reason"]
    positions = []
    for person in (a, b):
        western = person["western"]
        if "position" in western:
            positions.append(person["character"]["nickname"] + " " + western["position"])
        else:
            summary += f" {nick(person)}의 서양 점성술은 {western['reason']}"
    if positions:
        summary += " 서양 점성술은 일·학습을 출생 때의 수성 위치(" + ", ".join(positions) + ")로 읽습니다."
    return summary


def compute_all() -> dict:
    return {c["key"]: compute(c) for c in CHARACTERS}


# ---------------------------------------------------------------------------
# Derived views (calculated values only, plus the marked rule table)
# ---------------------------------------------------------------------------
def current_cycle(d):
    return next(c for c in d["dayun"]["cycles"] if c["is_current"])


def next_cycle(d):
    cycles = d["dayun"]["cycles"]
    i = next(i for i, c in enumerate(cycles) if c["is_current"])
    return cycles[i + 1] if i + 1 < len(cycles) else None


def current_month(d):
    return d["seun"]["months"][d["seun"]["current_month_index"]]


def remaining_months(d):
    return [m for m in d["seun"]["months"] if m["index"] >= d["seun"]["current_month_index"]]


def palace(d, pid):
    return next(p for p in d["ziwei"]["palaces"] if p["id"] == pid)


def stars_text(p):
    if p["is_empty"]:
        borrowed = ", ".join(s["korean"] for s in p.get("borrowed_stars") or [])
        return f"공궁(대궁 차성: {borrowed})" if borrowed else "공궁"
    parts = []
    for s in p["main_stars"]:
        text = s["korean"] + (f"({s['brightness_label']})" if s.get("brightness_label") else "")
        parts.append(text + (f"·{s['sihua']}" if s.get("sihua") else ""))
    return ", ".join(parts)


def marker_label(rule):
    if rule.get("label"):
        return f"{rule['label']}({rule['hanja']})"
    return {"wonjin_all_pairs": "원진(怨嗔)", "dohwa_year_triad": "도화(년지 기준)",
            "dohwa_day_triad": "도화(일지 기준)", "dohwa_broad_branches": "자오묘유 도화 글자"}.get(rule["id"], rule["id"])


def detected_markers(d):
    return [r for r in d["markers"]["rules"] if r["status"] == "detected"]


def josa(word, with_final, without_final):
    """Attach a Korean particle by whether the last syllable has a final consonant."""
    code = ord(word[-1]) - 0xAC00
    return word + (with_final if 0 <= code <= 11171 and code % 28 else without_final)


def nick(d):
    return f"{d['character']['key']} ‘{d['character']['nickname']}’"


def strip_prefix(text):
    return text.split(": ", 1)[1] if ": " in text else text


def comparison_rows(a, b):
    """Sixteen calculated items, each computed independently for A and B."""
    year = a["seun"]["seun"]["year"]

    def mechanism(pick):
        pa, pb = pick(a), pick(b)
        return (f"간지는 {pa['pillar']}로 같지만 십성은 일간 기준이라, 일간 {a['eight_char']['day'][0]}에게는 "
                f"{pa['ten_god']}, 일간 {b['eight_char']['day'][0]}에게는 {pb['ten_god']}입니다.")

    specs = [
        ("일간 · 물상", lambda d: f"{d['eight_char']['day'][0]} {d['natal']['day_master']['name']} · {d['natal']['day_master']['image']}",
         "십성은 일간을 기준으로 정합니다. 그래서 일간이 다르면 아래 세운·월운처럼 같은 간지도 다른 십성이 됩니다."),
        ("원국 8글자(년·월·일·시)", lambda d: " ".join(d["eight_char"][p] for p in ("year", "month", "day", "time")), ""),
        ("일간 강약(용신 규칙)", lambda d: f"{'강' if d['yongshen']['strength'] == 'strong' else '약' if d['yongshen']['strength'] == 'weak' else d['yongshen']['strength']} · "
         f"일간 오행 점수 {d['yongshen']['strength_score'][d['yongshen']['day_master_element']]:g} / 합계 {sum(d['yongshen']['strength_score'].values()):g}", ""),
        ("십성 그룹 분포", lambda d: " · ".join(f"{g}{d['natal']['group_counts'][g]}" for g in GROUPS), ""),
        ("보완 오행 → 십성 그룹", lambda d: ", ".join(f"{e}→{g}" for e, g in d["yongshen"]["favorable"]),
         "같은 고민에서 먼저 채울 쪽이 달라집니다."),
        ("주의 오행 → 십성 그룹", lambda d: ", ".join(f"{e}→{g}" for e, g in d["yongshen"]["caution"]),
         "같은 고민에서 멈출 지점이 달라집니다."),
        ("일지 12운성", lambda d: d["natal"]["pillars"]["day"]["stage"]["name"], ""),
        ("일주 납음", lambda d: f"{d['natal']['day_pillar_nayin']['name']}({d['natal']['day_pillar_nayin']['hanja']})", ""),
        ("대운 방향 · 첫 대운", lambda d: f"{d['dayun']['direction_label']} · {d['dayun']['start_date']}(연 나이 {d['dayun']['start_age']}세)", ""),
        ("현재 대운", lambda d: f"{current_cycle(d)['pillar']} {current_cycle(d)['ten_god']} · {current_cycle(d)['start_year']}~{current_cycle(d)['end_year']}", ""),
        (f"{year} 세운 (간지 같음)", lambda d: f"{d['seun']['seun']['pillar']} → {d['seun']['seun']['ten_god']}",
         mechanism(lambda d: d["seun"]["seun"])),
        ("지금 월운 (간지 같음)", lambda d: f"{current_month(d)['label']} {current_month(d)['pillar']} → {current_month(d)['ten_god']}",
         mechanism(current_month)),
        ("자미두수 명궁 주성", lambda d: f"{palace(d, 'ming')['ganzhi']} · {stars_text(palace(d, 'ming'))}", ""),
        ("자미두수 관록궁 주성", lambda d: f"{palace(d, 'career')['ganzhi']} · {stars_text(palace(d, 'career'))}", ""),
        ("현재 대한(허세 기준)", lambda d: f"{d['ziwei']['current_daxian']['palace_name']} {d['ziwei']['current_daxian']['ganzhi']} · "
         f"{d['ziwei']['current_daxian']['age_from']}~{d['ziwei']['current_daxian']['age_to']}세 · 허세 {d['ziwei']['nominal_age']}세", ""),
        ("신살·귀인 (검출)", lambda d: ", ".join(marker_label(r) for r in detected_markers(d)) or "검출 없음", ""),
    ]
    rows = []
    for label, pick, why in specs:
        va, vb = pick(a), pick(b)
        rows.append({"label": label, "a": va, "b": vb, "differs": va != vb, "why": why})
    return rows


def period_links(d):
    """대운·세운 ten gods → rule-table sentence, deduplicated when both share one."""
    cyc, year = current_cycle(d), d["seun"]["seun"]
    links = [(f"대운 {cyc['ten_god']}", cyc["ten_god"])]
    if year["ten_god"] != cyc["ten_god"]:
        links.append((f"세운 {year['ten_god']}", year["ten_god"]))
    return [(label, PERIOD_LENS[god]) for label, god in links]


def tries(d):
    y, cyc, mon = d["yongshen"], current_cycle(d), current_month(d)
    rows = [(f"보완 {g}·{e}", FAVORABLE_LENS[g][1], "rule") for e, g in y["favorable"]]
    rows.append((f"대운 {cyc['ten_god']}", cyc["practice"], "engine"))
    rows.append((f"월운 {mon['ten_god']}", mon["practice"], "engine"))
    return rows


def stops(d):
    return [(f"주의 {g}·{e}", CAUTION_LENS[g][1], "rule") for e, g in d["yongshen"]["caution"]]


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------
def E(value) -> str:
    return html.escape(str(value), quote=True)


def block(kind, body, source=""):
    src = f'<p class="cmp-src">{E(source)}</p>' if source else ""
    return (f'<div class="cmp-block is-{kind}" data-block="{kind}">'
            f'<p class="cmp-tag">{BLOCK_LABEL[kind]}</p>{body}{src}</div>')


def ul(items):
    return '<ul class="cmp-list">' + "".join(f"<li>{item}</li>" for item in items) + "</ul>"


def tagged(rows):
    return ul([f'<span class="cmp-basis" data-source="{src}">[{E(label)}]</span> {E(text)}' for label, text, src in rows])


def table(caption, headers, rows):
    head = "".join(f'<th scope="col">{E(h)}</th>' for h in headers)
    body = "".join("<tr>" + "".join(f'<td data-label="{E(h)}">{E(c)}</td>' for h, c in zip(headers, r)) + "</tr>"
                   for r in rows)
    return (f'<div class="table-scroll" role="region" tabindex="0" aria-label="{E(caption)}">'
            f'<table class="cmp-mini"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')


def who_line(d):
    c = d["character"]
    return (f'<p class="cmp-who">가상 인물 {E(nick(d))}</p>'
            f'<p class="cmp-birth">{E(c["birth_date"])} {E(c["birth_time"])} 양력 · {E(c["gender_label"])} · '
            f'한국 시간 · 기준일 {REFERENCE_DATE}</p>')


def lens_column(d):
    cyc, year, mon = current_cycle(d), d["seun"]["seun"], current_month(d)
    career = palace(d, "career")
    calc = ul([E(t) for t in (
        f"현재 대운 {cyc['pillar']}({cyc['pillar_korean']}) · {cyc['ten_god']} · {cyc['start_year']}~{cyc['end_year']}",
        f"{year['year']} 세운 {year['pillar']}({year['pillar_korean']}) · {year['ten_god']}",
        f"지금 월운 {mon['label']} {mon['pillar']}({mon['pillar_korean']}) · {mon['ten_god']}",
        "보완 오행(용신 규칙) " + ", ".join(f"{e}→{g}" for e, g in d["yongshen"]["favorable"]),
        "주의 오행(용신 규칙) " + ", ".join(f"{e}→{g}" for e, g in d["yongshen"]["caution"]),
        f"자미두수 관록궁 {career['ganzhi']}({career['ganzhi_korean']}) · {stars_text(career)}",
    )])
    trad_rows = [
        f"<strong>대운 {E(cyc['pillar'])}({E(cyc['ten_god'])}):</strong> {E(d['dayun']['interpretation'])}",
        f"<strong>{year['year']} 세운 {E(year['pillar'])}({E(year['ten_god'])}):</strong> {E(d['seun']['interpretation'])}",
        f"<strong>관록궁 {E(stars_text(career))}:</strong> {E(career['reading'])}",
    ]
    if year["ten_god"] == cyc["ten_god"]:
        trad_rows.append(f'<span class="cmp-overlap">대운과 세운이 모두 {E(josa(cyc["ten_god"], "이라", "라"))}, 같은 주제가 두 번 겹쳐 읽힙니다.</span>')
    links = ul([f'<span class="cmp-basis" data-source="rule">({E(label)})</span> {E(text)}' for label, text in period_links(d)])
    refl = ("<h4>이 고민에 연결하면</h4>" + links
            + "<h4>먼저 실천할 점</h4>" + tagged(tries(d))
            + "<h4>멈출 지점</h4>" + tagged(stops(d)))
    return (f'<div class="cmp-col" data-character="{d["character"]["key"]}">{who_line(d)}'
            + block("calc", calc)
            + block("trad", ul(trad_rows), "dayun_report · seun_report · ziwei_report 문장")
            + block("refl", refl)
            + "</div>")


def chapter_one(d):
    f = d["free"]
    cyc, year, mon, ming = f["dayun"]["cycles"][0], f["seun"]["seun"], f["seun"]["months"][0], f["ziwei"]["palaces"][0]
    calc = ul([E(t) for t in (
        f"대운 {cyc['pillar']}({cyc['pillar_korean']}) · {cyc['ten_god']} · {cyc['start_year']}~{cyc['end_year']}년 · 연 나이 {cyc['age_from']}~{cyc['age_to']}세",
        f"{year['year']} 세운 {year['pillar']}({year['pillar_korean']}) · {year['ten_god']}",
        f"지금 월운 {mon['label']} {mon['pillar']}({mon['pillar_korean']}) · {mon['ten_god']} · {mon['start_date']}~{mon['end_date']}",
        f"자미두수 명궁 {ming['ganzhi']}({ming['ganzhi_korean']}) · {stars_text(ming)}",
    )])
    return (block("calc", calc, "무료 화면(/api/chart)과 같은 계산 · 같은 공개 범위")
            + block("trad", f"<p>{E(ming['reading'])}</p>", "명궁 풀이 · 무료 화면에도 보이는 문장"))


def chapter_two(d):
    n, y = d["natal"], d["yongshen"]
    rows = [[POS_LABEL[p], d["eight_char"][p], n["pillars"][p]["stem_ten_god"],
             f"{n['pillars'][p]['branch_ten_god']}(본기 {n['pillars'][p]['branch_main_qi']})",
             n["pillars"][p]["stage"]["name"]] for p in POSITIONS]
    strength = {"strong": "강", "weak": "약"}.get(y["strength"], y["strength"])
    calc = (table(f"{nick(d)} 원국 네 기둥", ["자리", "간지", "천간 십성", "지지 십성", "12운성"], rows)
            + ul([E(t) for t in (
                "십성 그룹 " + " · ".join(f"{g}{n['group_counts'][g]}" for g in GROUPS),
                f"일간 강약 {strength} · 오행 점수 " + " · ".join(f"{k}{v:g}" for k, v in y["strength_score"].items()),
                "보완 " + ", ".join(f"{e}({g})" for e, g in y["favorable"]) + " · 주의 " + ", ".join(f"{e}({g})" for e, g in y["caution"])
                + f" · 판정 신뢰도 {CONFIDENCE.get(y['confidence'], y['confidence'])}",
            )]))
    dm = d["day_master"]
    trad = (f"<p>일간 {E(d['eight_char']['day'][0])}({E(dm['kor'])}, {E(dm['polarity'])}{E(dm['element'])}): "
            f"{E(dm['traits'])}. {E(dm['tendency'])}.</p><p>{E(y['disclaimer'])}</p>")
    refl = tagged([(f"보완 {g}·{e}", " ".join(FAVORABLE_LENS[g]), "rule") for e, g in y["favorable"]]
                  + [(f"주의 {g}·{e}", " ".join(CAUTION_LENS[g]), "rule") for e, g in y["caution"]])
    return (block("calc", calc, "bazi_bridge · natal_profile · yongshen(rule-based)")
            + block("trad", trad, "bazi_reference 일간 표 · yongshen 안내 문장")
            + block("refl", refl, f"{RULE_VERSION} 규칙표 문장"))


def chapter_three(d):
    pals = [palace(d, pid) for pid in SCENE_PALACES]
    calc = table(f"{nick(d)} 자미두수 관련 궁", ["궁", "영역", "간지", "주성"],
                 [[p["name"], p["domain"], f"{p['ganzhi']}({p['ganzhi_korean']})", stars_text(p)] for p in pals])
    trad = ul([f"<strong>{E(p['name'])}:</strong> {E(p['reading'])}" for p in pals])
    refl = ul([f"<strong>{E(p['name'])}:</strong> {E(p['reflection'])}" for p in pals if p.get("reflection")])
    return (block("calc", calc, "ziwei_report(ziwei-display-v1)")
            + block("trad", trad, "ziwei_report 궁 풀이")
            + block("refl", refl, "ziwei_report 궁별 확인 질문"))


def chapter_four(d):
    cyc, nxt, year = current_cycle(d), next_cycle(d), d["seun"]["seun"]
    lines = [f"현재 대운 {cyc['pillar']}({cyc['ten_god']}) · {cyc['start_year']}~{cyc['end_year']}"]
    if nxt:
        lines.append(f"다음 대운 {nxt['pillar']}({nxt['ten_god']}) · {nxt['start_year']}~{nxt['end_year']}")
    lines.append(f"{year['year']} 세운 {year['pillar']}({year['ten_god']}) · {year['start_date']}~{year['end_date']}")
    lines += [f"{m['label']} {m['pillar']}({m['ten_god']}) · {m['start_date']}~{m['end_date']}" for m in remaining_months(d)]
    trad = [f"<strong>현재 대운 {E(cyc['pillar'])}:</strong> {E(d['dayun']['interpretation'])}"]
    if nxt:
        trad.append(f"<strong>다음 대운 {E(nxt['pillar'])}({E(nxt['ten_god'])}):</strong> {E(nxt['reading'])}")
    trad.append(f"<strong>{year['year']} 세운 {E(year['pillar'])}에서 살펴볼 점:</strong> {E(strip_prefix(d['seun']['caution']))}")
    month_rows = [(f"{m['label']} {m['ten_god']}", m["practice"], "engine") for m in remaining_months(d)]
    refl = ("<h4>실천할 점</h4>" + tagged(tries(d)[:-1] + [(f"세운 {year['ten_god']}", strip_prefix(d["seun"]["reflection"]), "engine")])
            + "<h4>멈출 지점</h4>" + tagged(stops(d))
            + "<h4>남은 월운에 맞춘 실천</h4>" + tagged(month_rows))
    return (block("calc", ul([E(t) for t in lines]), "dayun_report(dayun-display-v1) · seun_report(seun-display-v1)")
            + block("trad", ul(trad), "dayun_report · seun_report 문장")
            + block("refl", refl, f"[보완]·[주의]는 {RULE_VERSION} 규칙표, 나머지는 엔진의 실천 문장"))


def chapter_five(d):
    nxt = next_cycle(d)
    calc_lines = ["사주: bazi_bridge · natal_profile · natal_markers · yongshen · dayun_report · seun_report",
                  "자미두수: ziwei_bridge(iztro) · ziwei_report",
                  f"검출된 신살·귀인 {len(detected_markers(d))}개: " + (", ".join(marker_label(r) for r in detected_markers(d)) or "없음")]
    if nxt:
        calc_lines.append(f"다음 기준점: {nxt['start_year']}년 대운 {nxt['pillar']}({nxt['ten_god']}) · "
                          f"{d['seun']['next_seun']['year']}년 세운 {d['seun']['next_seun']['pillar']}")
    scope = ["출생시각 미상이면 사주는 시주를 빼고 읽으며, 자미두수와 서양 점성술은 제외합니다. "
             "자미두수는 계산에 쓸 성별도 필요합니다.",
             "베딕 점성술은 이 비교의 계산 범위에서 제외했습니다."]
    if "position" in d["western"]:
        calc_lines.append("서양 점성술(DE440s) · " + d["western"]["position"])
    else:
        scope.append("서양 점성술은 " + d["western"]["reason"])
    scope += d["warnings"] + [d["dayun"]["limits"][-1], d["seun"]["limits"][-2], d["ziwei"]["limits"][-2]]
    return (block("calc", ul([E(t) for t in calc_lines]), "이 예시를 만든 계산 모듈")
            + block("scope", ul([E(t) for t in scope]), "bazi_bridge · dayun_report · seun_report · ziwei_report 안내 문장"))


def chapters(d):
    fns = (chapter_one, chapter_two, chapter_three, chapter_four, chapter_five)
    key = d["character"]["key"]
    parts = []
    for (num, title), fn in zip(CHAPTERS, fns):
        note = "무료 화면과 같은 계산" if num == "01" else "정밀 풀이 본문 예시"
        parts.append(f'<section class="cmp-chapter" data-chapter="{num}" aria-labelledby="cmp-ch-{key}-{num}">'
                     f'<h3 id="cmp-ch-{key}-{num}">{num} · {E(title)} <span class="cmp-chip">{note}</span></h3>'
                     f"{fn(d)}</section>")
    return (f'<details class="cmp-chapters" id="cmp-chapters-{key}" data-character="{key}">'
            f'<summary>{E(nick(d))}의 5장 예시 펼치기</summary><div class="cmp-chapters-body">'
            + who_line(d) + "".join(parts) + "</div></details>")


def render(data: dict) -> str:
    a, b = data["A"], data["B"]
    rows = comparison_rows(a, b)
    diff = sum(r["differs"] for r in rows)
    year_a, year_b = a["seun"]["seun"], b["seun"]["seun"]
    mon_a, mon_b = current_month(a), current_month(b)
    if (year_a["pillar"], mon_a["pillar"]) != (year_b["pillar"], mon_b["pillar"]):
        raise RuntimeError("the shared-pillar explanation needs identical 세운/월운 pillars")
    if (year_a["ten_god"], mon_a["ten_god"]) == (year_b["ten_god"], mon_b["ten_god"]):
        raise RuntimeError("the comparison needs different ten gods for the shared pillars")
    count = "모두" if diff == len(rows) else f"{diff}개가"
    head = ["항목", f"A ‘{a['character']['nickname']}’", f"B ‘{b['character']['nickname']}’", "왜 다른가"]
    body = "".join(
        f'<tr data-differs="{str(r["differs"]).lower()}"><th scope="row">{E(r["label"])}</th>'
        f'<td data-label="{E(head[1])}">{E(r["a"])}</td><td data-label="{E(head[2])}">{E(r["b"])}</td>'
        f'<td class="cmp-why" data-label="{E(head[3])}">{E(r["why"])}</td></tr>' for r in rows)
    dm_a, dm_b = a["natal"]["day_master"], b["natal"]["day_master"]
    lines = [
        f"{START} · 이 블록은 scripts/build_fortune_web_sample_comparison.py --write 로 만듭니다. 직접 고치지 마세요. -->",
        f'<section class="sample-compare" id="sample-compare" aria-labelledby="cmp-title" data-reference-date="{REFERENCE_DATE}" data-rule-version="{RULE_VERSION}">',
        '  <div class="cmp-head">',
        '    <div class="cmp-eyebrow">같은 상황, 다른 사주 · 가상 인물 2명 · 엔진 계산</div>',
        '    <h2 id="cmp-title">같은 고민도 사주가 다르면 다르게 읽힙니다</h2>',
        f'    <p class="cross-summary lh-multi">{E(comparison_summary(a, b))}</p>',
        f'    <p class="cmp-dilemma" data-dilemma="shared"><span>두 사람의 같은 고민</span>“{E(DILEMMA)}”</p>',
        f'    <p class="lh-multi">같은 고민, 같은 기준일({REFERENCE_DATE})입니다. {year_a["year"]} 세운과 지금 월운의 간지도 두 사람이 같습니다'
        f'({E(year_a["pillar"])}, {E(mon_a["pillar"])}). 그런데 아래 표 {len(rows)}개 항목은 <strong data-diff-count="{diff}">{count}</strong> 다르게 계산됐습니다.</p>',
        f'    <p class="lh-multi">출생정보가 다르니 원국·대운·자미두수 값이 다른 것은 자연스럽습니다. 눈여겨볼 곳은 세운·월운 행입니다. '
        f'십성은 일간을 기준으로 정하기 때문에, 같은 {E(year_a["pillar"])} 해라도 일간이 {E(dm_a["stem"])}({E(dm_a["name"])})인 {E(a["character"]["nickname"])}에게는 '
        f'{E(year_a["ten_god"])}, {E(dm_b["stem"])}({E(dm_b["name"])})인 {E(b["character"]["nickname"])}에게는 {E(josa(year_b["ten_god"], "이", "가"))} 됩니다. '
        f'이 차이가 같은 규칙표를 거쳐 서로 다른 읽기와 행동 단계로 이어집니다.</p>',
        '    <ul class="cmp-legend" aria-label="문장 구분">',
        '      <li><span class="cmp-key is-calc">계산값</span>출생정보로 엔진이 계산한 값 그대로</li>',
        '      <li><span class="cmp-key is-trad">전통 해석</span>엔진에 들어 있는 해석 문장(출처 표기)</li>',
        '      <li><span class="cmp-key is-refl">성찰 제안</span>실천 방향·멈출 지점. 사건이나 결과를 예측하지 않고, 퇴사나 잔류를 권하지 않습니다</li>',
        '    </ul>',
        '  </div>',
        f'  <div class="table-scroll" role="region" tabindex="0" aria-label="두 가상 인물의 계산값 비교 {len(rows)}개 항목">',
        f'    <table class="cmp-table" data-compare="calculated" data-diff-count="{diff}">',
        "      <thead><tr>" + "".join(f'<th scope="col">{E(h)}</th>' for h in head) + "</tr></thead>",
        f"      <tbody>{body}</tbody>",
        "    </table>",
        "  </div>",
        '  <h3 class="cmp-subtitle">그래서 같은 고민이 이렇게 다르게 읽힙니다</h3>',
        f'  <div class="cmp-pair">{lens_column(a)}{lens_column(b)}</div>',
        f'  <p class="cmp-source lh-multi">‘이 고민에 연결하면’과 [보완]·[주의] 문장은 {RULE_VERSION} 규칙표(이 예시의 생성 스크립트가 작성, 엔진 출력 아님)에서 골랐습니다. '
        '[대운]·[월운] 문장은 엔진의 실천 문장입니다. 같은 규칙표를 두 사람에게 똑같이 적용했으므로, 고른 문장이 다른 것은 위 계산값(십성·용신 규칙 그룹)이 다르기 때문입니다.</p>',
        '  <h3 class="cmp-subtitle">두 사람의 5장 예시</h3>',
        '  <p class="cmp-intro lh-multi">위 목차와 같은 다섯 장을 두 사람에게 똑같이 적용했습니다. 1장은 무료 화면과 같은 계산이고, 2~5장은 정밀 풀이 본문이 어떤 근거로 채워지는지 보여 주는 예시입니다.</p>',
        f'  <div class="cmp-chapter-list">{chapters(a)}{chapters(b)}</div>',
        '  <p class="cmp-note lh-multi">두 사람 모두 가상의 성인 인물이며, 출생정보는 이 예시를 위해 지어낸 값입니다. 실존 인물의 정보가 아닙니다. '
        '오락과 자기성찰을 위한 참고이며, 고용·의학·투자·법률 결정을 지시하지 않습니다.</p>',
        "</section>",
        END,
    ]
    return "".join(INDENT + line + "\n" for line in lines)


# ---------------------------------------------------------------------------
# Committed block
# ---------------------------------------------------------------------------
def split_committed(text: str):
    """Return (before, block, after); block is None when the markers are absent."""
    start = text.find(INDENT + START)
    if start < 0:
        return text, None, ""
    end = text.index(END, start) + len(END) + 1  # include the trailing newline
    return text[:start], text[start:end], text[end:]


def build() -> tuple[dict, str]:
    data = compute_all()
    return data, render(data)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="fail if samples.html differs from the engine output")
    mode.add_argument("--write", action="store_true", help="regenerate the block in samples.html")
    parser.add_argument("--samples", type=Path, default=SAMPLES)
    args = parser.parse_args(argv)
    data, fragment = build()
    text = args.samples.read_text(encoding="utf-8")
    before, committed, after = split_committed(text)
    rows = comparison_rows(data["A"], data["B"])
    summary = f"{sum(r['differs'] for r in rows)}/{len(rows)} calculated items differ"
    if args.check:
        if committed == fragment:
            print(f"OK: {args.samples.name} comparison block matches the engine output ({summary})")
            return 0
        print(f"FAIL: {args.samples.name} comparison block is stale or missing; "
              "run scripts/build_fortune_web_sample_comparison.py --write", file=sys.stderr)
        sys.stderr.writelines(difflib.unified_diff((committed or "").splitlines(True), fragment.splitlines(True),
                                                   "committed", "engine", n=1))
        return 1
    if committed is None:
        cut = text.index(ANCHOR)
        before, after = text[:cut], text[cut:]
        fragment += "\n"
    args.samples.write_text(before + fragment + after, encoding="utf-8")
    print(f"wrote comparison block to {args.samples} ({summary})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
