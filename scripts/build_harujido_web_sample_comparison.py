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

``web/harujido_web/static/samples.html`` holds two generated blocks, each between
its own comment markers: ``sample-comparison-lead`` (the readable A/B takeaway,
above the product cards) and ``sample-comparison-proof`` (the calculated table,
evidence and five example chapters, below them).

    python scripts/build_harujido_web_sample_comparison.py --check   # committed blocks == engine output
    python scripts/build_harujido_web_sample_comparison.py --write   # regenerate both blocks in place

The Node bridges need ``npm ci --prefix plugins/hermes_ext/harujido/scripts``.
"""
from __future__ import annotations

import argparse
import difflib
import html
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SAMPLES = REPO / "web/harujido_web/static/samples.html"
BLOCKS = ("lead", "proof")  # page order
INDENT = "    "

REFERENCE_DATE = "2026-12-07"  # same 기준일 as the ‘하루’ sample above it
NOW = datetime(2026, 12, 7, 3, 0, tzinfo=timezone.utc)  # 2026-12-07 12:00 KST
TIMEZONE = "Asia/Seoul"
DILEMMA = "지금 직장에서 역할을 넓힐지, 이직을 준비할지 고민 중이에요."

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
MONEY_PALACES = ("wealth",)
WORK_PALACES = ("career", "travel")
RELATION_PALACES = ("spouse", "friends")

# ---------------------------------------------------------------------------
# 주제 연결 규칙 (written by this script, NOT engine output).
# Inputs are calculated ten gods / groups only; outputs are reflection prompts.
# The same table applies to both people.
# ---------------------------------------------------------------------------
RULE_VERSION = "issue20-dilemma-lens-v1"
PERIOD_LENS = {
    "비견": "역할을 넓히든 옮기든, 내가 맡고 싶은 몫을 내 기준으로 먼저 적어 보는 시기로 봐요.",
    "겁재": "같은 자리를 두고 겹치는 사람·자원이 있는지, 나눌 몫과 경쟁 구도를 먼저 확인하는 시기로 봐요.",
    "식신": "지금 자리에서 만든 결과물을 쌓아 두는 시기로 봐요. 결정 전에 보여 줄 수 있는 것을 늘려 보세요.",
    "상관": "익숙한 방식을 바꿔 보고 싶은 마음이 커지는 시기로 봐요. 바꾸고 싶은 것을 지금 자리에서 작게 먼저 시험해 볼 수 있는지 살펴보세요.",
    "편재": "바깥 기회가 여러 방향에서 눈에 띄는 시기로 봐요. 기회마다 금액·기간·조건을 같은 표에 적어 비교해 보세요.",
    "정재": "생활 기반과 고정 계획을 점검하는 시기로 봐요. 결정이 지출·시간표에 주는 변화부터 적어 보세요.",
    "편관": "책임과 압박이 커지는 장면을 다루는 시기로 봐요. 늘어나는 일 가운데 먼저 끝낼 하나를 골라 보세요.",
    "정관": "맡은 역할과 평가 기준이 선명해지는 시기로 봐요. 넓힐 역할의 범위와 기준을 문서로 확인해 보세요.",
    "편인": "새 정보를 파고드는 시기로 봐요. 조사 주제를 하나로 좁히고 조사 기간의 끝을 정해 보세요.",
    "정인": "배움·자격을 생활에 붙이는 시기로 봐요. 결정에 필요한 학습 하나를 고르고 조언을 구할 사람을 정해 보세요.",
}
FAVORABLE_LENS = {  # group the rule-based 용신 marks as 보완
    "비겁": ("내 몫·기준을 스스로 세우는 쪽을 보완 쪽으로 봐요.", "‘내가 맡고 싶은 몫’ 한 문장을 먼저 써 보세요."),
    "식상": ("생각을 결과물로 내보내는 쪽을 보완 쪽으로 봐요.", "보여 줄 결과물 1건을 마감일과 함께 정해 보세요."),
    "재성": ("조건·자원을 구체적으로 다루는 쪽을 보완 쪽으로 봐요.", "보수·기간·조건을 한 표에 적어 보세요."),
    "관성": ("역할·책임·기준의 틀을 보완 쪽으로 봐요.", "넓힐 역할의 범위·권한·평가 기준을 문서로 확인해 보세요."),
    "인성": ("배움·조언을 보완 쪽으로 봐요.", "결정에 필요한 학습 1개와 조언 구할 사람 1명을 정해 보세요."),
}
CAUTION_LENS = {  # group whose element the rule marks as 평균보다 강해 주의
    "비겁": ("내 방식과 비교·경쟁에 힘이 쏠릴 수 있다고 봐요.", "동료와의 비교만으로 결정하지는 마세요."),
    "식상": ("바꾸려는 마음이 약속보다 앞설 수 있다고 봐요.", "불만을 표현하는 것으로 결정을 대신하지는 마세요."),
    "재성": ("조건 계산이 다른 기준을 덮을 수 있다고 봐요.", "숫자 외 기준 하나도 함께 적어 보세요."),
    "관성": ("책임을 모두 떠안는 쪽으로 기울 수 있다고 봐요.", "기준을 확인하기 전에 새 역할을 전부 수락하지는 마세요."),
    "인성": ("준비·자료 수집에 머물 수 있다고 봐요.", "조사 기간의 상한을 정하고 그 뒤에는 한 가지를 실행해 보세요."),
}

# Short forms of the same rules for the lead. Keep the connective endings
# here so the generator can join Korean clauses without rewriting sentences.
FAVORABLE_TAKEAWAY = {
    "비겁": ("내가 맡고 싶은 몫", "먼저 정하고"),
    "식상": ("보여 줄 결과물 한 건", "먼저 정하고"),
    "재성": ("보수·기간·조건", "한 표에 적고"),
    "관성": ("넓힐 역할의 범위와 평가 기준", "문서로 먼저 확인하고"),
    "인성": ("결정에 필요한 조언", "구하고"),
}
CAUTION_CLAUSE = {
    "비겁": "동료와 비교하며 서두르",
    "식상": "불만만 앞세워 결론 내리",
    "재성": "금액만 보고 결정하",
    "관성": "기준 확인 없이 새 역할을 전부 떠안",
    "인성": "자료 조사만 끝없이 늘리",
}
PERIOD_TAKEAWAY = {
    # Interpretation topic, then the action that closes the sentence.
    "비견": ("내가 맡고 싶은 몫", "내 기준을 한 줄로 적어 보세요."),
    "겁재": ("동료와 나눌 몫", "동료와 나눌 일과 자원을 확인해 보세요."),
    "식신": ("지금 자리에서 쌓을 성과", "지금 자리에서 만든 결과물을 모아 보세요."),
    "상관": ("현재 일터에서 바꿔 볼 방식", "지금 자리에서 새 방식 하나를 작게 시험해 보세요."),
    "편재": ("바깥에서 들어오는 기회", "바깥 기회는 금액·기간·조건을 한 표에 적어 비교해 보세요."),
    "정재": ("선택에 따라 달라질 생활 여건", "달라질 지출과 시간표를 적어 보세요."),
    "편관": ("늘어날 책임", "늘어날 일 중 먼저 끝낼 하나를 골라 보세요."),
    "정관": ("새 역할의 범위와 평가 기준", "새 역할에서 지킬 약속과 마감을 적어 보세요."),
    "편인": ("더 알아볼 주제", "조사 주제를 하나로 좁히고 끝낼 날짜를 정해 보세요."),
    "정인": ("결정에 도움이 될 배움", "지금 배울 한 가지를 골라 보세요."),
}

CHAPTERS = (  # same titles as the 종합 정밀 풀이 outline on /samples and the home page
    ("01", "지금 내 위치와 시기 한눈에"),
    ("02", "돈의 흐름과 재물 습관"),
    ("03", "일·진로와 나에게 맞는 방식"),
    ("04", "연애·인간관계의 습관"),
    ("05", "10년 대운 흐름과 앞으로 12개월"),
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
    from harujido_web import service
    from hermes_ext.harujido.bazi_bridge import calculate_bazi_from_profile
    from hermes_ext.harujido.bazi_reference import HEAVENLY_STEMS
    from hermes_ext.harujido.dayun_report import build_dayun_report
    from hermes_ext.harujido.natal_markers import evaluate_natal_markers
    from hermes_ext.harujido.natal_profile import build_natal_profile
    from hermes_ext.harujido.seun_report import MONTH_PRACTICE, build_seun_report
    from hermes_ext.harujido.yongshen import calculate_yongshen
    from hermes_ext.harujido.ziwei_bridge import calculate_ziwei_chart
    from hermes_ext.harujido.ziwei_report import build_ziwei_report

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
    # This December sample is past both annual boundaries. Reuse iztro's
    # stem table for the annual transformations on the natal board.
    year = seun["seun"]
    by_stem = {row["stem"]: row["sihua"] for row in ziwei_raw["decadal_sihua"].values()}

    def badges(stem):
        return {by_stem[stem][key]["star"]: label
                for key, label in zip(("lu", "quan", "ke", "ji"), "록권과기")}

    natal = badges(ziwei_raw["year_stem"])
    for palace in ziwei["palaces"]:
        if not palace.get("aux_star_details"):
            palace["aux_star_details"] = [dict(korean=name, sihua=natal.get(name, ""))
                                          for name in palace.get("aux_stars") or []]

    overlay = {"year": year["year"], "summary": year["pillar"],
               "yearly": badges(year["pillar"][0]),
               "daxian": badges(ziwei["current_daxian"]["ganzhi"][0])}
    # Dayun prose belongs to the PDF. The comparison uses only the cycle
    # values and its own dilemma rules, including for the practice prompt.
    for month in seun["months"]:
        month["practice"] = MONTH_PRACTICE.get(month["ten_god"], "")
    yong = calculate_yongshen(eight)
    day_element = HEAVENLY_STEMS[eight["day"][0]]["element"]
    return {
        "overlay": overlay,
        "board": dict(ziwei, soul_star=ziwei_raw["soul_star"], body_star=ziwei_raw["body_star"]),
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
    from hermes_ext.harujido.ephemeris import exclusion_reason
    from hermes_ext.harujido.oracle_input import from_profile
    from hermes_ext.harujido.western_bridge import calculate_western_chart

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
               "자미두수는 일터를 다루는 관록궁의 별 배치를 봐요.")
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
        summary += " 서양 점성술은 일·학습을 출생 때의 수성 위치(" + ", ".join(positions) + ")로 봐요."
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
                f"{pa['ten_god']}, 일간 {b['eight_char']['day'][0]}에게는 {josa(pb['ten_god'], '이에요', '예요')}.")

    specs = [
        ("일간 · 물상", lambda d: f"{d['eight_char']['day'][0]} {d['natal']['day_master']['name']} · {d['natal']['day_master']['image']}",
         "십성은 일간을 기준으로 정해요. 그래서 일간이 다르면 아래 세운·월운처럼 같은 간지도 다른 십성이 돼요."),
        ("원국 8글자(년·월·일·시)", lambda d: " ".join(d["eight_char"][p] for p in ("year", "month", "day", "time")), ""),
        ("일간 강약(용신 규칙)", lambda d: f"{'강' if d['yongshen']['strength'] == 'strong' else '약' if d['yongshen']['strength'] == 'weak' else d['yongshen']['strength']} · "
         f"일간 오행 점수 {d['yongshen']['strength_score'][d['yongshen']['day_master_element']]:g} / 합계 {sum(d['yongshen']['strength_score'].values()):g}", ""),
        ("십성 그룹 분포", lambda d: " · ".join(f"{g}{d['natal']['group_counts'][g]}" for g in GROUPS), ""),
        ("보완 오행 → 십성 그룹", lambda d: ", ".join(f"{e}→{g}" for e, g in d["yongshen"]["favorable"]),
         "같은 고민에서 먼저 채울 쪽이 달라져요."),
        ("주의 오행 → 십성 그룹", lambda d: ", ".join(f"{e}→{g}" for e, g in d["yongshen"]["caution"]),
         "같은 고민에서 멈출 지점이 달라져요."),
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


def period_gods(d):
    return {"대운": current_cycle(d)["ten_god"], "세운": d["seun"]["seun"]["ten_god"]}


def tries(d):
    y, cyc = d["yongshen"], current_cycle(d)
    rows = [(f"보완 {g}·{e}", FAVORABLE_LENS[g][1], "rule") for e, g in y["favorable"]]
    rows.append((f"대운 {cyc['ten_god']}", PERIOD_TAKEAWAY[cyc["ten_god"]][1], "rule"))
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


def takeaway_section(heading, sentence, labels):
    return (f'<h4>{E(heading)}</h4><p>{E(sentence)}</p>'
            f'<p class="cmp-src" data-source="rule">근거 · {E(" / ".join(labels))}</p>')


def joined_objects(items):
    coordinated = [josa(item, "과", "와") for item in items[:-1]]
    return " ".join([*coordinated, josa(items[-1], "을", "를")])


def takeaway_action(favorable, periods):
    year_god = periods["세운"]
    action = PERIOD_TAKEAWAY[year_god][1]
    # End with the nearer-term action. Credit both periods if they share it.
    labels = [f"{period} {god}" for period, god in periods.items() if god == year_god]
    if not favorable:
        return action, labels

    # Lead with the highest-ranked favorable group. Combine another group
    # only when both fit the same action. The proof lists every group.
    _, first_group = favorable[0]
    verb = FAVORABLE_TAKEAWAY[first_group][1]
    objects, favorable_labels = [], []
    for element, group in favorable:
        item, group_verb = FAVORABLE_TAKEAWAY[group]
        if group_verb == verb:
            objects.append(item)
            favorable_labels.append(f"보완 {group}·{element}")
    return f"{joined_objects(objects)} {verb}, {action}", favorable_labels + labels


def takeaway_column(d):
    """The readable half: what the same dilemma turns into for this person."""
    periods = period_gods(d)
    period_labels = [f"{period} {god}" for period, god in periods.items()]
    topics = [PERIOD_TAKEAWAY[god][0] for god in dict.fromkeys(periods.values())]
    ending = "살펴볼 때로 봐요." if len(topics) == 1 else "함께 살피는 흐름이에요."
    reading = f"지금은 {joined_objects(topics)} {ending}"
    action, action_labels = takeaway_action(d["yongshen"]["favorable"], periods)

    caution = stops(d)
    risks = [CAUTION_CLAUSE[group] for _, group in d["yongshen"]["caution"]]
    stop = "거나 ".join(risks) + "지 마세요." if risks else "결정을 서두르지 마세요."
    stop_labels = [label for label, _, _ in caution] or ["주의 오행 없음"]
    refl = (takeaway_section("해석", reading, period_labels)
            + takeaway_section("먼저 실천할 점", action, action_labels)
            + takeaway_section("멈출 지점", stop, stop_labels))
    return (f'<div class="cmp-col" data-character="{d["character"]["key"]}">{who_line(d)}'
            + block("refl", refl) + "</div>")


def evidence_column(d):
    """The values and engine sentences behind the takeaway."""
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
        f"<strong>{year['year']} 세운 {E(year['pillar'])}({E(year['ten_god'])}):</strong> {E(d['seun']['interpretation'])}",
        f"<strong>관록궁 {E(stars_text(career))}:</strong> {E(career['reading'])}",
    ]
    if year["ten_god"] == cyc["ten_god"]:
        trad_rows.append(f'<span class="cmp-overlap">대운과 세운이 모두 {E(josa(cyc["ten_god"], "이라", "라"))}, 같은 주제가 두 번 겹쳐 보여요.</span>')
    return (f'<div class="cmp-col" data-character="{d["character"]["key"]}">{who_line(d)}'
            + block("calc", calc)
            + block("trad", ul(trad_rows), "seun_report · ziwei_report 문장")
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


def palace_table(d, label, pals):
    return table(f"{nick(d)} 자미두수 {label}", ["궁", "영역", "간지", "주성"],
                 [[p["name"], p["domain"], f"{p['ganzhi']}({p['ganzhi_korean']})", stars_text(p)] for p in pals])


def palace_readings(pals):
    return [f"<strong>{E(p['name'])}:</strong> {E(p['reading'])}" for p in pals]


def palace_prompts(pals):
    return ul([f"<strong>{E(p['name'])}:</strong> {E(p['reflection'])}" for p in pals if p.get("reflection")])


def chapter_two(d):
    """돈: 원국의 재성 and the 재백궁."""
    n = d["natal"]
    pals = [palace(d, pid) for pid in MONEY_PALACES]
    calc = (ul([E(t) for t in (
        "원국 8글자(년·월·일·시) " + " ".join(d["eight_char"][p] for p in ("year", "month", "day", "time")),
        f"십성 그룹 가운데 재성 {n['group_counts']['재성']}개",
    )]) + palace_table(d, "재백궁", pals))
    return (block("calc", calc, "bazi_bridge · natal_profile · ziwei_report(ziwei-display-v1)")
            + block("trad", ul(palace_readings(pals)), "ziwei_report 궁 풀이")
            + block("refl", palace_prompts(pals), "ziwei_report 궁별 확인 질문"))


def chapter_three(d):
    """일·진로: 원국 네 기둥 and the 관록궁."""
    n, y, dm = d["natal"], d["yongshen"], d["day_master"]
    pals = [palace(d, pid) for pid in WORK_PALACES]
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
            )]) + palace_table(d, "일 관련 궁", pals))
    trad = (f"<p>일간 {E(d['eight_char']['day'][0])}({E(dm['kor'])}, {E(dm['polarity'])}{E(dm['element'])}): "
            f"{E(dm['traits'])}. {E(dm['tendency'])}.</p>" + ul(palace_readings(pals)) + f"<p>{E(y['disclaimer'])}</p>")
    refl = (tagged([(f"보완 {g}·{e}", " ".join(FAVORABLE_LENS[g]), "rule") for e, g in y["favorable"]]
                   + [(f"주의 {g}·{e}", " ".join(CAUTION_LENS[g]), "rule") for e, g in y["caution"]])
            + palace_prompts(pals))
    return (block("calc", calc, "bazi_bridge · natal_profile · yongshen(rule-based) · ziwei_report")
            + block("trad", trad, "bazi_reference 일간 표 · ziwei_report 궁 풀이 · yongshen 안내 문장")
            + block("refl", refl, f"{RULE_VERSION} 규칙표 문장 · ziwei_report 궁별 확인 질문"))


def chapter_four(d):
    """연애·인간관계: the 일지 and the 부처궁·교우궁."""
    day = d["natal"]["pillars"]["day"]
    pals = [palace(d, pid) for pid in RELATION_PALACES]
    calc = (ul([E(f"일지 {d['eight_char']['day'][1]} · 십성 {day['branch_ten_god']} · 12운성 {day['stage']['name']}")])
            + palace_table(d, "관계 관련 궁", pals))
    return (block("calc", calc, "natal_profile · ziwei_report(ziwei-display-v1)")
            + block("trad", ul(palace_readings(pals)), "ziwei_report 궁 풀이")
            + block("refl", palace_prompts(pals), "ziwei_report 궁별 확인 질문"))


def chapter_five(d):
    """10년 대운 and the months, then what was and was not calculated."""
    cyc, nxt, year = current_cycle(d), next_cycle(d), d["seun"]["seun"]
    lines = [f"현재 대운 {cyc['pillar']}({cyc['ten_god']}) · {cyc['start_year']}~{cyc['end_year']}"]
    if nxt:
        lines.append(f"다음 대운 {nxt['pillar']}({nxt['ten_god']}) · {nxt['start_year']}~{nxt['end_year']}")
    lines.append(f"{year['year']} 세운 {year['pillar']}({year['ten_god']}) · {year['start_date']}~{year['end_date']}")
    lines += [f"{m['label']} {m['pillar']}({m['ten_god']}) · {m['start_date']}~{m['end_date']}" for m in remaining_months(d)]
    trad = [f"<strong>{year['year']} 세운 {E(year['pillar'])}에서 살펴볼 점:</strong> {E(strip_prefix(d['seun']['caution']))}"]
    mon = current_month(d)
    month_rows = [(f"월운 {mon['ten_god']}", mon["practice"], "engine")]
    month_rows += [(f"{m['label']} {m['ten_god']}", m["practice"], "engine") for m in remaining_months(d)[1:]]
    links = [f'<span class="cmp-basis" data-source="rule">({E(period)} {E(god)})</span> {E(PERIOD_LENS[god])}'
             for period, god in period_gods(d).items()]
    refl = ("<h4>해석</h4>" + ul(links)
            + "<h4>실천할 점</h4>" + tagged(tries(d) + [(f"세운 {year['ten_god']}", strip_prefix(d["seun"]["reflection"]), "engine")])
            + "<h4>멈출 지점</h4>" + tagged(stops(d))
            + "<h4>남은 월운에 맞춘 실천</h4>" + tagged(month_rows))
    scope = ["계산 모듈 · 사주: bazi_bridge · natal_profile · natal_markers · yongshen · dayun_report · seun_report",
             "계산 모듈 · 자미두수: ziwei_bridge(iztro) · ziwei_report",
             f"검출된 신살·귀인 {len(detected_markers(d))}개: " + (", ".join(marker_label(r) for r in detected_markers(d)) or "없음"),
             "출생시각 미상이면 사주는 시주를 빼고 읽으며, 자미두수와 서양 점성술은 제외합니다. "
             "자미두수는 계산에 쓸 성별도 필요합니다.",
             "베딕 점성술은 이 비교의 계산 범위에서 제외했습니다."]
    if "position" in d["western"]:
        scope.append("서양 점성술(DE440s) · " + d["western"]["position"])
    else:
        scope.append("서양 점성술은 " + d["western"]["reason"])
    scope += d["warnings"] + [d["dayun"]["limits"][-1], d["seun"]["limits"][-2], d["ziwei"]["limits"][-2]]
    return (block("calc", ul([E(t) for t in lines]), "dayun_report(dayun-display-v1) · seun_report(seun-display-v1)")
            + block("trad", ul(trad), "seun_report 문장")
            + block("refl", refl, f"해석과 [보완]·[주의]·[대운]은 {RULE_VERSION} 규칙표. [세운]·월운은 엔진의 실천 문장")
            + block("scope", ul([E(t) for t in scope]), "bazi_bridge · dayun_report · seun_report · ziwei_report 안내 문장"))


def chapters(d):
    from hermes_ext.harujido.ziwei_board_html import render_ziwei_board_html

    fns = (chapter_one, chapter_two, chapter_three, chapter_four, chapter_five)
    key = d["character"]["key"]
    parts = []
    for (num, title), fn in zip(CHAPTERS, fns):
        note = "무료 화면과 같은 계산" if num == "01" else "종합 정밀 풀이 본문 예시"
        parts.append(f'<section class="cmp-chapter" data-chapter="{num}" aria-labelledby="cmp-ch-{key}-{num}">'
                     f'<h3 id="cmp-ch-{key}-{num}">{num} · {E(title)} <span class="cmp-chip">{note}</span></h3>'
                     f"{fn(d)}</section>")
    board = render_ziwei_board_html(d["board"], period_overlay=d["overlay"], interactive=True,
                                    board_id=f"ziwei-board-{key}", caption="궁을 선택하면 삼방사정을 점선으로 표시해요.")
    parts.append(f'<details class="cmp-ziwei-board"><summary>{E(nick(d))}의 자미두수 명반 펼치기</summary>'
                 f'{board}</details>')
    return (f'<details class="cmp-chapters" id="cmp-chapters-{key}" data-character="{key}">'
            f'<summary>{E(nick(d))}의 5장 예시 펼치기</summary><div class="cmp-chapters-body">'
            + who_line(d) + "".join(parts) + "</div></details>")


def marked(name, lines):
    head = f"{start_marker(name)} · 이 블록은 scripts/build_harujido_web_sample_comparison.py --write 로 만듭니다. 직접 고치지 마세요. -->"
    return "".join(INDENT + line + "\n" for line in [head, *lines, end_marker(name)])


def render_lead(a, b) -> str:
    return marked("lead", [
        f'<section class="sample-compare sample-lead" id="sample-compare" aria-labelledby="cmp-title" data-reference-date="{REFERENCE_DATE}" data-rule-version="{RULE_VERSION}">',
        '  <div class="cmp-head">',
        '    <div class="cmp-eyebrow">같은 상황, 다른 사주 · 가상 인물 2명 · 엔진 계산</div>',
        f'    <p class="cmp-dilemma" data-dilemma="shared"><span>두 사람의 같은 고민</span>“{E(DILEMMA)}”</p>',
        '    <h2 id="cmp-title">그래서 같은 고민이 이렇게 다르게 읽혀요</h2>',
        '  </div>',
        f'  <div class="cmp-pair">{takeaway_column(a)}{takeaway_column(b)}</div>',
        '  <p class="cmp-source lh-multi">위 문장은 계산값을 바탕으로 이 예시의 규칙표에서 골라 정리했어요. '
        '사건이나 결과를 예측하지 않고, 퇴사나 잔류를 권하지 않아요. '
        '<a href="#sample-proof">어떻게 풀었는지 계산값 보기</a></p>',
        "</section>",
    ])


def render_proof(a, b) -> str:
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
    return marked("proof", [
        '<section class="sample-compare sample-proof" id="sample-proof" aria-labelledby="proof-title">',
        '  <div class="cmp-head">',
        '    <h2 id="proof-title">어떻게 풀었나요? 계산값과 상세 근거</h2>',
        f'    <p class="cross-summary lh-multi">{E(comparison_summary(a, b))}</p>',
        f'    <p class="lh-multi">같은 고민, 같은 기준일({REFERENCE_DATE})이에요. {year_a["year"]} 세운과 지금 월운의 간지도 두 사람이 같아요'
        f'({E(year_a["pillar"])}, {E(mon_a["pillar"])}). 그런데 아래 표 {len(rows)}개 항목은 <strong data-diff-count="{diff}">{count}</strong> 다르게 계산됐어요.</p>',
        f'    <p class="lh-multi">출생정보가 다르니 원국·대운·자미두수 값이 다른 것은 자연스러워요. 눈여겨볼 곳은 세운·월운 행이에요. '
        f'십성은 일간을 기준으로 정하기 때문에, 같은 {E(year_a["pillar"])} 해라도 일간이 {E(dm_a["stem"])}({E(dm_a["name"])})인 {E(a["character"]["nickname"])}에게는 '
        f'{E(year_a["ten_god"])}, {E(dm_b["stem"])}({E(dm_b["name"])})인 {E(b["character"]["nickname"])}에게는 {E(josa(year_b["ten_god"], "이", "가"))} 돼요. '
        f'이 차이가 같은 규칙표를 거쳐 위의 서로 다른 해석과 행동 단계로 이어져요.</p>',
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
        '  <h3 class="cmp-subtitle">해석의 근거가 된 값</h3>',
        f'  <div class="cmp-evidence">{evidence_column(a)}{evidence_column(b)}</div>',
        '  <p class="cmp-source lh-multi">같은 규칙표를 두 사람에게 똑같이 적용했어요. 고른 문장이 다른 것은 위 계산값(십성·용신 규칙 그룹)이 다르기 때문이에요.</p>',
        '  <h3 class="cmp-subtitle">두 사람의 5장 예시</h3>',
        '  <p class="cmp-intro lh-multi">종합 정밀 풀이의 다섯 장을 두 사람에게 똑같이 적용했어요. 1장은 무료 화면과 같은 계산이고, 2~5장은 본문이 어떤 근거로 채워지는지 보여 주는 예시예요. 월운은 올해 세운에 남은 달까지만 담았어요.</p>',
        f'  <div class="cmp-chapter-list">{chapters(a)}{chapters(b)}</div>',
        '  <p class="cmp-note lh-multi">두 사람 모두 가상의 성인 인물이며, 출생정보는 이 예시를 위해 지어낸 값입니다. 실존 인물의 정보가 아닙니다. '
        '오락과 자기성찰을 위한 참고이며, 고용·의학·투자·법률 결정을 지시하지 않습니다.</p>',
        "</section>",
    ])


def render(data: dict) -> dict:
    """The two generated blocks, keyed by marker name."""
    a, b = data["A"], data["B"]
    return {"lead": render_lead(a, b), "proof": render_proof(a, b)}


# ---------------------------------------------------------------------------
# Committed blocks
# ---------------------------------------------------------------------------
def start_marker(name):
    return f"<!-- sample-comparison-{name}:start"


def end_marker(name):
    return f"<!-- sample-comparison-{name}:end -->"


def split_committed(text: str, name: str):
    """Return (before, block, after); block is None when the markers are absent."""
    start = text.find(INDENT + start_marker(name))
    if start < 0:
        return text, None, ""
    end = text.index(end_marker(name), start) + len(end_marker(name)) + 1  # include the trailing newline
    return text[:start], text[start:end], text[end:]


def build() -> tuple[dict, dict]:
    data = compute_all()
    return data, render(data)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="fail if samples.html differs from the engine output")
    mode.add_argument("--write", action="store_true", help="regenerate both blocks in samples.html")
    parser.add_argument("--samples", type=Path, default=SAMPLES)
    args = parser.parse_args(argv)
    data, fragments = build()
    text = args.samples.read_text(encoding="utf-8")
    rows = comparison_rows(data["A"], data["B"])
    summary = f"{sum(r['differs'] for r in rows)}/{len(rows)} calculated items differ"
    stale = []
    for name in BLOCKS:
        before, committed, after = split_committed(text, name)
        if args.check:
            if committed != fragments[name]:
                stale.append(name)
                sys.stderr.writelines(difflib.unified_diff((committed or "").splitlines(True),
                                                           fragments[name].splitlines(True),
                                                           f"committed {name}", f"engine {name}", n=1))
        elif committed is None:
            print(f"FAIL: {args.samples.name} has no sample-comparison-{name} markers", file=sys.stderr)
            return 1
        else:
            text = before + fragments[name] + after
    if args.check:
        if stale:
            print(f"FAIL: {args.samples.name} comparison block is stale or missing ({', '.join(stale)}); "
                  "run scripts/build_harujido_web_sample_comparison.py --write", file=sys.stderr)
            return 1
        print(f"OK: {args.samples.name} comparison blocks match the engine output ({summary})")
        return 0
    args.samples.write_text(text, encoding="utf-8")
    print(f"wrote comparison blocks to {args.samples} ({summary})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
