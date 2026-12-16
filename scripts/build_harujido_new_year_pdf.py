#!/usr/bin/env python3
"""Build an offline Harujido print report.

Install the locked Node dependencies for chart calculation and Playwright with
local Chromium for PDF output. Skyfield and a verified local DE440s kernel are
optional. Previews use pdftoppm or pypdfium2 when installed. The built-in
fallback screenshots the A4 print layout, with the same margins and fonts.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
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
from hermes_ext.harujido.bazi_runtime import reuse_runtime  # noqa: E402
from hermes_ext.harujido.integrated_report import build_integrated_report  # noqa: E402
from hermes_ext.harujido.seun_report import ELEMENT_LABELS, MONTH_PRACTICE  # noqa: E402

SYSTEMS = {"bazi": "사주", "ziwei": "자미두수", "western": "서양 점성술",
           "vedic": "베딕 점성술", "qimen": "기문둔갑"}
PILLARS = {"year": "년주", "month": "월주", "day": "일주", "time": "시주"}
TERMS = ("입춘", "경칩", "청명", "입하", "망종", "소서", "입추", "백로", "한로", "입동", "대설", "소한")
REQUIRED = ("입춘", "절기", "교차 해석", "예측하지 않")
FORBIDDEN = ("교차 검증", "100%", "적중", "보장", "액운", "운명 확정")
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


def assemble_new_year_report(profile, *, year=2027, ephemeris=None, integrated_report_fn=None):
    """Assemble calculated facts and their report copy using only local engines."""
    profile = validate_birth(profile, allow_location=True)
    if type(year) is not int or not 1801 <= year <= 2099:
        raise ValueError("리포트 연도는 1801~2099년이어야 합니다.")
    ref_date = f"{year}-02-04"
    birth_date, clock, gender = (profile[k] for k in ("birth_date", "birth_time", "gender"))
    with _ephemeris_scope(ephemeris), reuse_runtime():
        bazi = calculate_bazi_from_profile(profile, reference_date=ref_date)
        if not bazi.ok or not bazi.eight_char or not bazi.elements:
            raise ValueError("사주를 계산하지 못했습니다. 출생정보와 로컬 계산 의존성을 확인해 주세요.")
        # On years with a later or earlier 입춘, use the actual first day of the requested cycle.
        if bazi.seun and bazi.seun["year"] != year:
            bazi = calculate_bazi_from_profile(profile, reference_date=f"{year}-02-06")
        if bazi.seun and bazi.seun["year"] == year and bazi.seun["start_date"] != ref_date:
            ref_date = bazi.seun["start_date"]
            bazi = calculate_bazi_from_profile(profile, reference_date=ref_date)
        eight_char = {key: value for key, value in bazi.eight_char.items() if value}
        seun = build_seun_report(eight_char, bazi.seun, ref_date)
        if seun["status"] != "ready" or seun["seun"]["year"] != year:
            raise ValueError("요청한 연도의 절기 기반 세운과 월운을 계산하지 못했습니다.")
        for month in seun["months"]:
            month["practice"] = MONTH_PRACTICE.get(month["ten_god"], "")
        dayun = build_dayun_report(eight_char, bazi.dayun, birth_date, gender, current_year=year)
        raw_ziwei = (calculate_ziwei_chart(birth_date, clock, gender, target_date=ref_date)
                     if clock and gender in ("male", "female") else None)
        ziwei = build_ziwei_report(raw_ziwei, birth_date=birth_date, birth_time=clock,
                                   gender=gender, reference_date=ref_date)
        integrated = (integrated_report_fn or build_integrated_report)(profile)
    natal = build_natal_profile(eight_char)
    markers = evaluate_natal_markers(eight_char)
    confirmed = {key: eight_char[key] for key in markers["coverage"]["available_positions"]}
    summary = build_natal_summary(confirmed, natal, markers, calculate_yongshen(confirmed))
    return dict(profile=profile, year=year, reference_date=ref_date, eight_char=eight_char,
                elements=bazi.elements, natal_profile=natal, natal_markers=markers,
                natal_marker_reading=build_natal_marker_reading(markers), natal_summary=summary,
                dayun=dayun, seun=seun, ziwei=ziwei, integrated=integrated)


def _print_css():
    fonts = (STATIC / "fonts.css").read_text(encoding="utf-8")
    fonts = fonts.replace("/assets/fonts/", (STATIC / "fonts").as_uri() + "/")
    web_css = (STATIC / "style.css").read_text(encoding="utf-8")
    tokens = "\n".join(re.findall(r"^  --sys-.*", web_css, re.M)[:len(SYSTEMS)])
    bindings = "\n".join(re.findall(r"^\[data-method=[a-z]+\] \{ --sys-accent:.*", web_css, re.M))
    return fonts + f'\n@font-face {{font-family: "Noto Report"; src: url("{NOTO.as_uri()}");}}\n' + (
        ":root {\n" + tokens + "\n}\n" + bindings + PRINT_CSS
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
.cover { padding:12mm 0 0; }
.ring { width:25mm; height:25mm; display:block; margin-bottom:10mm; }
.recipient { font-size:17pt; color:var(--green); font-weight:700; }
.cover .period { margin-bottom:12mm; }
.cover .note { margin-top:6mm; }
.grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:3mm; }
table { width: calc(50% + 50%); border-collapse:collapse; margin:0 0 4mm; background:var(--white); }
th,td { text-align:left; padding:2mm 2.5mm; border-bottom:1px solid var(--line); vertical-align:top; }
thead { background:var(--green); color:white; }
.pillar td,.pillar th { text-align:center; }
.ganzhi { font-size:15pt; font-weight:750; }
.years,.dates { white-space:nowrap; font-variant-numeric:tabular-nums; }
.compact td,.compact th { padding:1.5mm 2mm; }
.month-table { table-layout:fixed; font-size:10pt; line-height:1.4; }
.month-table th,.month-table td { padding:1.3mm 1.7mm; }
.month-table th:nth-child(1) { width:10%; }
.month-table th:nth-child(2) { width:28%; }
.month-table th:nth-child(3) { width:12%; }
.month-table th:nth-child(4) { width:9%; }
.month-table th:nth-child(5) { width:9%; }
.month-table .dates { font-size:9pt; }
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
.worksheet { padding:4mm; }
.write-line { margin:4mm 0 1mm; border-bottom:1px solid var(--line); min-height:8mm; }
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


def _cross_summary(integrated):
    text = integrated.get("cross_summary", "")
    block = integrated.get("cross_summary_block", {})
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
    return ('<div class="card cross-card"><h3>교차 요약</h3>'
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


def _cover(bundle, include_raw_birth):
    year, profile = bundle["year"], bundle["profile"]
    annual = bundle["seun"]["seun"]
    title = f"{year} 하루지도 —<br>나의 한 해 사용설명서"
    raw = ""
    if include_raw_birth:
        calendar = "한국 음력" if profile["birth_calendar"] == "lunar" else "양력"
        if profile["birth_leap_month"]:
            calendar += " 윤달"
        values = (profile["birth_date_input"], profile["birth_time"])
        raw = _paragraph(f'{calendar} {" ".join(v for v in values if v)}', "출생정보")
    used = [m["method"] for m in bundle["integrated"]["methods"] if m["used_in_reading"]]
    mark = """<svg class="ring" viewBox="0 0 44 44" fill="none" stroke-width="8" aria-hidden="true">
      <circle cx="22" cy="22" r="17" stroke="#2e4b7c"/>
      <path stroke="#3f9a6c" d="M22 5A17 17 0 0 1 38.2572 17.0297"/>
      <path stroke="#d6513c" d="M38.168 16.7467A17 17 0 0 1 31.7508 35.9256"/>
      <path stroke="#b4841f" d="M31.9923 35.7533A17 17 0 0 1 11.7691 35.5768"/>
      <path stroke="#7d8794" d="M12.0077 35.7533A17 17 0 0 1 5.832 16.7467"/></svg>"""
    return f"""<section class="sheet" id="cover"><div class="cover">{mark}
      <h1>{title}</h1>
      <p class="recipient">{escape(profile["display_name"] or "독자")} 님께</p>{raw}
      <p class="period">{year} {annual["pillar_korean"]}({annual["pillar"]})년
      · 입춘부터 다음 입춘 전날까지<br>{annual["start_date"]} ~ {annual["end_date"]}</p>
      <h3>사주 원국</h3>{_pillar_table(bundle)}
      <div>{_badges(used)}</div>
      <div class="note">
        <p><strong>타고난 성향</strong> · 5체계 교차 해석 틀에서 계산 가능한 관점을 사용합니다.</p>
        <p><strong>현재 구간</strong> · 사주 대운</p>
        <p><strong>{year}년·12개월 흐름</strong> · 사주 세운·월운(입춘·절기 기준)</p>
        <p>일어날 사건을 예측하지 않는 자기성찰용 참고 자료입니다.</p>
      </div></div></section>"""


def _overview(bundle):
    integrated, seun = bundle["integrated"], bundle["seun"]
    lead, annual = integrated["lead"], seun["seun"]
    boundary = "".join(_paragraph(row["text"], row["label"]) for row in lead["boundary"])
    analogy = _paragraph(
        "같은 방을 서로 다른 창으로 보면 먼저 눈에 들어오는 곳이 달라요. "
        "이 리포트에서도 한 생활 장면을 여러 체계의 관점으로 살펴봐요.", "생활 비유"
    ) + _paragraph(lead["analogy"], "생활에서 확인하기")
    return _sheet("overview", f'{bundle["year"]} 한눈에 보기', f"""
      {_cross_summary(integrated)}
      <div class="card">{_paragraph(lead["conclusion"], "한 줄 결론")}{analogy}</div>
      <div class="note">{boundary}</div>
      <div class="card"><h3>{annual["pillar_korean"]}({annual["pillar"]})년의 읽기</h3>
        {_paragraphs(seun[key] for key in ("interpretation", "reflection", "caution"))}</div>""")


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


def _chapter(chapter):
    blocks = chapter["paragraph_blocks"]
    summary = blocks[0]
    cards = []
    for block in blocks[1:]:
        system = block["system"]
        method = "bazi" if system == "saju" else system
        if method not in SYSTEMS:
            method = "cross"
        cards.append(f'<div class="method" data-method="{method}">'
                     + _badges(block.get("systems", [])) + _paragraph(block["text"]) + "</div>")
    footnote = _paragraph(chapter["basis"], "원국 근거")
    return _sheet(chapter["id"], chapter["title"], f"""
      <div class="card"><h3>{escape(summary.get("headline") or chapter["question"])}</h3>
      {_paragraph(summary["text"])}</div>
      {"".join(cards)}
      <div class="card">
        {_paragraph(chapter["scene"], "생활 장면 예시")}
        {_paragraph(chapter["practice"], "실천 제안")}
        {_paragraph(chapter["closing"])}
      </div>
      <div class="footnote small">{footnote}</div>""", "타고난 성향", css="chapter")


def _dayun(bundle):
    data, year = bundle["dayun"], bundle["year"]
    if data["status"] != "ready":
        html = f'<div class="note">{_paragraph(data["reason"])}</div>'
    else:
        rows = [[f'<span class="years">{c["start_year"]}–{c["end_year"]}</span>',
                 f'{c["age_from"]}–{c["age_to"]}세',
                 escape(f'{c["pillar"]} {c["pillar_korean"]}'),
                 escape(f'{c["stem_element"]} · {c["branch_element"]}'),
                 escape(c["ten_god"]), "현재 구간" if c["is_current"] else ""] for c in data["cycles"]]
        html = _paragraphs(data["summary"]) + _table(
            ("연도", "연 나이", "간지", "오행", "십성", f"{year}년 기준"), rows,
            css="compact", current=data["current_index"])
        html += (f'<div class="card">{_paragraph(data["interpretation"], "구간 해석")}'
                 + _paragraph(data["reflection"], "성찰과 실천") + "</div>")
    html += f'<div class="small muted">{_paragraphs(data.get("limits", []))}</div>'
    return _sheet("dayun", "현재 대운과 인생의 위치", html, "사주 대운")


def _months(bundle):
    seun, year = bundle["seun"], bundle["year"]
    rows = []
    for term, month in zip(TERMS, seun["months"]):
        rows.append([f"<strong>{term}</strong><br>{escape(month['label'])}",
                     f'<span class="dates">{month["start_date"]} – {month["end_date"]}</span>',
                     escape(f'{month["pillar"]} {month["pillar_korean"]}'),
                     escape(f'{month["stem_element"]} · {month["branch_element"]}'),
                     escape(month["ten_god"]), escape(month["practice"])])
    table = _table(("절입", "양력 기간 (UTC+8)", "간지·한글", "오행", "십성", "월별 실천 제안"), rows, css="compact month-table")
    return _sheet("months", f"{year}년 세운과 12개월 절기별 흐름표", f"""
      <div class="note"><p>양력 1월 1일과 별도로 사주 연도는 입춘에 시작합니다.
      표는 UTC+8 절입일을 기준으로 각 구간의 첫날과 마지막 날을 표시합니다.</p></div>
      {table}<div class="small muted">{_paragraphs(seun["limits"])}</div>""")


def _worksheet(months):
    prompts = (
        ("한 가지를 작게 시작하기", "월별 제안 중 일주일 안에 시험해 볼 일"),
        ("해 본 일의 조건 살피기", "계속하기 쉽게 바꿀 시간이나 장소"),
        ("남길 것 고르기", "실제로 도움이 되어 이어 갈 습관"),
        ("다음 입춘에 돌아보기", "기록에서 확인한 변화와 다음에 할 일"),
    )
    cards = []
    for q, (title, prompt) in enumerate(prompts, start=1):
        first, last = months[3*q-3], months[3*q-1]
        dates = f'{first["start_date"]} – {last["end_date"]}'
        cards.append(f"""<div class="worksheet"><p class="kicker">{q}분기 · {dates}</p>
          <h3>{title}</h3><p>{prompt}</p>
          <div class="write-line">선택한 실천</div><div class="write-line">돌아볼 날짜와 기록</div></div>""")
    return _sheet("worksheet", "분기별 실천 메모", "".join(cards), "사주 세운·월운")


def _basis(bundle):
    integrated = bundle["integrated"]
    chapter = next((c for c in integrated["chapters"] if c["id"] == "basis"), {})
    copy = chapter.get("paragraphs", [])
    cards = []
    for index, method in enumerate(integrated["methods"]):
        status = "해석에 사용" if method["used_in_reading"] else "해석에서 제외"
        detail = copy[index].partition(": ")[2] if index < len(copy) else method["calculation_basis"]
        cards.append(f'<div class="method" data-method="{escape(method["method"])}">'
                     + _badge(method["method"]) + f' <strong>{status}</strong>'
                     + _paragraph(detail)
                     + (_paragraph(method["reason"]) if method["used_in_reading"] else "") + "</div>")
    versions = " · ".join(f'{label} {bundle[key]["rule_version"]}' for key, label in
                          (("integrated", "통합"), ("dayun", "대운"), ("seun", "세운"), ("ziwei", "자미두수")))
    clock = bundle["profile"]
    clock_label = ("시진의 대표값" if clock.get("birth_time_precision") == "shichen"
                   else "입력한 현지 시각" if clock["birth_time"] else "시각 미상")
    calendar = ("한국 음력 윤달" if clock["birth_leap_month"] else "한국 음력"
                if clock["birth_calendar"] == "lunar" else "양력")
    return _sheet("basis", "계산 근거", "".join(cards) + f"""
      <div class="note"><p><strong>입력 기준</strong> · {calendar} · {escape(clock["timezone"])} · {clock_label}</p>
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


