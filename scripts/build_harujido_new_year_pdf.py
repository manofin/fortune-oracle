#!/usr/bin/env python3
"""Build an offline Harujido print report.

Install the locked Node dependencies for chart calculation and Playwright with
local Chromium for PDF output. Skyfield and a verified local DE440s kernel are
optional. Previews use pdftoppm or pypdfium2 when installed. The built-in
fallback screenshots the A4 print layout, with the same margins and fonts.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from html import escape, unescape
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import RLock
from urllib.parse import urlsplit
from uuid import uuid4
import zlib

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "web/harujido_web/static"
NOTO = REPO / "plugins/hermes_ext/harujido/fonts/NotoSansCJKkr-Regular.otf"
for directory in (REPO / "plugins", REPO / "web"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from harujido_web.service import (  # noqa: E402
    build_dayun_report, build_natal_marker_reading, build_natal_profile,
    build_natal_summary, build_seun_report, build_ziwei_report,
    calculate_bazi_from_profile, calculate_yongshen, calculate_ziwei_chart,
    evaluate_natal_markers, validate_birth,
)
from harujido_web.chart_boundary import ZIWEI_SOLAR_BASIS, ziwei_clock_limits  # noqa: E402
from hermes_ext.harujido.ziwei_solar import resolve_ziwei_birth_clock  # noqa: E402
from hermes_ext.harujido.ziwei_board_html import render_ziwei_board_css, render_ziwei_board_html  # noqa: E402
from hermes_ext.harujido.bazi_runtime import reuse_runtime  # noqa: E402
from hermes_ext.harujido.integrated_report import build_integrated_report  # noqa: E402
from hermes_ext.harujido.new_year_monthly import build_monthly_reflection, localize_seun  # noqa: E402
from hermes_ext.harujido.new_year_timing import (  # noqa: E402
    CHECK, COPY, GATHER, NOTICE, build_calendar, pick_periods,
)
from hermes_ext.harujido.reading_narrative import SUPPORTING_METHODS, SUPPORTING_TITLE  # noqa: E402
from hermes_ext.harujido.seun_report import ELEMENT_LABELS, MONTH_PRACTICE  # noqa: E402
from hermes_ext.harujido.ziwei_extras import build_ziwei_period_overlay, build_ziwei_palace_extras

SYSTEMS = {"bazi": "사주", "ziwei": "자미두수", "western": "서양 점성술",
           "vedic": "베딕 점성술", "qimen": "기문둔갑"}
PILLARS = {"year": "년주", "month": "월주", "day": "일주", "time": "시주"}
MONTH_FOLLOWUP = {
    "비견": "{month}에 따로 비워 두었던 내 시간을 돌아보세요. 지금도 그 여백이 지켜지고 있는지 확인해 보세요.",
    "겁재": "{month}에 나눈 공동 역할과 마무리를 돌아보세요. 한쪽에 쏠린 몫이 있다면 다시 조정해 보세요.",
    "식신": "{month}에 고른 작업이 어디까지 이어졌는지 살펴보세요. 다음 한 걸음을 달력에 적어 보세요.",
    "상관": "{month}에 줄이기로 했던 반복 업무를 돌아보세요. 실제로 시간이 줄었는지 확인해 보세요.",
    "편재": "{month}에 답할 기한을 정했던 제안을 돌아보세요. 보류 중인 선택은 결론 날짜를 새로 잡아 보세요.",
    "정재": "{month}에 점검했던 고정 지출 항목을 다시 펼쳐 보세요. 늘거나 줄어든 흐름이 이어지는지 확인해 보세요.",
    "편관": "{month}에 우선순위를 정해 처리했던 마감 일정을 돌아보세요. 지금 겹치는 일정에도 같은 기준을 적용해 보세요.",
    "정관": "{month}에 정했던 인계·마무리 기준을 돌아보세요. 다음 사람이 바로 이어받을 수 있는지 점검해 보세요.",
    "편인": "{month}에 남겨 두었던 질문을 다시 읽어 보세요. 그동안 새로 찾은 단서나 달라진 생각을 적어 보세요.",
    "정인": "{month}에 정리했던 배움을 지금 말로 다시 설명해 보세요. 더 또렷해진 부분과 헷갈리는 부분을 나눠 적어 보세요.",
}
REQUIRED = ("입춘", "절기", "교차 해석", "예측하지 않")
FORBIDDEN = ("교차 검증", "100%", "적중", "보장", "액운", "운명 확정", "이 화면", "UTC+8", "중국 표준시")
SCOPE_MARK = "계산 범위:"
PARTIAL_REPORT_ERROR = (
    "판매용 기본 리포트는 출생시각과 다섯 체계 전체가 필요합니다. "
    "일부 체계 리포트를 의도적으로 만들려면 --allow-partial을 함께 지정하세요."
)
WEB_URL = re.compile(r"https?://|(?<![:/])//[a-z0-9][^/\s<>]*\.[a-z]{2,}", re.I)
EPHEMERIS_LOCK = RLock()

SAMPLES = (
    ("sample-01-daon", dict(display_name="다온", birth_date="2002-09-14", birth_time="04:30",
                            gender="female", timezone="Asia/Seoul", latitude=37.57, longitude=126.98)),
    ("sample-02-seojun", dict(display_name="서준", birth_date="1987-11-22", birth_time="15:40",
                              gender="male", timezone="Asia/Seoul", latitude=35.18, longitude=129.08)),
    ("sample-03-yujin", dict(display_name="유진", birth_date="1993-06-08", birth_time="09:20",
                             gender="female", timezone="America/New_York",
                             latitude=40.71, longitude=-74.01)),
)


@contextmanager
def _ephemeris_scope(ephemeris):
    key = "HARUJIDO_EPHEMERIS_PATH"
    with EPHEMERIS_LOCK:
        if ephemeris is None:
            yield
            return
        previous = os.environ.get(key)
        os.environ[key] = str(Path(ephemeris).resolve())
        try:
            yield
        finally:
            if previous is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = previous


def assemble_new_year_report(profile, *, year=2027, ephemeris=None, integrated_report_fn=None,
                             allow_partial=False):
    """Assemble calculated facts and their report copy using only local engines."""
    profile = validate_birth(profile, allow_location=True)
    if type(year) is not int or not 1801 <= year <= 2099:
        raise ValueError("리포트 연도는 1801~2099년이어야 합니다.")
    birth_date, clock, gender = (profile[k] for k in ("birth_date", "birth_time", "gender"))
    if not allow_partial and not clock:
        raise ValueError(PARTIAL_REPORT_ERROR)
    with _ephemeris_scope(ephemeris), reuse_runtime():
        # Request a date inside the first bridge month. Print uses its Korean boundary below.
        bazi = calculate_bazi_from_profile(profile, reference_date=f"{year}-02-06")
        if not bazi.ok or not bazi.eight_char or not bazi.elements:
            raise ValueError("사주를 계산하지 못했습니다. 출생정보와 로컬 계산 의존성을 확인해 주세요.")
        if not bazi.seun or bazi.seun["year"] != year:
            raise ValueError("요청한 연도의 절기 기반 세운과 월운을 계산하지 못했습니다.")
        localized = localize_seun(bazi.seun)
        ref_date = localized["start_date"]
        eight_char = {key: value for key, value in bazi.eight_char.items() if value}
        seun = build_seun_report(eight_char, localized, ref_date)
        if seun["status"] != "ready" or seun["seun"]["year"] != year:
            raise ValueError("요청한 연도의 절기 기반 세운과 월운을 계산하지 못했습니다.")
        seun.update(source=localized["source"], standard_time=localized["standard_time"])
        for month, local in zip(seun["months"], localized["months"], strict=True):
            month.update(term=local["term"], start_kst=local["start_kst"],
                         practice=MONTH_PRACTICE[month["ten_god"]])
        dayun = build_dayun_report(eight_char, bazi.dayun, birth_date, gender, current_year=year)
        if not allow_partial and dayun["status"] != "ready":
            raise ValueError(PARTIAL_REPORT_ERROR)
        # March follows lunar New Year even when the solar term comes first.
        ziwei_date = f"{year}-03-01"
        raw_ziwei = ziwei_clock = None
        if clock and gender in ("male", "female"):
            ziwei_clock = resolve_ziwei_birth_clock(
                birth_date, clock, timezone_name=profile.get("timezone") or "Asia/Seoul",
                longitude=profile.get("solar_longitude"), use_true_solar_time=profile.get("use_true_solar_time"),
                birth_time_precision=profile.get("birth_time_precision", "exact"),
            )
            raw_ziwei = calculate_ziwei_chart(ziwei_clock["effective_birth_date"],
                                              ziwei_clock["effective_birth_time"], gender, target_date=ziwei_date)
        ziwei = build_ziwei_report(raw_ziwei, birth_date=birth_date, birth_time=clock,
                                   gender=gender, reference_date=ziwei_date)
        if not allow_partial and ziwei["status"] != "ready":
            raise ValueError(PARTIAL_REPORT_ERROR)
        if ziwei_clock and ziwei_clock["applied"] and ziwei["status"] == "ready":
            ziwei["basis"] = ZIWEI_SOLAR_BASIS
            if ziwei_clock["dst_notice"]:
                ziwei["basis"] += " (" + ziwei_clock["dst_notice"]["message"] + ")"
            ziwei["limits"][:3] = ziwei_clock_limits(ziwei["basis"])
        if ziwei["status"] == "ready":
            ziwei["period"] = build_ziwei_period_overlay(raw_ziwei, ziwei["palaces"], ziwei_date)
            ziwei["extras"] = build_ziwei_palace_extras(raw_ziwei)
        integrated = (integrated_report_fn or build_integrated_report)(profile)
    if not allow_partial:
        used = {m.get("method") for m in integrated.get("methods", []) if m.get("used_in_reading")}
        if used != set(SYSTEMS):
            raise ValueError(PARTIAL_REPORT_ERROR)
    natal = build_natal_profile(eight_char)
    markers = evaluate_natal_markers(eight_char)
    confirmed = {key: eight_char[key] for key in markers["coverage"]["available_positions"]}
    yongshen = calculate_yongshen(confirmed)
    summary = build_natal_summary(confirmed, natal, markers, yongshen)
    monthly = build_monthly_reflection(seun, confirmed, dayun, yongshen, integrated["chapters"])
    timing = pick_periods(monthly["months"], confirmed, dayun)
    return dict(profile=profile, year=year, reference_date=ref_date, eight_char=eight_char,
                elements=bazi.elements, natal_profile=natal, natal_markers=markers,
                natal_marker_reading=build_natal_marker_reading(markers), natal_summary=summary,
                dayun=dayun, seun=seun, ziwei=ziwei, integrated=integrated, monthly=monthly, timing=timing)


def _print_css():
    fonts = (STATIC / "fonts.css").read_text(encoding="utf-8")
    fonts = fonts.replace("/assets/fonts/", (STATIC / "fonts").as_uri() + "/")
    print_css = PRINT_CSS.replace("/assets/icons/", (STATIC / "icons").as_uri() + "/")
    web_css = (STATIC / "style.css").read_text(encoding="utf-8")
    tokens = "\n".join(re.findall(r"^  --sys-.*", web_css, re.M)[:len(SYSTEMS)])
    bindings = "\n".join(re.findall(r"^\[data-method=[a-z]+\] \{ --sys-accent:.*", web_css, re.M))
    return fonts + f'\n@font-face {{font-family: "Noto Report"; src: url("{NOTO.as_uri()}");}}\n' + (
        ":root {\n" + tokens + "\n}\n" + bindings + print_css
    )


PRINT_CSS = """
@page {
  size: A4; margin: 16mm 15mm 18mm 15mm;
  @bottom-left { content: "하루지도"; color: #53675c; font: 9pt Pretendard; }
  @bottom-right { content: counter(page) " / " counter(pages); color: #53675c; font: 9pt Pretendard; }
}
@page :first { @bottom-left { content: none; } @bottom-right { content: none; } }
:root {
  --paper:#f6f4ed; --white:#fffdf7; --ink:#192f29; --green:#174d3d;
  --muted:#53675c; --line:#c9cfc2; --accent:#a6422d;
  --wood:#2d7250; --fire:#a64835; --earth:#80602b; --metal:#52646b; --water:#35577a;
  print-color-adjust: exact; -webkit-print-color-adjust: exact;
}
* { box-sizing: border-box; }
html { background: var(--paper); }
body {
  margin:0; color:var(--ink); font:10.5pt/1.52 Pretendard,"Noto Report",sans-serif;
  word-break:keep-all; overflow-wrap:anywhere;
}
.sheet + .sheet { break-before:page; page-break-before:always; }
h1,h2,h3,p,ul,dl { margin:0 0 3mm; }
h1,h2,h3 { line-height:1.16; color:var(--green); break-after:avoid; }
h1 { font-size:39pt; letter-spacing:-.027em; margin:6mm 0; }
h2 { font-size:25pt; letter-spacing:-.035em; margin-bottom:5mm; }
h3 { font-size:13pt; margin-bottom:2mm; }
p { orphans:2; widows:2; }
ul { padding-left:5mm; }
li { margin-bottom:1.5mm; }
small,.small { font-size:9pt; }
.muted { color:var(--muted); }
.kicker { font-weight:720; color:var(--accent); margin:0 0 3mm; font-size:10pt; }
.card,.method,.note,.worksheet, tr, .paired, .entry { break-inside:avoid; }
.card,.note,.method,.worksheet {
  background:var(--white); border:1px solid var(--line);
  padding:3.5mm 4mm; margin-bottom:3mm; border-radius:2mm;
}
.card p:last-child,.note p:last-child,.method p:last-child { margin-bottom:0; }
.note { border-left:1mm solid var(--green); }
.method { background:var(--sys-bg,var(--white)); border-left:1mm solid var(--sys-accent,var(--line));
  padding:2.4mm 3.5mm; margin-bottom:2mm; }
.method p { margin-bottom:1.5mm; }
.badge { display:inline-block; color:var(--sys-ink); background:var(--sys-bg); font-size:9pt;
  border:1px solid var(--sys-border); padding:0 2mm; margin:0 1mm 1mm 0; border-radius:3mm; font-weight:680; }
.cross-pole { padding:1px 5px 2px; border-radius:4px; border-bottom:2px solid var(--sys-accent);
  background:var(--sys-bg); color:var(--sys-ink); font-weight:760; white-space:nowrap; }
.cross { line-height:1.6; }
.cross-card { border-top:1mm solid var(--green); }
.cover { padding:5mm 0 0; }
.cover h1 { margin:5mm 0; }
.cover-emblem { width:22mm; height:22mm; display:block; margin-bottom:5mm;
  background:url("/assets/icons/compass-full-light.svg") center / contain no-repeat; }
.recipient { font-size:17pt; color:var(--green); font-weight:700; }
.cover .period { margin-bottom:6mm; }
.cover .note { margin-top:3mm; padding:3mm 4mm; }
.cover .note p { margin-bottom:2mm; }
.cover .note p:last-child { margin-bottom:0; }
.cover .toc { margin:4mm 0 0; padding-block:3mm; font-size:9.5pt; line-height:1.32; }
.toc h4 { margin:0 0 1.2mm; color:var(--green); font-size:10pt; }
.toc ul { margin:0; padding-left:4mm; }
.toc li { margin-bottom:.35mm; }
.grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:3mm; }
table { width: calc(50% + 50%); border-collapse:collapse; margin:0 0 4mm; background:var(--white); }
th,td { text-align:left; padding:2mm 2.5mm; border-bottom:1px solid var(--line); vertical-align:top; }
thead { background:var(--green); color:white; }
.pillar td,.pillar th { text-align:center; }
.ganzhi { font-size:15pt; font-weight:750; }
.years,.dates { white-space:nowrap; font-variant-numeric:tabular-nums; }
.compact td,.compact th { padding:1.5mm 2mm; }
.month-table { table-layout:fixed; font-size:9pt; line-height:1.27; margin-bottom:2mm; }
.month-table th,.month-table td { padding:1mm 1.4mm; }
.month-table th:nth-child(1) { width:15%; }
.month-table th:nth-child(2) { width:16%; }
.month-table th:nth-child(3) { width:14%; }
.month-table .dates { font-size:8.5pt; }
.month-contact { color:var(--green); font-weight:650; }
#months .note { padding:2mm 3mm; font-size:9pt; line-height:1.35; margin-bottom:2mm; }
#months .note p { margin-bottom:1mm; }
#months .note p:last-child { margin-bottom:0; }
.month-limits { font-size:8.5pt; line-height:1.35; }
.month-limits p { margin-bottom:1mm; }
.chapter { font-size:10pt; line-height:1.45; }
.chapter .method { padding:2mm 3.5mm; }
.chapter .card { padding:3mm 4mm; }
#limits dl { font-size:9.5pt; line-height:1.42; gap:1mm 4mm; }
#limits .entry { margin-bottom:1mm; }
#limits .card p { margin-bottom:2mm; }

tr.current { background:#dcebe1; font-weight:700; }
.elements { display:grid; grid-template-columns:repeat(5,minmax(0,1fr)); gap:3mm; margin:0 0 4mm; }
.track { background:#e0e4d9; height:2mm; border-radius:1mm; }
.fill { display:block; height:2mm; border-radius:1mm; }
.footnote { color:var(--muted); border-top:1px solid var(--line); padding-top:2mm; }
.entry { margin-bottom:2.2mm; }
.entry dt { color:var(--green); font-weight:730; }
.entry dd { margin:0; }
.worksheet { padding:3mm 4mm; font-size:10pt; }
.worksheet p { margin-bottom:1.5mm; }
.worksheet .kicker { font-size:9pt; }
.write-line { margin:2mm 0 1mm; border-bottom:1px solid var(--line); min-height:10mm; }
#timing h2 { margin-bottom:3mm; }
#timing .lead { margin-bottom:5mm; max-width:160mm; }
.strip { display:grid; grid-template-columns:repeat(12,1fr); gap:1mm; margin:0 0 6mm; padding:0; list-style:none; }
.strip li { margin:0; padding:1.6mm 0 1.4mm; text-align:center; font-size:9pt; line-height:1.3;
  border-top:1.2mm solid var(--line); color:var(--muted); }
.strip small { display:block; min-height:1.3em; font-size:8pt; }
.strip .on-gather { border-color:var(--green); color:var(--green); font-weight:720; }
.strip .on-check { border-color:var(--accent); color:var(--accent); font-weight:720; }
.sides { display:grid; grid-template-columns:1fr 1fr; column-gap:9mm; }
.sides h3 { font-size:16pt; margin:0 0 1mm; padding-bottom:2mm; border-bottom:.6mm solid currentColor; }
.sides .on-check h3,.sides .on-check .why { color:var(--accent); }
.period-card { padding:3.4mm 0 3.6mm; border-bottom:1px solid var(--line); break-inside:avoid; }
.period-card:last-child { border-bottom:0; }
.period-card .when { font-size:13pt; font-weight:740; margin:0; font-variant-numeric:tabular-nums; }
.period-card .why { margin:.6mm 0 0; font-weight:680; color:var(--green); }
.period-card .basis { margin:.2mm 0 2mm; font-size:9pt; color:var(--muted); }
.period-card dl { margin:0; display:grid; grid-template-columns:14mm 1fr; row-gap:1.3mm; font-size:10pt; line-height:1.45; }
.period-card dt { color:var(--muted); font-weight:650; font-size:9.5pt; }
.period-card dd { margin:0; }
.timing-notes { margin-top:3mm; padding-top:2.5mm; border-top:1px solid var(--line); font-size:9pt; color:var(--muted); }
.timing-notes p { margin:0 0 1mm; }
@media screen {
  .sheet { width:210mm; min-height:297mm; margin:6mm auto; padding:16mm 15mm 18mm; }
}
"""


def _paragraph(text, label=""):
    return f'<p>{f"<strong>{escape(label)}</strong> " if label else ""}{escape(text)}</p>' if text else ""


def _paragraphs(lines):
    return "".join(_paragraph(line) for line in lines)


def _badge(system):
    method = "bazi" if system == "saju" else system
    return (f'<span class="badge" data-method="{method}">{SYSTEMS[method]}</span>'
            if method in SYSTEMS else "")


def _badges(systems):
    return "".join(map(_badge, systems))


def _cross_summary(block):
    if not block or not block["text"]:
        return ""
    text = block["text"]
    pieces, offset = [], 0
    for item in block.get("highlights", []):
        start, end = item["start"], item["end"]
        method = "bazi" if item["system"] == "saju" else item["system"]
        if method not in SYSTEMS or not offset <= start < end <= len(text):
            raise ValueError("교차 요약 강조 범위를 확인해 주세요.")
        pieces.append(escape(text[offset:start]))
        pieces.append(f'<span class="cross-pole" data-method="{method}">{escape(text[start:end])}</span>')
        offset = end
    pieces.append(escape(text[offset:]))
    title = escape(block.get("section_title", "교차 요약"))
    return (f'<div class="card cross-card"><h3>{title}</h3>'
            + _badges(block.get("systems", [])) + f'<p class="cross">{"".join(pieces)}</p></div>')


def _table(headings, rows, *, css="", current=None):
    header = "".join(f"<th scope=\"col\">{escape(heading)}</th>" for heading in headings)
    body = []
    for index, row in enumerate(rows):
        cells = "".join(f"<td>{cell}</td>" for cell in row)
        body.append(f'<tr class="current">{cells}</tr>' if index == current else f"<tr>{cells}</tr>")
    return f'<table class="{css}"><thead><tr>{header}</tr></thead><tbody>{"".join(body)}</tbody></table>'


def _pillar_table(bundle, detailed=False):
    pillars = bundle["eight_char"]
    keys = [k for k in PILLARS if pillars.get(k)]
    rows = [[f'<strong class="ganzhi">{escape(pillars[k])}</strong>' for k in keys]]
    if detailed:
        placements = bundle["natal_profile"]["pillars"]
        rows.extend([escape(placements.get(k, {}).get(field, "—")) for k in keys]
                    for field in ("stem_ten_god", "branch_ten_god"))
    return _table([PILLARS[k] for k in keys], rows, css="pillar")


def _sheet(identifier, title, body, kicker="", *, css=""):
    return (f'<section class="sheet {css}" id="{identifier}">'
            f'{f"""<p class="kicker">{escape(kicker)}</p>""" if kicker else ""}'
            f'<h2>{escape(title)}</h2>{body}</section>')


def _birth_date_label(profile):
    def korean(iso, leap=False):
        year, month, day = map(int, iso.split("-"))
        return f"{year}년 {'윤' if leap else ''}{month}월 {day}일"

    solar = "양력 " + korean(profile["birth_date"])
    if profile["birth_calendar"] == "solar":
        return solar
    lunar = korean(profile["birth_date_input"], profile["birth_leap_month"])
    return f"음력 {lunar}({solar})"


def _theme_chapters(integrated):
    return [chapter for chapter in integrated["chapters"]
            if chapter["group"] == "themes" and chapter.get("claim_ids") != []]


def _cover(bundle, include_raw_birth, *, include_birth_date=False):
    year, profile = bundle["year"], bundle["profile"]
    annual = bundle["seun"]["seun"]
    title = f"{year} 하루지도 —<br>나의 한 해 사용설명서"
    raw = ""
    if include_raw_birth:
        # Preserve the original solar ISO display for existing raw HTML callers.
        label = (_birth_date_label(profile) if profile["birth_calendar"] == "lunar"
                 else f'양력 {profile["birth_date"]}')
        raw = _paragraph(" ".join(v for v in (label, profile["birth_time"]) if v), "출생정보")
    elif include_birth_date:
        raw = _paragraph(_birth_date_label(profile), "입력한 생일")
    methods = bundle["integrated"]["methods"]
    theme_items = "".join(f'<li>{escape(chapter["title"])}</li>'
                          for chapter in _theme_chapters(bundle["integrated"]))
    used = [m["method"] for m in methods if m["used_in_reading"]]
    omitted = {}
    unknown_time = not profile["birth_time"]
    missing_gender = profile["gender"] not in ("male", "female")
    for method in methods:
        if method["used_in_reading"]:
            continue
        reason = method["reason"]
        if unknown_time:
            reason = "출생시각 미상"
        elif method["method"] == "ziwei" and missing_gender:
            reason = "성별 미입력"
        elif "천체력 미설치(DE440s)" in reason:
            reason = "천체력 미연결"
        omitted.setdefault(reason, []).append(method["label"])
    dayun = bundle["dayun"]
    coverage = _badges(used)
    if omitted or unknown_time or dayun["status"] != "ready":
        excluded = " / ".join(f'{", ".join(labels)} ({reason})' for reason, labels in omitted.items())
        clock_note = ""
        if unknown_time:
            confirmed = [label for key, label in PILLARS.items() if bundle["eight_char"].get(key)]
            if len(confirmed) == 3:
                clock_note = "출생시각 미상으로 시주를 제외하고 생년·생월·생일 3주 기준으로 계산했습니다."
            else:
                pillars = "·".join(confirmed)
                clock_note = ("출생시각 미상으로 시주를 제외했습니다. 절기 경계가 겹쳐 "
                              f"확인된 {pillars}만으로 계산했습니다.")
        coverage = (f'<div class="note"><div><strong>해석 포함:</strong> {coverage}</div>'
                    + _paragraph(excluded or "없음", "해석 제외:") + _paragraph(clock_note) + "</div>")
    current = _paragraph("· 사주 대운", "현재 구간")
    toc_dayun = "현재 대운"
    if dayun["status"] != "ready":
        reason = ("출생시각 미상" if unknown_time else
                  "성별 미입력" if missing_gender else dayun["reason"])
        current = _paragraph(f"· {reason}", "사주 대운 미산출")
        toc_dayun = "사주 대운 미산출"
    elif dayun["current_index"] is None:
        current = _paragraph("· 기준 연도 구간 밖(전체 대운 표 제공)", "대운 표")
        toc_dayun = "대운 표 (기준 연도 밖)"
    return f"""<section class="sheet" id="cover"><div class="cover"><span class="cover-emblem" aria-hidden="true"></span>
      <h1>{title}</h1>
      <p class="recipient">{escape(profile["display_name"] or "독자")} 님께</p>{raw}
      <p class="period">{year} {annual["pillar_korean"]}({annual["pillar"]})년
      · 입춘부터 다음 입춘 전날까지<br>{annual["start_date"]} ~ {annual["end_date"]} (한국 시간)
      <br>날짜는 사주 기준</p>
      <h3>사주 원국</h3>{_pillar_table(bundle)}
      <div>{coverage}</div>
      <div class="note">
        <p><strong>타고난 성향</strong> · 5체계 교차 해석 틀에서 계산 가능한 관점을 사용합니다.</p>
        {current}
        <p><strong>{year}년·12개월 흐름</strong> · 사주 세운·월운(입춘·절기 기준)</p>
        <p>일어날 사건을 예측하지 않는 자기성찰용 참고 자료입니다.</p>
      </div>
      <nav class="toc card" aria-labelledby="toc-title">
        <h3 id="toc-title">이 리포트의 구성</h3>
        <div class="grid">
          <div><h4>1부 성향</h4><ul>
            <li>한눈에 보기</li><li>원국 요약</li>{"<li>자미두수 12궁 명반</li><li>자미두수 유년과 격국</li>" if bundle["ziwei"].get("period") else ""}{theme_items}
          </ul></div>
          <div><h4>2부 시기</h4><ul>
            <li>{toc_dayun}</li><li>힘을 모을 때와 점검할 때</li><li>{year}년 12개월 흐름</li>
            <li>분기별 실천 메모</li><li>계산 근거</li><li>용어와 한계</li>
          </ul></div>
        </div>
      </nav></div></section>"""


def _overview(bundle):
    integrated, seun = bundle["integrated"], bundle["seun"]
    lead, annual = integrated["lead"], seun["seun"]
    boundary = "".join(_paragraph(row["text"], row["label"]) for row in lead["boundary"])
    analogy = _paragraph(
        "같은 방을 서로 다른 창으로 보면 먼저 눈에 들어오는 곳이 달라요. "
        "이 리포트에서도 한 생활 장면을 여러 체계의 관점으로 살펴봐요.", "생활 비유"
    ) + _paragraph(lead["analogy"], "생활에서 확인하기")
    return _sheet("overview", f'{bundle["year"]} 한눈에 보기', f"""
      {_cross_summary(integrated["cross_summary_block"])}
      <div class="card">{_paragraph(lead["conclusion"], "한 줄 결론")}{analogy}</div>
      <div class="note">{boundary}</div>
      <div class="card"><h3>{annual["pillar_korean"]}({annual["pillar"]})년의 읽기</h3>
        <p class="small muted">입춘 기준 {annual["start_date"]} ~ {annual["end_date"]} (한국 시간)</p>
        {_paragraphs(seun[key] for key in ("interpretation", "reflection", "caution"))}</div>
      {_cross_summary(integrated.get("supporting_summary_block"))}""")


def _natal(bundle):
    elements = bundle["elements"]
    colors = ("wood", "fire", "earth", "metal", "water")
    bars = []
    for label, color in zip(ELEMENT_LABELS.values(), colors):
        count = int(elements.get(label, 0))
        width = 100 * count / max(1, max(elements.values()))
        bars.append(f'<div>{label} <strong>{count}</strong><div class="track">'
                    f'<span class="fill" style="width:{width:.2f}%;background:var(--{color})"></span></div></div>')
    nayin = bundle["natal_profile"]["day_pillar_nayin"]
    summary = bundle["natal_summary"]
    marker_parts = bundle["natal_marker_reading"]["summary"]["parts"]
    marker = f'{marker_parts["bucket_lead"]} {marker_parts["pillar_focus"]}'
    ziwei = bundle["ziwei"]
    ziwei_html = _paragraph(ziwei["reason"])
    if ziwei["status"] == "ready":
        palace_rows = []
        for palace in ziwei["palaces"]:
            if palace["id"] in ("ming", "career", "wealth", "spouse") or palace["is_body_palace"]:
                stars = "·".join(star["korean"] for star in palace["main_stars"])
                palace_rows.append(tuple(map(escape, (palace["name"], palace["ganzhi"],
                                                      stars or palace["borrowing_note"] or "공궁"))))
        ziwei_html = _paragraphs(ziwei["summary"][:2]) + _table(("주요 궁", "간지", "주성·차성"), palace_rows, css="compact")
    report_text = "".join(_paragraph(line["text"], line["label"]) for line in summary["lines"])
    return _sheet("natal", "원국 요약", f"""
      {_pillar_table(bundle, detailed=True)}
      <p class="small muted">표의 아래 두 줄은 각각 천간 십성과 지지 본기 십성입니다.</p>
      <div class="elements">{"".join(bars)}</div>
      {_paragraph(f'{nayin["name"]}({nayin["hanja"]}) · {nayin["image"]}', "일주 납음")}
      <div class="card"><h3>{escape(summary["headline"])}</h3>{report_text}</div>
      {_paragraph(marker, "신살")}
      <h3>자미두수</h3>{ziwei_html}""")


def _ziwei_board(bundle):
    ziwei = bundle["ziwei"]
    if not ziwei.get("period"):
        return ""
    board = render_ziwei_board_html(ziwei, period_overlay=ziwei.get("period"), interactive=False)
    return _sheet("ziwei-board", "자미두수 12궁 명반",
                  _paragraph("명궁에서 점선을 따라가면 함께 읽는 세 궁을 볼 수 있어요. "
                             "각 궁의 나이는 대한의 허세 범위이며, 별 옆의 록·권·과·기는 생년 사화예요.") + board)


def _ziwei_year(bundle):
    report = bundle["ziwei"]
    period = report.get("period")
    if not period:
        return ""
    annual, month = period["yearly"], period["monthly"]
    lead = (f'{period["reference_date"]} 기준 · 유년궁 {annual["ganzhi"]}은 본명 {annual["palace"]}, '
            f'유월궁 {month["ganzhi"]}은 본명 {month["palace"]}에 놓입니다.')
    rows = []
    for item in annual["sihua"]:
        same = [f'{m["decadal_label"]} {m["decadal_star"]}' for m in period["overlay"]
                if m["label"] == item["label"]]
        rows.append(tuple(map(escape, (item["label"], item["star"], item["palace"] or "미상",
                                       " · ".join(same) or "—"))))
    decade = period["decadal_ganzhi"] or "미산출"
    table = _table(("유년 사화", "별", "본명 궁", f"같은 궁의 대한 사화 ({decade})"), rows, css="compact")
    cards = []
    detected = [r for r in report["formations"]["rules"] if r["status"] == "detected"]
    seen_scopes = set()
    for rule in sorted(detected, key=lambda r: r["scope"] == "ming_only")[:3]:
        c = rule["conditions"]
        title = escape(f'{rule["label"]}({rule["hanja"]})')
        modifiers = ""
        if rule["scope"] not in seen_scopes:
            seen_scopes.add(rule["scope"])
            scope = "명궁" if rule["scope"] == "ming_only" else "삼방사정 공통"
            modifiers = (_paragraph(" · ".join(c["bonus"]) or "별도 표식 없음", scope + " 강화 조건")
                         + _paragraph(" · ".join(c["tensions"]) or "별도 표식 없음", scope + " 긴장 변수"))
        cards.append(f'<div class="card"><h3>{title}</h3>'
                     + _paragraph(" · ".join(c["required"]), "필수 배치")
                     + modifiers
                     + _paragraph(rule["reflection"]) + "</div>")
    markers = [f'{s["korean"]}({s["hanja"]}) · {p["name"]}' for p in report["palaces"]
               for s in report["extras"][str(p["branch_index"])]["adjective_stars"]
               if s["korean"] in ("홍란", "천희")]
    note = " / ".join(markers) + " — 가까운 사람과 기쁨을 나눈 순간을 떠올려 보세요."
    return _sheet("ziwei-year", f'{bundle["year"]}년 자미두수',
                  '<div class="card">' + _paragraph(lead) + table + '</div>'
                  + "".join(cards) + '<div class="note">' + _paragraph(note, "참고 표식") + '</div>',
                  "유년과 대한 · 본명 격국")


def _supporting(cards):
    return f'<h3>{SUPPORTING_TITLE}</h3>' + "".join(cards) if cards else ""


def _chapter(chapter):
    blocks = chapter["paragraph_blocks"]
    summary = blocks[0]
    cards, supporting = [], []
    for block in blocks[1:]:
        system = block["system"]
        method = "bazi" if system == "saju" else system
        if method not in SYSTEMS:
            method = "cross"
        target = supporting if method in SUPPORTING_METHODS else cards
        target.append(f'<div class="method" data-method="{method}">'
                      + _badges(block.get("systems", [])) + _paragraph(block["text"]) + "</div>")
    footnote = _paragraph(chapter["basis"].partition(SCOPE_MARK)[0].strip(), "원국 근거")
    if footnote:
        footnote = f'<div class="footnote small">{footnote}</div>'
    practice = (_paragraph(chapter["scene"], "생활 장면 예시")
                + _paragraph(chapter["practice"], "실천 제안") + _paragraph(chapter["closing"]))
    if practice:
        practice = f'<div class="card">{practice}</div>'
    return _sheet(chapter["id"], chapter["title"], f"""
      <div class="card"><h3>{escape(summary.get("headline") or chapter["question"])}</h3>
      {_paragraph(summary["text"])}</div>
      {"".join(cards)}{practice}{_supporting(supporting)}{footnote}""", "타고난 성향", css="chapter")


def _dayun(bundle):
    data, year = bundle["dayun"], bundle["year"]
    if data["status"] != "ready":
        return _sheet("dayun", "사주 대운 미산출", f'<div class="note">{_paragraph(data["reason"])}</div>')
    rows = [[f'<span class="years">{c["start_year"]}–{c["end_year"]}</span>',
             f'{c["age_from"]}–{c["age_to"]}세',
             escape(f'{c["pillar"]} {c["pillar_korean"]}'),
             escape(f'{c["stem_element"]} · {c["branch_element"]}'),
             escape(c["ten_god"]), "현재 구간" if c["is_current"] else ""] for c in data["cycles"]]
    summary = data["summary"]
    if year < data["cycles"][0]["start_year"]:
        summary = [line.replace("에 시작되었습니다", "에 시작하는 것으로 계산됩니다") for line in summary]
    html = _paragraphs(summary) + _table(
        ("연도", "연 나이", "간지", "오행", "십성", f"{year}년 기준"), rows,
        css="compact", current=data["current_index"])
    title = "사주 대운 표와 기준 연도"
    if data["current_index"] is not None:
        title = "현재 대운과 인생의 위치"
        html += (f'<div class="card">{_paragraph(data["interpretation"], "구간 해석")}'
                 + _paragraph(data["reflection"], "성찰과 실천") + "</div>")
    html += f'<div class="small muted">{_paragraphs(data.get("limits", []))}</div>'
    return _sheet("dayun", title, html, "사주 대운")


def _timing(bundle):
    year, periods = bundle["year"], bundle["timing"]
    has_cycle = bundle["dayun"]["current_index"] is not None
    marked = {period.start.isoformat(): period.side for period in periods}
    strip = []
    for month in bundle["monthly"]["months"]:
        side = marked.get(month["start_date"])
        css = {GATHER: ' class="on-gather"', CHECK: ' class="on-check"'}.get(side, "")
        word = {GATHER: "모으기", CHECK: "점검"}.get(side, "")
        # The solar year ends in January of the next calendar year.
        label = f'{"" if month["start_date"][:4] == str(year) else f"’{(year + 1) % 100:02} "}{month["calendar_month"]}월'
        strip.append(f"<li{css}>{label}<small>{word}</small></li>")
    sides = []
    for side, css in ((GATHER, "on-gather"), (CHECK, "on-check")):
        cards = []
        for period in (period for period in periods if period.side == side):
            copy, start, end = period.copy, period.start, period.end
            when = (f'{"" if start.year == year else f"{start.year}년 "}{start.month}월 {start.day}일'
                    f' ~ {end.month}월 {end.day}일')
            cards.append(f"""<article class="period-card"><p class="when">{when}</p><p class="why">{escape(copy.meaning)}</p>
              <p class="basis">{escape(" · ".join((copy.label, *period.also)))} / {escape(period.evidence)}</p>
              <dl><dt>할 일</dt><dd>{escape(copy.do)}</dd><dt>미룰 일</dt><dd>{escape(copy.defer)}</dd>
              <dt>질문</dt><dd>{escape(copy.question)}</dd></dl></article>""")
        moved = any(COPY[kind].side == side for period in periods for kind in period.others)
        empty = ("해당하는 달이 모두 점검할 때와 겹쳐, 근거를 그쪽에 함께 적었어요." if moved
                 else "올해는 규칙에 걸린 달이 없어요.")
        body = "".join(cards) or f'<p class="period-card">{empty}</p>'
        sides.append(f'<div class="{css}"><h3>{side}</h3>{body}</div>')
    mine = "내 사주나 지금의 10년 흐름(대운)과" if has_cycle else "내 사주와"
    branches = "태어난 날과 대운" if has_cycle else "태어난 날"
    return _sheet("timing", f"{year}년, 힘을 모을 때와 점검할 때", f"""
      <p class="lead">열두 달 가운데 {mine} 글자가 맞닿는 달만 골랐어요.
      큰 결정을 앞두고 언제 한 번 더 살펴볼지 정할 때 쓰세요.</p>
      <ol class="strip">{"".join(strip)}</ol>
      <div class="sides">{"".join(sides)}</div>
      <div class="timing-notes"><p>고른 규칙: {branches}의 아래 글자가 이달과 육합·충을 이룰 때, 태어난 날과 이달이 같은 글자로 겹칠 때,
      태어난 날의 글자가 든 삼합을 이달 글자가 완성할 때예요. 한 달에 여럿이 걸리면 점검을 먼저 적어요.</p>
      <p>{NOTICE} 투자·의료·법률 문제는 전문가와 상의하세요.</p></div>""")


def _months(bundle):
    seun, year = bundle["seun"], bundle["year"]
    zone = "KST" if seun["standard_time"] else "한국 시간"
    rows = []
    first = {}
    for month in bundle["monthly"]["months"]:
        god = month["ten_god"]
        if god in first:
            first_month = f"{int(first[god]['start_date'].split('-')[1])}월"
            practice = MONTH_FOLLOWUP[god].format(month=first_month)
        else:
            first[god] = month
            practice = month["practice"]
        contacts = month["contacts"]
        labels = " · ".join(contact.label for contact in contacts) or "주요 접점 없음"
        personal = (f'<br><span class="month-contact">[{escape(labels)}]</span> '
                    f'{month["calendar_month"]}월에는 {escape(month["action"])}')
        date, clock = month["start_kst"][5:].split()
        hour, minute = clock.split(":")
        stamp = f"{date} {hour}시 {minute}분"
        rows.append([f"<strong>{month['term']}</strong> {escape(month['label'])}"
                     f'<br><span class="dates">{escape(stamp)}</span>',
                     f'<span class="dates">{month["start_date"]}<br>~ {month["end_date"]}</span>',
                     f'<strong>{escape(month["pillar"])}</strong> {escape(month["pillar_korean"])}'
                     f'<br>{escape(god)} · {month["stem_element"]}·{month["branch_element"]}',
                     escape(practice) + personal])
    table = _table((f"절입 시각 ({zone})", f"양력 기간 ({zone})", "간지·십성·오행", "월별 개인화 점검 / 실천"),
                   rows, css="month-table")
    timing = "사주 대운과 세운" if bundle["dayun"]["current_index"] is not None else "사주 세운"
    print_scope = f"앞서 살펴본 타고난 성향과 달리, 이 장에서는 {timing}을 바탕으로 {year}년의 흐름을 읽습니다."
    source = ("JPL DE440s로 절입 시각을 계산했습니다." if seun["source"] == "skyfield-de440s"
              else "lunar-javascript 절기표를 한국 시간으로 환산했습니다.")
    time_basis = "한국 표준시(KST, UTC+9)" if seun["standard_time"] else "당시 한국 시간(Asia/Seoul)"
    contacts = " / ".join(bundle["monthly"]["summary"])
    return _sheet("months", f"{year}년 세운과 12개월 절기별 흐름표", f"""
      <div class="note"><p>입춘부터 다음 입춘 전날까지를 봅니다.
      같은 십성이 다시 오는 달은 앞선 달의 실천을 점검하고 이어 가도록 연결했습니다.</p></div>
      <div class="note"><h3>나에게 걸리는 {year}년 월운 접점</h3>{_paragraph(contacts)}</div>
      {table}<div class="month-limits muted">
      <p>입춘·절기 시각과 기간은 {time_basis} 기준입니다. {source}</p>
      {_paragraph(print_scope)}</div>""")


def _worksheet(bundle):
    cards = []
    for q, quarter in enumerate(bundle["monthly"]["quarters"], start=1):
        focus = quarter["focus"]
        month = focus["calendar_month"]
        labels = " · ".join(contact.label for contact in focus["contacts"]) or "분기 첫 달"
        dates = f'{quarter["start_date"]} – {quarter["end_date"]}'
        title = f'{q}분기 집중 구간 · {month}월({focus["term"]} {focus["pillar"]})'
        question = f'{month}월에는 {quarter["theme"]}에 비춰 볼 때, {quarter["question"]}'
        cards.append(f"""<div class="worksheet"><p class="kicker">{dates} (한국 시간)</p>
          <h3>{escape(title)}</h3>
          <p class="small muted">{escape(labels)} / {escape(quarter["context"])}</p>
          {_paragraph(question)}
          {_paragraph(f'{month}월 · {quarter["point"]}', "점검")}
          <div class="grid">
            <div class="write-line">선택한 실천</div><div class="write-line">돌아볼 날짜와 기록</div>
          </div></div>""")
    return _sheet("worksheet", "분기별 실천 메모", "".join(cards), "사주 세운·월운")


def _basis(bundle):
    integrated = bundle["integrated"]
    chapter = next((c for c in integrated["chapters"] if c["id"] == "basis"), {})
    copy = chapter.get("paragraphs", [])
    cards, supporting = [], []
    omitted = {}
    for index, method in enumerate(integrated["methods"]):
        if not method["used_in_reading"]:
            omitted.setdefault(method["reason"], []).append(method["method"])
            continue
        detail = copy[index].partition(": ")[2] if index < len(copy) else method["calculation_basis"]
        target = supporting if method["method"] in SUPPORTING_METHODS else cards
        target.append(f'<div class="method" data-method="{escape(method["method"])}">'
                      + _badge(method["method"]) + ' <strong>해석에 사용</strong>'
                      + _paragraph(detail) + "</div>")
    for reason, methods in omitted.items():
        cards.append('<div class="method">' + _badges(methods) + ' <strong>해석에서 제외</strong>'
                     + _paragraph(reason) + "</div>")
    scopes = {}
    for theme in integrated["chapters"]:
        if theme["group"] == "themes":
            for scope in theme["basis"].partition(SCOPE_MARK)[2].strip().removesuffix(".").split(" / "):
                if scope:
                    scopes[scope] = None
    scope_note = _paragraph(" / ".join(scopes) + ".", SCOPE_MARK) if scopes else ""
    versions = " · ".join(f'{label} {bundle[key]["rule_version"]}' for key, label in
                          (("integrated", "통합"), ("dayun", "대운"), ("seun", "세운"), ("ziwei", "자미두수")))
    clock = bundle["profile"]
    clock_label = ("시진의 대표값" if clock.get("birth_time_precision") == "shichen"
                   else "입력한 현지 시각" if clock["birth_time"] else "시각 미상")
    calendar = "양력"
    if clock["birth_calendar"] == "lunar":
        calendar = "한국 음력 윤달" if clock["birth_leap_month"] else "한국 음력"
        calendar += "을 양력으로 바꿔 계산"
    return _sheet("basis", "계산 근거", "".join(cards) + _supporting(supporting) + f"""
      <div class="note">{scope_note}<p><strong>입력 기준</strong> · {calendar} · {escape(clock["timezone"])} · {clock_label}</p>
      <p class="small muted"><strong>계산 규칙 버전</strong> · {escape(versions)}</p></div>""")


def _limits(integrated):
    glossary = [
        {**row, "detail": "대운 표는 리포트의 기준 연도가 들어 있는 구간을 표시해요."}
        if row["term"] == "대운" else row for row in integrated["glossary"]
    ]
    glossary.extend((
        {"term": "세운", "one_line": "입춘부터 다음 입춘 전날까지의 사주 연간 구간이에요."},
        {"term": "월운", "one_line": "절입일에 시작하는 사주 월간 구간이에요."},
    ))
    entries = "".join(
        f'<div class="entry"><dt>{escape(row["term"])}</dt><dd>{escape(row["one_line"])}'
        f' {escape(row.get("detail", ""))}</dd></div>' for row in glossary
    )
    chapter = next((c for c in integrated["chapters"] if c["id"] == "limits"), {})
    limits = _paragraphs(
        line.replace(
            "이 리포트는 출생 성향을 살펴보는 간략한 전통 해석이에요.",
            "타고난 성향 장은 출생 배치를, 대운·세운·월운 장은 전통 역법의 구간을 읽어요.",
        ).replace("오늘·이번 달의 운세나 사건이 일어날 시기는 계산하지 않아요.", "")
         .replace(" 의학·투자·법률 결정을 대신하지 않아요.", "").strip()
        for line in chapter.get("paragraphs", integrated.get("limitations", []))
    )
    return _sheet("limits", "용어 모음과 해석의 한계", f"""
      <dl class="grid">{entries}</dl>
      <div class="card small"><h3>해석의 한계</h3>{limits}
      <p>구체적인 사건이나 결과를 예측하지 않으며, 투자·의료·법률 전문가의 조언을 대체하지 않습니다.</p></div>""")


def render_new_year_html(bundle, *, include_raw_birth=False, include_birth_date=False):
    """Render a standalone local print document and check its contents."""
    integrated = bundle["integrated"]
    chapters = _theme_chapters(integrated)
    sections = (_cover(bundle, include_raw_birth, include_birth_date=include_birth_date),
                _overview(bundle), _natal(bundle), _ziwei_board(bundle), _ziwei_year(bundle),
                *map(_chapter, chapters), _dayun(bundle), _timing(bundle), _months(bundle),
                _worksheet(bundle), _basis(bundle), _limits(integrated))
    html = (f'<!doctype html><html lang="ko"><head><meta charset="utf-8">'
            f'<title>{bundle["year"]} 하루지도</title><style>{_print_css()}{render_ziwei_board_css()}</style></head>'
            f'<body>{"".join(sections)}</body></html>')
    validate_html_report(html, bundle["profile"], raw_birth_allowed=include_raw_birth,
                         birth_date_allowed=include_birth_date)
    return html


class _HTMLText(HTMLParser):
    """Keep inline runs together while separating independent report blocks."""

    BLOCK_TAGS = {"p", "td", "li", "dd"}
    BREAK_TAGS = BLOCK_TAGS | {"div", "section", "h1", "h2", "h3", "br", "th", "dt"}

    def __init__(self):
        super().__init__()
        self.parts = []
        self.sheet_ids = [None]
        self.sheet_blocks = [[]]
        self.sheet_runs = [[]]  # Index zero holds body text outside a sheet.
        self.sections = [0]
        self.blocks = []
        self.badge_spans = []
        self.run = []
        self.in_body = True

    def _end_run(self):
        run = " ".join("".join(self.run).split())
        if run:
            self.sheet_runs[self.sections[-1]].append(run)
        self.run.clear()

    def handle_data(self, data):
        self.parts.append(data)
        if self.in_body:
            self.run.append(data)
        if self.blocks:
            self.blocks[-1][1].append(data)

    def handle_starttag(self, tag, attrs):
        if tag == "head":
            self.in_body = False
        if tag in self.BREAK_TAGS:
            self._break(tag)
        if tag == "section":
            sheet = self.sections[-1]
            if "sheet" in (dict(attrs).get("class") or "").split():
                sheet = len(self.sheet_blocks)
                self.sheet_ids.append(dict(attrs).get("id"))
                self.sheet_blocks.append([])
                self.sheet_runs.append([])
            self.sections.append(sheet)
        if tag in self.BLOCK_TAGS:
            self.blocks.append((tag, []))
        if tag == "span":
            badge = "badge" in (dict(attrs).get("class") or "").split()
            self.badge_spans.append(badge)
            if badge:
                self.handle_data(" ")

    def handle_endtag(self, tag):
        if tag == "span" and self.badge_spans and self.badge_spans.pop():
            self.handle_data(" ")
        if self.blocks and self.blocks[-1][0] == tag:
            _, parts = self.blocks.pop()
            block = " ".join("".join(parts).split())
            if block:
                self.sheet_blocks[self.sections[-1]].append(block)
        if tag in self.BREAK_TAGS:
            self._break(tag)
        if tag == "section" and len(self.sections) > 1:
            self.sections.pop()
        if tag == "head":
            self.in_body = True

    def close(self):
        super().close()
        self._end_run()

    def _break(self, tag):
        self.handle_data("\n")
        if tag != "br":
            self._end_run()


def _check_repetition(sheet_blocks, sheet_runs):
    blocks = Counter(block for sheet in sheet_blocks for block in sheet)
    sentences = Counter()
    repeated_in_sheet = set()
    for index, runs in enumerate(sheet_runs):
        local = Counter(sentence for run in runs
                        for sentence in re.split(r"(?<=[.!?。！？])(?:\s+|(?=[가-힣]))", run)
                        if sentence)
        sentences.update(local)
        if index:
            repeated_in_sheet.update(sentence for sentence, count in local.items()
                                     if len(sentence) >= 30 and count >= 2)
    repeated_blocks = sum(len(block) >= 30 and count >= 2 for block, count in blocks.items())
    repeated_long = repeated_in_sheet | {sentence for sentence, count in sentences.items()
                                         if len(sentence) >= 30 and count >= 3}
    repeated_short = sum(15 <= len(sentence) < 30 and sentence[-1] in ".!?。！？" and count >= 2
                         for sentence, count in sentences.items())
    if repeated_blocks or repeated_long:
        raise ValueError(f"HTML에 반복 블록 {repeated_blocks}개, 반복 긴 문장 {len(repeated_long)}개가 있습니다.")
    return {"repeated_blocks": repeated_blocks, "repeated_long_sentences": len(repeated_long),
            "repeated_short_sentences": repeated_short}


def _check_text(text, profile, *, allow_birth, allow_birth_date=False):
    if "\ufffd" in text:
        raise ValueError("출력에 깨진 문자(U+FFFD)가 있습니다.")
    normalized = " ".join(text.split())
    if any(word in normalized for word in FORBIDDEN):
        raise ValueError("출력에 금지 표현이 있습니다.")
    if allow_birth:
        return
    if allow_birth_date:
        # Only the one localized cover label is allowed. Keep guarding the
        # time, ISO strings, repeated birth dates and the rest of the report.
        label = _birth_date_label(profile)
        text, count = re.subn(r"\s*".join(map(re.escape, label.split())), "", text, count=1)
        if not count:
            raise ValueError("개인용 리포트 표지에 생년월일이 없습니다.")
    for key in ("birth_date", "birth_date_input", "birth_time"):
        raw = (profile.get(key) or "").strip()
        if not raw:
            continue
        patterns = [re.escape(raw)]
        if key != "birth_time" and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", raw):
            year, month, day = raw.split("-")
            month = f"0?{month[1]}" if month.startswith("0") else month
            day = f"0?{day[1]}" if day.startswith("0") else day
            patterns.extend((rf"{year}년\s*(?:윤\s*)?{month}월\s*{day}(?![0-9])\s*일",
                             rf"{year}\.{month}\.{day}"))
        if any(re.search(rf"(?<![0-9]){pattern}(?![0-9])", text) for pattern in patterns):
            raise ValueError("출력에 원문 생년월일 또는 출생시각이 있습니다.")


def validate_html_report(html, profile, *, raw_birth_allowed=False, birth_date_allowed=False):
    """Raise on a privacy, offline-resource or editorial QA failure."""
    if not raw_birth_allowed and profile.get("birth_calendar") == "lunar" and "birth_date_input" not in profile:
        profile = validate_birth(profile, allow_location=True)
    source = unescape(html)
    parser = _HTMLText()
    parser.feed(html)
    parser.close()
    rendered = "".join(parser.parts)
    if birth_date_allowed and not raw_birth_allowed:
        expected = f"입력한 생일 {_birth_date_label(profile)}"
        if parser.sheet_ids[1:2] != ["cover"] or expected not in parser.sheet_blocks[1]:
            raise ValueError("개인용 리포트의 첫 표지에 입력한 생일을 표시해야 합니다.")
    for text in (source, rendered):
        _check_text(text, profile, allow_birth=raw_birth_allowed, allow_birth_date=birth_date_allowed)
        if WEB_URL.search(text):
            raise ValueError("HTML에 외부 HTTP URL이 있습니다.")
    if not all(word in rendered for word in REQUIRED):
        raise ValueError("HTML에 필수 고지가 빠졌습니다.")
    return {"replacement_chars": 0, "external_urls": 0, "required_notices": True,
            "forbidden_words": 0, "raw_birth_allowed": raw_birth_allowed,
            **_check_repetition(parser.sheet_blocks, parser.sheet_runs)}


_REF = rb"(\d+)\s+(\d+)\s+R\b"
_STREAM = re.compile(rb"\bstream\r?\n")
_HEX = rb"<([0-9A-Fa-f\s]+)>"
_TOKEN = re.compile(
    rb"%[^\r\n]*|<(?!<)[0-9A-Fa-f\s]*>|\((?:\\(?:\r\n|[\s\S])|[^\\()])*\)|"
    rb"/[^\s\[\]<>/()]+|\[|\]|[^\s\[\]<>/()]+"
)


def _pdf_objects(pdf):
    """Read Chromium's classic xref table using object offsets, never stream bytes."""
    end = re.search(rb"startxref\s+(\d+)\s+%%EOF\s*\Z", pdf)
    if not end:
        raise ValueError("PDF startxref를 찾지 못했습니다.")
    offset = int(end[1])
    xref = pdf[offset:end.start()]
    header, table = xref.split(b"trailer", 1) if b"trailer" in xref else (b"", b"")
    lines = iter(header.splitlines())
    if next(lines, b"") != b"xref":
        raise ValueError("Chromium 형식의 PDF xref 표를 읽지 못했습니다.")
    locations = []
    for line in lines:
        first, count = map(int, line.split())
        for index in range(first, first + count):
            position, generation, kind = next(lines, b"").split()
            if kind == b"n":
                locations.append((int(position), (index, int(generation))))
    locations.sort()
    objects = {}
    ends = [position for position, _ in locations[1:]] + [offset]
    for (position, key), end_position in zip(locations, ends):
        header = re.match(rb"(\d+)\s+(\d+)\s+obj\s*", pdf[position:end_position])
        payload = pdf[position + header.end():end_position].rstrip() if header else b""
        if not header or tuple(map(int, header.groups())) != key or not payload.endswith(b"endobj"):
            raise ValueError("PDF 객체의 위치 또는 길이가 올바르지 않습니다.")
        objects[key] = payload[:-len(b"endobj")].rstrip()
    return objects, table


def _ref(data, key):
    match = re.search(rb"/" + key + rb"\s+" + _REF, data)
    return tuple(map(int, match.groups())) if match else None


def _refs(data):
    return [tuple(map(int, match)) for match in re.findall(_REF, data)]


def _stream(obj):
    match = _STREAM.search(obj)
    if not match:
        raise ValueError("PDF 콘텐츠 스트림이 없습니다.")
    dictionary = obj[:match.start()]
    length = re.search(rb"/Length\s+(\d+)\b", dictionary)
    if not length or _ref(dictionary, b"Length"):
        raise ValueError("지원하는 PDF 스트림 길이가 아닙니다.")
    end = match.end() + int(length[1])
    if obj[end:].strip() != b"endstream":
        raise ValueError("PDF 콘텐츠 스트림 길이가 올바르지 않습니다.")
    data = obj[match.end():end]
    if b"/Filter" not in dictionary:
        return data
    if re.search(rb"/Filter\s*/FlateDecode\b", dictionary):
        return zlib.decompress(data)
    raise ValueError("지원하는 PDF 스트림 필터가 아닙니다.")


def _pdf_pages(objects, trailer):
    root = _ref(objects[_ref(trailer, b"Root")], b"Pages")
    seen = set()

    def visit(key, inherited=b""):
        if key in seen:
            raise ValueError("PDF 페이지 트리에 중복 객체가 있습니다.")
        seen.add(key)
        obj = objects[key]
        resources_key = _ref(obj, b"Resources")
        resources = (objects[resources_key] if resources_key else obj if b"/Resources" in obj else inherited)
        if re.search(rb"/Type\s*/Page\b", obj):
            return [(obj, resources)]
        kids = re.search(rb"/Kids\s*\[([^\]]*)\]", obj)
        count = re.search(rb"/Count\s+(\d+)\b", obj)
        if not re.search(rb"/Type\s*/Pages\b", obj) or not kids or not count:
            raise ValueError("PDF 페이지 트리를 읽지 못했습니다.")
        descendants = [page for child in _refs(kids[1]) for page in visit(child, resources)]
        if len(descendants) != int(count[1]):
            raise ValueError("PDF 페이지 트리의 Count와 리프 수가 다릅니다.")
        return descendants

    pages = visit(root)
    leaves = sum(bool(re.search(rb"/Type\s*/Page\b", _STREAM.split(obj, maxsplit=1)[0]))
                 for obj in objects.values())
    if leaves != len(pages):
        raise ValueError("PDF 페이지 객체 수와 페이지 트리의 리프 수가 다릅니다.")
    return pages


def _cmap(data):
    mapping = {}
    for block in re.findall(rb"beginbfchar\s+(.*?)\s+endbfchar", data, re.S):
        for source, target in re.findall(_HEX + rb"\s*" + _HEX, block):
            mapping[bytes.fromhex(source.decode())] = bytes.fromhex(target.decode()).decode("utf-16-be")
    for block in re.findall(rb"beginbfrange\s+(.*?)\s+endbfrange", data, re.S):
        for low, high, base, array in re.findall(_HEX + rb"\s*" + _HEX + rb"\s*(?:" + _HEX + rb"|\[([^\]]*)\])", block):
            start, stop = int(low, 16), int(high, 16)
            size = len(low) // 2
            if base:
                targets = ((int(base, 16) + i).to_bytes(len(base) // 2, "big")
                           for i in range(stop - start + 1))
            else:
                targets = (bytes.fromhex(target.decode()) for target in re.findall(_HEX, array))
            for code, target in zip(range(start, stop + 1), targets, strict=True):
                mapping[code.to_bytes(size, "big")] = target.decode("utf-16-be")
    if not mapping:
        raise ValueError("PDF ToUnicode 글리프 매핑이 비어 있습니다.")
    return mapping


def _pdf_string(token):
    if token.startswith(b"<"):
        hex_text = re.sub(rb"\s", b"", token[1:-1])
        return bytes.fromhex((hex_text + b"0" * (len(hex_text) % 2)).decode())
    escapes = {b"n": b"\n", b"r": b"\r", b"t": b"\t", b"b": b"\b", b"f": b"\f"}

    def literal(match):
        code = match[1]
        if code[:1] in b"01234567":
            return bytes([int(code, 8) & 255])
        return b"" if code in (b"\r", b"\n", b"\r\n") else escapes.get(code, code)

    return re.sub(rb"\\([0-7]{1,3}|\r\n|[\s\S])", literal, token[1:-1])


def _content_text(data, fonts):
    """Read literal and CID text operators in Chromium page drawing order."""
    lines, operands = [], []
    sizes, mapping = (), {}
    in_text = False
    for token in _TOKEN.findall(data):
        if token == b"BT":
            in_text = True
            operands.clear()
            continue
        if token == b"ET":
            in_text = False
            continue
        if not in_text or token.startswith(b"%"):
            continue
        if token == b"Tf":
            mapping, sizes = fonts.get(operands[-2], ({}, ()))
        elif token in (b"Tm", b"Td", b"TD", b"T*"):
            # A text object can contain multiple glyph runs on its baseline.
            if token == b"Tm" or token == b"T*" or float(operands[-1]) != 0:
                lines.append("\n")
        elif token in (b"Tj", b"TJ", b"'", b'"'):
            if token in (b"'", b'"'):
                lines.append("\n")
            for operand in operands:
                if not operand.startswith((b"(", b"<")):
                    continue
                raw = _pdf_string(operand)
                if not mapping:
                    encoding = "utf-16" if raw.startswith((b"\xfe\xff", b"\xff\xfe")) else "utf-8"
                    try:
                        lines.append(raw.decode(encoding))
                    except UnicodeDecodeError:
                        lines.append(raw.decode("cp1252"))
                    continue
                while raw:
                    for size in sizes:
                        if raw[:size] in mapping:
                            lines.append(mapping[raw[:size]])
                            raw = raw[size:]
                            break
                    else:
                        raise ValueError("PDF 콘텐츠에 매핑되지 않은 글리프가 있습니다.")
        else:
            operands.append(token)
            continue
        operands.clear()
    return "".join(lines)


def validate_pdf_bytes(pdf_bytes, profile, *, min_pages=10, max_pages=18, raw_birth_allowed=False,
                       birth_date_allowed=False):
    """Check the PDF signature, Chromium page tree and decoded page content."""
    if not pdf_bytes.startswith(b"%PDF-") or not pdf_bytes.rstrip().endswith(b"%%EOF"):
        raise ValueError("PDF 헤더 또는 EOF가 올바르지 않습니다.")
    if not raw_birth_allowed and profile.get("birth_calendar") == "lunar" and "birth_date_input" not in profile:
        profile = validate_birth(profile, allow_location=True)
    try:
        objects, trailer = _pdf_objects(pdf_bytes)
        pages = _pdf_pages(objects, trailer)
        if not min_pages <= len(pages) <= max_pages:
            raise ValueError(f"PDF 페이지 수 {len(pages)}쪽이 허용 범위 {min_pages}~{max_pages}쪽을 벗어났습니다.")
        mappings = {}
        for index, (page, resources) in enumerate(pages):
            fonts = {}
            font_ref = _ref(resources, b"Font")
            inline = re.search(rb"/Font\s*<<(.*?)>>", resources, re.S)
            font_data = objects[font_ref] if font_ref else inline[1] if inline else b""
            for name, number, generation in re.findall(rb"(/[^\s<>]+)\s+" + _REF, font_data):
                cmap_ref = _ref(objects[int(number), int(generation)], b"ToUnicode")
                if not cmap_ref:
                    continue
                if cmap_ref not in mappings:
                    mapping = _cmap(_stream(objects[cmap_ref]))
                    mappings[cmap_ref] = mapping, sorted({len(k) for k in mapping}, reverse=True)
                fonts[name] = mappings[cmap_ref]
            contents = re.search(rb"/Contents\s*\[(.*?)\]", page, re.S)
            refs = _refs(contents[1]) if contents else [_ref(page, b"Contents")]
            streams = [_stream(objects[ref]) for ref in refs if ref]
            for data in streams:
                _check_text(data.decode("utf-8", errors="ignore"), profile, allow_birth=raw_birth_allowed)
            text = _content_text(b"\n".join(streams), fonts)
            _check_text(text, profile, allow_birth=raw_birth_allowed,
                        allow_birth_date=birth_date_allowed and index == 0)
    except (KeyError, IndexError, RecursionError, zlib.error) as exc:
        raise ValueError("PDF 객체 또는 콘텐츠 스트림을 읽지 못했습니다.") from exc
    return {"pages": len(pages), "bytes": len(pdf_bytes), "replacement_chars": 0, "forbidden_words": 0,
            "raw_birth_allowed": raw_birth_allowed}


def _preview_pdf(pdf_path, preview_dir, page):
    preview_dir.mkdir(parents=True, exist_ok=True)
    if shutil.which("pdftoppm"):
        subprocess.run(["pdftoppm", "-r", "110", "-png", str(pdf_path), str(preview_dir / "page")],
                       check=True)
        return "pdftoppm"
    try:
        import pypdfium2
    except ImportError:
        pass
    else:
        with pypdfium2.PdfDocument(pdf_path) as pdf:
            for index in range(len(pdf)):
                pdf_page = pdf[index]
                try:
                    bitmap = pdf_page.render(scale=1.5)
                    try:
                        bitmap.to_pil().save(preview_dir / f"page-{index + 1:02}.png")
                    finally:
                        bitmap.close()
                finally:
                    pdf_page.close()
        return "pdfium"

    # Replicate the printable area plus margins in Chromium's print media.
    # A section taller than one A4 page is captured at its full content height.
    page.set_viewport_size({"width": 794, "height": 1123})
    page.add_style_tag(content="""
        .sheet { width:210mm; min-height:297mm; padding:16mm 15mm 18mm; background:var(--paper); }
    """)
    sheets = page.locator(".sheet")
    for index in range(sheets.count()):
        sheet = sheets.nth(index)
        name = sheet.get_attribute("id")
        sheet.screenshot(path=preview_dir / f"section-{index + 1:02}-{name}.png", animations="disabled")
    return "chromium-print-layout"


def render_pdf_from_html(html, pdf_path, *, preview_dir=None):
    """Print local HTML using offline Chromium and return browser QA counts."""
    from playwright.sync_api import sync_playwright

    pdf_path = Path(pdf_path)
    stats = {}
    external = []

    def route_local(route):
        if urlsplit(route.request.url).scheme == "file":
            route.continue_()
        else:
            route.abort("blockedbyclient")

    with TemporaryDirectory(prefix="harujido-print-") as tmp, sync_playwright() as playwright:
        local = Path(tmp) / "report.html"
        local.write_text(html, encoding="utf-8")
        browser = playwright.chromium.launch(args=["--disable-background-networking"])
        try:
            page = browser.new_page(viewport={"width": 680, "height": 1000}, offline=True,
                                    service_workers="block")
            page.on("request", lambda request: external.append(1)
                    if urlsplit(request.url).scheme != "file" else None)
            page.route("**/*", route_local)
            page.emulate_media(media="print")
            page.goto(local.as_uri(), wait_until="load")
            stats = page.evaluate("""async () => {
              await document.fonts.ready;
              const pretendard = await document.fonts.load('10pt Pretendard', '하루지도 A4');
              const noto = await document.fonts.load('10pt "Noto Report"', '丁未');
              const width = document.documentElement.clientWidth;
              const overflow = [...document.querySelectorAll('body, .sheet, table, .card, .method, td, .zw-grid, .zw-grid > div')]
                .filter(element => element.scrollWidth > element.clientWidth).length;
              return {
                replacement_chars: document.body.innerText.split('\uFFFD').length - 1,
                horizontal_overflow: overflow + Number(document.documentElement.scrollWidth > width),
                fonts_loaded: pretendard.length > 0 && noto.length > 0 &&
                  [...pretendard, ...noto].every(font => font.status === 'loaded') &&
                  [...document.fonts].every(font => font.status !== 'error')
              };
            }""")
            if external or stats["replacement_chars"] or stats["horizontal_overflow"] or not stats["fonts_loaded"]:
                raise ValueError(f"Chromium 인쇄 QA 실패 (외부 요청 {len(external)}건, {stats})")
            pdf_path.parent.mkdir(parents=True, exist_ok=True)
            page.pdf(path=pdf_path, format="A4", prefer_css_page_size=True, print_background=True)
            if preview_dir is not None:
                stats["preview_renderer"] = _preview_pdf(pdf_path, Path(preview_dir), page)
            if external:
                raise ValueError(f"Chromium 인쇄 중 외부 요청이 {len(external)}건 발생했습니다.")
        finally:
            browser.close()
    return {**stats, "external_requests": len(external)}


def _write_text(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _expected_page_count(bundle):
    ziwei_pages = 2 if bundle["ziwei"].get("period") else 0
    return 9 + ziwei_pages + len(_theme_chapters(bundle["integrated"]))


def _report_files(bundle, output, *, html_out=None, qa_json=None, preview_dir=None, include_birth_date=False,
                  calendar_out=None):
    html = render_new_year_html(bundle, include_birth_date=include_birth_date)
    html_qa = validate_html_report(html, bundle["profile"], birth_date_allowed=include_birth_date)
    with TemporaryDirectory(prefix="harujido-pdf-qa-") as tmp:
        candidate = Path(tmp) / Path(output).name
        previews = Path(tmp) / "previews" if preview_dir is not None else None
        browser_qa = render_pdf_from_html(html, candidate, preview_dir=previews)
        pdf = candidate.read_bytes()
        expected_pages = _expected_page_count(bundle)
        pdf_qa = validate_pdf_bytes(pdf, bundle["profile"], min_pages=expected_pages, max_pages=expected_pages,
                                    birth_date_allowed=include_birth_date)
        if previews is not None:
            preview_dir = Path(preview_dir)
            preview_dir.mkdir(parents=True, exist_ok=True)
            current = {image.name for image in previews.iterdir()}
            for name in current:
                shutil.copyfile(previews / name, preview_dir / name)
            for image in preview_dir.iterdir():
                if image.name not in current and re.fullmatch(r"(?:page-\d+|section-\d+-[a-z]+)\.png", image.name):
                    image.unlink()
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(pdf)
    if html_out:
        _write_text(html_out, html)
    if calendar_out:
        calendar = build_calendar(bundle["timing"], report_id=uuid4().hex, stamp=datetime.now(timezone.utc))
        Path(calendar_out).parent.mkdir(parents=True, exist_ok=True)
        Path(calendar_out).write_bytes(calendar.encode())
    methods = [method["method"] for method in bundle["integrated"]["methods"] if method["used_in_reading"]]
    qa = {"pdf": output.name, "systems": methods, "html": html_qa, "browser": browser_qa,
          **pdf_qa, "birth_date_included": include_birth_date, "passed": True}
    if qa_json:
        _write_text(qa_json, json.dumps(qa, ensure_ascii=False, indent=2) + "\n")
    return qa


def generate_samples(output, *, ephemeris=None):
    """Generate three synthetic adult reports and their offline QA artifacts."""
    output = Path(output)
    reports = []
    for name, profile in SAMPLES:
        bundle = assemble_new_year_report(profile, ephemeris=ephemeris, allow_partial=ephemeris is None)
        qa = _report_files(bundle, output / f"{name}.pdf", html_out=output / f"{name}.html",
                           qa_json=output / f"{name}.qa.json", preview_dir=output / f"{name}-previews")
        reports.append(qa)
    _write_text(output / "qa-summary.json", json.dumps(reports, ensure_ascii=False, indent=2) + "\n")
    return reports


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--birth-date")
    clock = parser.add_mutually_exclusive_group()
    clock.add_argument("--birth-time")
    clock.add_argument("--unknown-time", action="store_true")
    parser.add_argument("--birth-time-precision", choices=("exact", "shichen"), default="exact")
    parser.add_argument("--gender", choices=("male", "female", "unknown"), default="unknown")
    parser.add_argument("--timezone", default="Asia/Seoul")
    parser.add_argument("--display-name", default="")
    parser.add_argument("--birth-calendar", choices=("solar", "lunar"), default="solar")
    parser.add_argument("--birth-leap-month", action="store_true")
    parser.add_argument("--include-birth-date", action="store_true",
                        help="개인용 PDF와 HTML·미리보기 표지에 입력 생일과 변환일 표시 (출생시각 제외)")
    parser.add_argument("--year", type=int, default=2027)
    parser.add_argument("--ephemeris", type=Path)
    parser.add_argument("--allow-partial", action="store_true", help="일부 체계로 단일 리포트 생성 허용")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--html-out", type=Path)
    parser.add_argument("--qa-json", type=Path)
    parser.add_argument("--preview-dir", type=Path)
    parser.add_argument("--calendar-out", type=Path, help="힘을 모을 때·점검할 때의 시작일을 담은 .ics 파일")
    parser.add_argument("--samples-dir", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.samples_dir:
            if any((args.birth_date, args.birth_time, args.unknown_time, args.output,
                    args.html_out, args.qa_json, args.preview_dir, args.calendar_out,
                    args.allow_partial, args.include_birth_date)):
                parser.error("--samples-dir에는 단일 리포트 입력과 출력 옵션을 함께 지정할 수 없습니다.")
            qa = generate_samples(args.samples_dir, ephemeris=args.ephemeris)
        else:
            if not (args.birth_date and args.output):
                parser.error("단일 리포트에는 --birth-date와 --output이 필요합니다.")
            if not args.unknown_time and not (args.birth_time or "").strip():
                parser.error("단일 리포트에는 --birth-time 또는 --unknown-time을 명시해야 합니다.")
            outputs = [Path(path).resolve() for path in (args.output, args.html_out, args.qa_json, args.calendar_out) if path]
            if len(set(outputs)) != len(outputs):
                parser.error("출력 파일은 서로 다른 경로여야 합니다.")
            fields = ("birth_date", "birth_time_precision", "unknown_time", "gender", "timezone",
                      "display_name", "birth_calendar", "birth_leap_month")
            profile = {field: getattr(args, field) for field in fields}
            profile["birth_time"] = args.birth_time or ""
            bundle = assemble_new_year_report(profile, year=args.year, ephemeris=args.ephemeris,
                                              allow_partial=args.allow_partial)
            qa = _report_files(bundle, args.output, html_out=args.html_out, qa_json=args.qa_json,
                               preview_dir=args.preview_dir, include_birth_date=args.include_birth_date,
                               calendar_out=args.calendar_out)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(qa, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