def render_new_year_html(bundle, *, include_raw_birth=False):
    """Render a standalone local print document and check its contents."""
    integrated = bundle["integrated"]
    chapters = [c for c in integrated["chapters"] if c["group"] == "themes"]
    sections = (_cover(bundle, include_raw_birth), _overview(bundle), _natal(bundle),
                *map(_chapter, chapters), _dayun(bundle), _months(bundle),
                _worksheet(bundle["seun"]["months"]), _basis(bundle), _limits(integrated))
    html = (f'<!doctype html><html lang="ko"><head><meta charset="utf-8">'
            f'<title>{bundle["year"]} 하루지도</title><style>{_print_css()}</style></head>'
            f'<body>{"".join(sections)}</body></html>')
    validate_html_report(html, bundle["profile"], raw_birth_allowed=include_raw_birth)
    return html


class _HTMLText(HTMLParser):
    """Keep inline runs together while separating independent report blocks."""

    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in {"div", "section", "p", "h1", "h2", "h3", "br", "li", "td", "th", "dd", "dt"}:
            self.parts.append("\n")


def _check_text(text, profile, *, allow_birth):
    if "\ufffd" in text:
        raise ValueError("출력에 깨진 문자(U+FFFD)가 있습니다.")
    if allow_birth:
        return
    for key in ("birth_date", "birth_date_input", "birth_time"):
        raw = (profile.get(key) or "").strip()
        if raw and re.search(rf"(?<![0-9]){re.escape(raw)}(?![0-9])", text):
            raise ValueError("출력에 원문 생년월일 또는 출생시각이 있습니다.")


def validate_html_report(html, profile, *, raw_birth_allowed=False):
    """Raise on a privacy, offline-resource or editorial QA failure."""
    if not raw_birth_allowed and profile.get("birth_calendar") == "lunar" and "birth_date_input" not in profile:
        profile = validate_birth(profile, allow_location=True)
    source = unescape(html)
    parser = _HTMLText()
    parser.feed(html)
    parser.close()
    rendered = "".join(parser.parts)
    for text in (source, rendered):
        _check_text(text, profile, allow_birth=raw_birth_allowed)
        if WEB_URL.search(text):
            raise ValueError("HTML에 외부 HTTP URL이 있습니다.")
        if any(word in text for word in FORBIDDEN):
            raise ValueError("HTML에 금지 표현이 있습니다.")
    if not all(word in rendered for word in REQUIRED):
        raise ValueError("HTML에 필수 고지가 빠졌습니다.")
    return {"replacement_chars": 0, "external_urls": 0, "required_notices": True,
            "forbidden_words": 0, "raw_birth_allowed": raw_birth_allowed}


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


def validate_pdf_bytes(pdf_bytes, profile, *, min_pages=10, max_pages=18, raw_birth_allowed=False):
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
        for page, resources in pages:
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
            _check_text(text, profile, allow_birth=raw_birth_allowed)
    except (KeyError, IndexError, RecursionError, zlib.error) as exc:
        raise ValueError("PDF 객체 또는 콘텐츠 스트림을 읽지 못했습니다.") from exc
    return {"pages": len(pages), "bytes": len(pdf_bytes), "replacement_chars": 0,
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
              const overflow = [...document.querySelectorAll('body, .sheet, table, .card, .method, td')]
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


def _report_files(bundle, output, *, html_out=None, qa_json=None, preview_dir=None,
                  min_pages=10, max_pages=18):
    html = render_new_year_html(bundle)
    html_qa = validate_html_report(html, bundle["profile"])
    with TemporaryDirectory(prefix="harujido-pdf-qa-") as tmp:
        candidate = Path(tmp) / Path(output).name
        previews = Path(tmp) / "previews" if preview_dir is not None else None
        browser_qa = render_pdf_from_html(html, candidate, preview_dir=previews)
        pdf = candidate.read_bytes()
        pdf_qa = validate_pdf_bytes(pdf, bundle["profile"], min_pages=min_pages, max_pages=max_pages)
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
    methods = [method["method"] for method in bundle["integrated"]["methods"] if method["used_in_reading"]]
    qa = {"pdf": output.name, "systems": methods, "html": html_qa, "browser": browser_qa,
          **pdf_qa, "passed": True}
    if qa_json:
        _write_text(qa_json, json.dumps(qa, ensure_ascii=False, indent=2) + "\n")
    return qa


def generate_samples(output, *, ephemeris=None):
    """Generate three synthetic adult reports and their offline QA artifacts."""
    output = Path(output)
    reports = []
    for name, profile in SAMPLES:
        bundle = assemble_new_year_report(profile, ephemeris=ephemeris)
        used = {m["method"] for m in bundle["integrated"]["methods"] if m["used_in_reading"]}
        if ephemeris is not None and used != set(SYSTEMS):
            missing = ", ".join(label for key, label in SYSTEMS.items() if key not in used)
            raise ValueError(f"{name}: 지정한 천체력으로 일부 체계를 계산하지 못했습니다 ({missing}).")
        qa = _report_files(bundle, output / f"{name}.pdf", html_out=output / f"{name}.html",
                           qa_json=output / f"{name}.qa.json", preview_dir=output / f"{name}-previews",
                           min_pages=12, max_pages=16)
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
    parser.add_argument("--year", type=int, default=2027)
    parser.add_argument("--ephemeris", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--html-out", type=Path)
    parser.add_argument("--qa-json", type=Path)
    parser.add_argument("--samples-dir", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.samples_dir:
            if any((args.birth_date, args.birth_time, args.unknown_time, args.output, args.html_out, args.qa_json)):
                parser.error("--samples-dir에는 단일 리포트 입력과 출력 경로를 함께 지정할 수 없습니다.")
            qa = generate_samples(args.samples_dir, ephemeris=args.ephemeris)
        else:
            if not (args.birth_date and args.output):
                parser.error("단일 리포트에는 --birth-date와 --output이 필요합니다.")
            fields = ("birth_date", "birth_time_precision", "unknown_time", "gender", "timezone",
                      "display_name", "birth_calendar", "birth_leap_month")
            profile = {field: getattr(args, field) for field in fields}
            profile["birth_time"] = args.birth_time or ""
            bundle = assemble_new_year_report(profile, year=args.year, ephemeris=args.ephemeris)
            qa = _report_files(bundle, args.output, html_out=args.html_out, qa_json=args.qa_json)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(qa, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
