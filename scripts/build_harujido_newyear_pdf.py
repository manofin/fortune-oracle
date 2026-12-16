#!/usr/bin/env python3
"""Build the 2027 신년 리포트 PDF for one profile, locally (MONEY-02).

The report has two parts that are labelled apart on every page:

* 1부 성향: the five-system natal report (사주·자미두수·서양 점성술·베딕
  점성술·기문둔갑), read side by side ("교차 해석"). It has no dates.
* 2부 시기: 사주 only. The current 대운, the 세운 of the requested year
  (입춘 to the next 입춘) and its twelve 절기 months.

All text comes from the existing engines; this script only arranges it and
never prints the same sentence twice. It does not start the web server, does
not call a payment service or a remote model, and never writes the birth date
or birth time into the document. It refuses to build when the birth time or a
supported gender is missing, or when any of the five systems was not computed.

    python scripts/build_harujido_newyear_pdf.py --profile profile.json \
        --output report.pdf [--html report.html] [--year 2027]

profile.json: {"name": "하루", "birth_date": "1992-03-08", "birth_time": "09:15",
"gender": "female", "timezone": "Asia/Seoul", "latitude": 37.57, "longitude": 126.98}
The five-system part needs Skyfield and a DE440s kernel (HARUJIDO_EPHEMERIS_PATH),
see docs/PUBLIC_SETUP.md. PDF output needs Playwright Chromium.
"""
from __future__ import annotations

import argparse
from datetime import date
import html
import json
from pathlib import Path
import re
import sys
import tempfile

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO / "plugins")]

from hermes_ext.harujido.bazi_bridge import calculate_bazi_from_profile  # noqa: E402
from hermes_ext.harujido.dayun_report import build_dayun_report  # noqa: E402
from hermes_ext.harujido.integrated_report import build_integrated_report  # noqa: E402
from hermes_ext.harujido.seun_report import MONTH_PRACTICE, build_seun_report  # noqa: E402

FONT_DIR = REPO / "plugins/hermes_ext/harujido/fonts"
SYSTEMS = ("bazi", "ziwei", "western", "vedic", "qimen")
SYSTEM_LABELS = {"bazi": "사주", "ziwei": "자미두수", "western": "서양 점성술",
                 "vedic": "베딕 점성술", "qimen": "기문둔갑"}
# Server tags (paragraph_blocks) use "saju" for 사주.
BLOCK_TO_METHOD = {"saju": "bazi", "ziwei": "ziwei", "western": "western", "vedic": "vedic", "qimen": "qimen"}
# The 절 that opens each 절기 month, in 寅..丑 order (fixed calendar fact).
MONTH_TERMS = ("입춘", "경칩", "청명", "입하", "망종", "소서", "입추", "백로", "한로", "입동", "대설", "소한")
PILLAR_KEYS = (("time", "시주"), ("day", "일주"), ("month", "월주"), ("year", "년주"))
ELEMENTS = ("목", "화", "토", "금", "수")
NAME_LIMIT = 20
SCOPE_MARK = "계산 범위:"
# Sentences at least this long must appear once. Shorter ones are the engine's
# per-system connective clauses ("그래서 ‘탐구’ 쪽으로 봐요.") inside different
# paragraphs; they are counted and reported, not padding.
UNIQUE_SENTENCE_CHARS = 30
# "사주 · 일간 오행: 癸 · 수 → 이 풀이의 해석 규칙에서 ‘탐구’ 주제로 연결했어요."
WHY_LINE = re.compile(r"^(.+?): (.+?)(?: → 이 풀이의 해석 규칙에서 (.+?) 주제로 연결했어요\.)?$")


class Refused(ValueError):
    """The report is not built; the message never repeats the profile values."""


def _clean_profile(raw):
    if not isinstance(raw, dict):
        raise Refused("프로필은 JSON 객체여야 합니다.")
    if raw.get("unknown_time") is True or not isinstance(raw.get("birth_time"), str) or not raw["birth_time"].strip():
        raise Refused("출생 시각이 없으면 만들지 않습니다. 시주·자미두수·서양·베딕·기문 계산에 출생 시각이 필요합니다.")
    if raw.get("gender") not in ("male", "female"):
        raise Refused("대운 방향과 자미두수 계산에 쓸 성별(male/female)이 필요합니다.")
    if raw.get("calendar", "solar") != "solar":
        raise Refused("양력 생년월일만 받습니다. 음력은 양력으로 바꿔 입력해 주세요.")
    name = raw.get("name", "")
    if not isinstance(name, str) or len(name.strip()) > NAME_LIMIT:
        raise Refused(f"이름 표기는 {NAME_LIMIT}자 이하 문자열이어야 합니다.")
    keys = ("birth_date", "birth_time", "gender", "timezone", "latitude", "longitude")
    profile = {key: raw[key] for key in keys if key in raw}
    profile["calendar"] = "solar"
    return profile, name.strip() or "읽는 분"


def collect(raw_profile, year=2027, require_all_systems=True):
    """Compute every engine value the report needs. Raises Refused on any gap."""
    profile, name = _clean_profile(raw_profile)
    reference = f"{year}-03-01"   # inside the 寅 month of that 세운 year, after 입춘
    bazi = calculate_bazi_from_profile(profile, reference_date=reference)
    if bazi.ok is not True or not bazi.eight_char or not bazi.elements:
        raise Refused("사주 계산을 완료하지 못했습니다. 출생정보 형식을 확인해 주세요.")
    if not bazi.eight_char.get("time"):
        raise Refused("시주를 계산하지 못했습니다. 출생 시각이 필요합니다.")
    dayun = build_dayun_report(bazi.eight_char, bazi.dayun, profile["birth_date"], profile["gender"],
                               current_year=year)
    seun = build_seun_report(bazi.eight_char, bazi.seun, reference)
    if dayun.get("status") != "ready" or seun.get("status") != "ready" or not seun.get("seun"):
        raise Refused("대운·세운 정밀 계산을 완료하지 못했습니다.")
    if seun["seun"]["year"] != year or len(seun.get("months", [])) != 12:
        raise Refused(f"{year}년 세운과 12개월 월운을 계산하지 못했습니다.")
    natal = build_integrated_report(profile)
    used = [m["method"] for m in natal.get("methods", []) if m.get("used_in_reading")]
    missing = [SYSTEM_LABELS[m] for m in SYSTEMS if m not in used]
    if require_all_systems and missing:
        raise Refused("다섯 체계 중 계산하지 못한 체계가 있어 만들지 않습니다: " + "·".join(missing)
                      + ". 천체력(DE440s)과 Skyfield 설치를 확인해 주세요.")
    if not natal.get("computed"):
        raise Refused("성향 리포트를 계산하지 못했습니다.")
    return {"name": name, "year": year, "pillars": bazi.eight_char, "elements": bazi.elements,
            "dayun": dayun, "seun": seun, "natal": natal, "missing": missing,
            "private": (profile["birth_date"], profile["birth_time"])}


# ---------------------------------------------------------------- rendering

def esc(text):
    return html.escape(str(text), quote=True)


class Page:
    """Collects one document, never printing the same paragraph twice."""

    def __init__(self):
        self.parts = []
        self.seen = set()

    def once(self, text):
        key = re.sub(r"\s+", " ", str(text or "")).strip()
        if not key or key in self.seen:
            return False
        self.seen.add(key)
        return True

    def add(self, markup):
        self.parts.append(markup)

    def para(self, text, cls=""):
        if self.once(text):
            self.add(f'<p class="{cls}">{esc(text)}</p>' if cls else f"<p>{esc(text)}</p>")


def badges(methods):
    return "".join(f'<span class="badge sys-{m}">{esc(SYSTEM_LABELS[m])}</span>' for m in methods)


def block(page, item, fallback_text=None):
    """One server-tagged paragraph: badge + left bar for one system, neutral for cross."""
    text = item["text"] if item else fallback_text
    if not page.once(text):
        return
    systems = [BLOCK_TO_METHOD[s] for s in (item or {}).get("systems", []) if s in BLOCK_TO_METHOD]
    single = item and item.get("system") in BLOCK_TO_METHOD and len(systems) == 1
    cls = f"block sys-{systems[0]}" if single else ("block cross" if systems else "block plain")
    if single:
        # One system: the badge sits at the start of the line, so it costs no extra row.
        page.add(f'<div class="{cls}"><p>{badges(systems)} {esc(text)}</p></div>')
        return
    head = f'<div class="badges">{badges(systems)}</div>' if systems else ""
    page.add(f'<div class="{cls}">{head}<p>{esc(text)}</p></div>')


def section(page, part, title, question=None):
    q = f'<p class="question">{esc(question)}</p>' if question else ""
    page.add(f'<section class="sheet"><p class="part">{esc(part)}</p><h2>{esc(title)}</h2>{q}')


def end_section(page):
    page.add("</section>")


def element_count(elements, element):
    """The bridge keys counts as "목(木)" and omits an element it did not count (0)."""
    for key, value in elements.items():
        if key == element or key.startswith(element + "("):
            return value
    return 0


def pillar_table(data):
    pillars = data["pillars"]
    head = "".join(f"<th>{label}</th>" for _, label in PILLAR_KEYS)
    cells = "".join(f'<td class="han">{esc(pillars.get(key, ""))}</td>' for key, _ in PILLAR_KEYS)
    counts = "".join(f"<td>{esc(el)} {esc(element_count(data['elements'], el))}</td>" for el in ELEMENTS)
    return (f'<table class="grid"><tr>{head}</tr><tr>{cells}</tr></table>'
            f'<table class="grid small"><tr><th colspan="5">팔자 여덟 글자의 오행 개수</th></tr><tr>{counts}</tr></table>')


def render_html(data):
    natal, dayun, seun, year = data["natal"], data["dayun"], data["seun"], data["year"]
    chapters = {c["id"]: c for c in natal["chapters"]}
    methods = {m["method"]: m for m in natal["methods"]}
    used = [m for m in SYSTEMS if methods.get(m, {}).get("used_in_reading")]
    y = seun["seun"]
    page = Page()

    # -- cover
    page.add('<section class="sheet cover">')
    page.add(f'<p class="brand">하루지도</p><h1>{year} 신년 리포트</h1>')
    page.add(f'<p class="reader">{esc(data["name"])} 님</p>')
    page.add('<p class="sub">1부 · 다섯 체계로 읽는 성향<br>2부 · 사주로 보는 대운과 '
             f'{year}년 열두 달</p><div class="badges big">{badges(used)}</div>')
    page.add(f'<p class="window">{year}년 세운 기간 {esc(y["start_date"])} ~ {esc(y["end_date"])} (입춘 기준)</p>')
    page.add('<p class="note">출생일과 출생시각 원문은 이 문서에 적지 않았어요. 계산 결과만 실었어요.</p>')
    page.add("</section>")

    # -- how to read
    section(page, "읽기 전에", "이 리포트를 읽는 법")
    page.add('<table class="parts"><tr><th></th><th>1부 성향</th><th>2부 시기</th></tr>'
             f'<tr><th>계산 체계</th><td>{badges(used)}</td><td>{badges(["bazi"])}</td></tr>'
             '<tr><th>기준</th><td>출생 순간의 배치. 날짜에 따라 바뀌지 않아요.</td>'
             f'<td>입춘·절기로 나눈 대운 10년, {year}년 세운, 열두 달 월운</td></tr>'
             '<tr><th>읽는 방식</th><td>교차 해석: 다섯 체계가 같은 주제를 각자 어떻게 읽었는지 나란히 놓아요.</td>'
             '<td>그 시기에 해 볼 일과 살펴볼 점을 제안해요.</td></tr></table>')
    page.para("교차 해석은 여러 체계의 결과를 맞춰 보며 정답을 가리는 검증이 아니에요. "
              "체계마다 기준이 달라 서로 다른 쪽을 읽을 수 있고, 그 차이도 그대로 보여 드려요.", "lede")
    page.add('<dl class="boundary">')
    for item in natal["lead"]["boundary"]:
        page.add(f"<dt>{esc(item['label'])}</dt><dd>{esc(item['text'])}</dd>")
    page.add("</dl>")
    page.add('<h3>차례</h3><ol class="toc">'
             '<li>1부 · 한 줄 결론과 체계별 기준</li>'
             + "".join(f"<li>1부 · {esc(chapters[k]['title'])}</li>"
                       for k in ("temperament", "relationships", "work", "resources") if k in chapters)
             + f'<li>2부 · 지금의 대운</li><li>2부 · {year}년 세운</li><li>2부 · 열두 달 흐름과 실천</li>'
             '<li>실천 기록장</li><li>계산 범위와 한계</li></ol>')
    end_section(page)

    # -- part 1: conclusion
    intro = chapters.get("intro", {})
    section(page, "1부 성향 · 다섯 체계", "한 줄 결론", intro.get("question"))
    page.para(natal["lead"]["conclusion"], "lede")
    page.para(natal["lead"].get("analogy"))
    block(page, natal.get("cross_summary_block"), natal.get("cross_summary"))
    for item, text in zip(intro.get("paragraph_blocks") or [None] * len(intro.get("paragraphs", [])),
                          intro.get("paragraphs", [])):
        block(page, item, text)
    page.para(intro.get("closing"), "closing")
    end_section(page)

    # -- part 1: basis per system + natal chart
    section(page, "1부 성향 · 다섯 체계", "체계별 계산 기준")
    page.add(pillar_table(data))
    page.add('<table class="methods">')
    for method in SYSTEMS:
        row = methods.get(method)
        if not row:
            continue
        basis = row["calculation_basis"] if row["used_in_reading"] else row["reason"]
        if page.once(basis):
            page.add(f'<tr class="sys-{method}"><th>{badges([method])}</th><td>{esc(basis)}</td></tr>')
    page.add("</table>")
    scopes = [c.get("basis", "").split(SCOPE_MARK, 1)[1].strip() for c in natal["chapters"]
              if SCOPE_MARK in c.get("basis", "")]
    if scopes:
        page.para(SCOPE_MARK + " " + max(scopes, key=len), "muted")
    end_section(page)

    # -- part 1: four themes
    for key in ("temperament", "relationships", "work", "resources"):
        chapter = chapters.get(key)
        if not chapter:
            continue
        section(page, "1부 성향 · 교차 해석", chapter["title"], chapter.get("question"))
        # The engine appends the same "계산 범위: …" tail to every chapter basis; it is
        # printed once on the system page instead of four times here.
        basis = chapter.get("basis", "").split(SCOPE_MARK, 1)[0].strip()
        if basis and page.once(basis):
            page.add(f'<p class="basis"><span class="tag">원국 근거</span>{esc(basis)}</p>')
        for item, text in zip(chapter.get("paragraph_blocks") or [None] * len(chapter["paragraphs"]),
                              chapter["paragraphs"]):
            block(page, item, text)
        for label, field in (("생활 장면", "scene"), ("해볼 일", "practice")):
            if chapter.get(field) and page.once(chapter[field]):
                page.add(f'<p class="labeled {field}"><span class="tag">{label}</span>{esc(chapter[field])}</p>')
        page.para(chapter.get("closing"), "closing")
        positions = [p for p in chapter.get("why", {}).get("positions", []) if page.once(p)]
        if positions:
            rows = []
            for text in positions:
                match = WHY_LINE.match(text)
                if match:
                    where, value, poles = match.group(1), match.group(2), match.group(3) or ""
                    rows.append(f"<tr><td>{esc(where)}</td><td>{esc(value)}</td><td>{esc(poles)}</td></tr>")
                else:
                    rows.append(f'<tr><td colspan="3">{esc(text)}</td></tr>')
            page.add('<h4>근거 자리 · 해석 규칙이 연결한 방향</h4><table class="why">'
                     '<tr><th>체계 · 자리</th><th>계산값</th><th>방향</th></tr>' + "".join(rows) + "</table>")
        end_section(page)

    # -- part 2: dayun
    cycles = dayun["cycles"]
    current = next((c for c in cycles if c.get("is_current")), None)
    section(page, "2부 시기 · 사주", "지금의 대운", "앞으로 몇 해 동안 이어지는 큰 흐름은 무엇일까요")
    if current:
        page.add(f'<div class="hero sys-bazi"><div class="badges">{badges(["bazi"])}</div>'
                 f'<p class="big han">{esc(current["pillar"])} <span>{esc(current["pillar_korean"])} 대운</span></p>'
                 f'<p>{esc(current["start_year"])}–{esc(current["end_year"])}년 · 연 나이 '
                 f'{esc(current["age_from"])}–{esc(current["age_to"])}세 · 일간 기준 {esc(current["ten_god"])}</p></div>')
    page.para(dayun.get("interpretation"))
    page.para(dayun.get("reflection"), "practice-line")
    for line in dayun.get("summary", []):
        # The hero box already states the current cycle; keep the start and next-cycle lines.
        if current and current["pillar"] in line and str(current["start_year"]) in line:
            continue
        page.para(line, "muted")
    rows = "".join(
        f'<tr class="{"current" if c.get("is_current") else ""}"><td>{esc(c["start_year"])}–{esc(c["end_year"])}</td>'
        f'<td>{esc(c["age_from"])}–{esc(c["age_to"])}세</td><td class="han">{esc(c["pillar"])}</td>'
        f'<td>{esc(c["pillar_korean"])}</td><td>{esc(c["ten_god"])}</td></tr>' for c in cycles)
    page.add('<table class="grid rows"><tr><th>연도</th><th>연 나이</th><th>간지</th><th>읽기</th><th>십성</th></tr>'
             f"{rows}</table>")
    end_section(page)

    # -- part 2: seun
    section(page, "2부 시기 · 사주", f"{year}년 세운", f"{year}년에는 무엇을 눈여겨볼까요")
    page.add(f'<div class="hero sys-bazi"><div class="badges">{badges(["bazi"])}</div>'
             f'<p class="big han">{esc(y["pillar"])} <span>{esc(y["pillar_korean"])}년</span></p>'
             f'<p>{esc(y["start_date"])} ~ {esc(y["end_date"])} · 일간 기준 {esc(y["ten_god"])}</p></div>')
    for line in seun.get("summary", []):
        page.para(line, "muted")
    page.para(seun.get("interpretation"))
    page.para(seun.get("reflection"), "practice-line")
    page.para(seun.get("caution"), "caution-line")
    nxt = seun.get("next_seun")
    if nxt:
        page.para(f"다음 세운은 {nxt['year']}년 {nxt['pillar']}({nxt['pillar_korean']})이에요. "
                  "입춘이 지나면 이 리포트의 2부는 새 해로 바뀌어요.", "muted")
    end_section(page)

    # -- part 2: twelve months
    section(page, "2부 시기 · 사주", "열두 달 흐름과 실천", "달마다 무엇을 해 보면 좋을까요")
    page.para("달은 양력 1일이 아니라 절기가 드는 날에 바뀌어요. 같은 십성이 다시 오는 달은 앞의 실천을 이어 가도록 적었어요.", "muted")
    first = {}
    out = []
    for month in seun["months"]:
        god = month["ten_god"]
        if god in first:
            practice = f"{first[god]}의 실천을 이어서 해 보고, 그때와 달라진 점을 적어 보세요."
        else:
            first[god] = month["label"]
            practice = MONTH_PRACTICE.get(god, "")
        out.append(
            f'<tr><td>{esc(month["label"])}</td><td>{esc(MONTH_TERMS[month["index"]])}<br>'
            f'<span class="muted">{esc(month["start_date"][5:])} ~ {esc(month["end_date"][5:])}</span></td>'
            f'<td class="han">{esc(month["pillar"])}<br><span class="muted">{esc(month["pillar_korean"])}</span></td>'
            f'<td>{esc(god)}</td><td>{esc(practice)}</td></tr>')
        page.once(practice)
    page.add('<table class="grid rows months"><tr><th>달</th><th>절기 · 기간</th><th>간지</th><th>십성</th>'
             f'<th>핵심 실천</th></tr>{"".join(out)}</table>')
    end_section(page)

    # -- worksheet
    section(page, "기록", "실천 기록장", "해 본 일과 달라진 점을 달마다 한 줄씩 적어 보세요")
    rows = "".join(f'<tr><td>{esc(m["label"])}</td><td></td><td></td></tr>' for m in seun["months"])
    page.add(f'<table class="grid rows sheetlog"><tr><th>달</th><th>해 본 일</th><th>달라진 점</th></tr>{rows}</table>')
    end_section(page)

    # -- limits
    section(page, "범위", "계산 범위와 한계")
    page.add("<h3>1부 성향</h3>")
    limits = chapters.get("limits", {})
    for text in limits.get("paragraphs", natal.get("limitations", [])):
        page.para(text, "limit")
    page.add("<h3>2부 시기</h3>")
    for text in [*dayun.get("limits", []), *seun.get("limits", [])]:
        page.para(text, "limit")
    page.para("계산에 쓴 공개 도구: lunar-javascript(사주·절기), iztro(자미두수), Skyfield와 NASA/JPL DE440s(서양·베딕·기문 절기). "
              "글꼴: Noto Sans/Serif CJK KR(SIL OFL).", "muted")
    page.para(limits.get("closing"), "closing")
    end_section(page)

    body = "\n".join(page.parts)
    return TEMPLATE.replace("@BODY@", body).replace("@SANS@", (FONT_DIR / "NotoSansCJKkr-Regular.otf").as_uri()) \
        .replace("@SERIF@", (FONT_DIR / "NotoSerifCJKkr-Medium.otf").as_uri()).replace("@TITLE@", f"{year} 신년 리포트")


TEMPLATE = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>@TITLE@</title><style>
@font-face { font-family: "HJ Sans"; src: url("@SANS@"); }
@font-face { font-family: "HJ Serif"; src: url("@SERIF@"); }
@page { size: A4; margin: 13mm 15mm 15mm; }
:root { --ink:#192f29; --muted:#53675c; --line:#c9cfc4; --paper:#f6f4ed;
  --bazi:#b4532f; --bazi-bg:#fbeee6; --ziwei:#7a4fa8; --ziwei-bg:#f3edf9; --western:#2f5fae; --western-bg:#ebf1fa;
  --vedic:#a86d00; --vedic-bg:#fbf2df; --qimen:#1f7f76; --qimen-bg:#e5f4f1; }
* { box-sizing: border-box; }
body { font-family: "HJ Sans", sans-serif; color: var(--ink); font-size: 9.8pt; line-height: 1.52; margin: 0; word-break: keep-all; }
h1, h2, h3, .big { font-family: "HJ Serif", serif; font-weight: 500; }
.sheet { break-before: page; }
.sheet:first-child { break-before: auto; }
.part { margin: 0; font-size: 8.5pt; letter-spacing: .08em; color: var(--muted); }
h2 { font-size: 18pt; margin: 1mm 0 0; }
h3 { font-size: 12pt; margin: 6mm 0 2mm; }
h4 { font-size: 9.5pt; margin: 5mm 0 1mm; color: var(--muted); }
.question { margin: 0 0 3mm; color: var(--muted); font-size: 11pt; }
p { margin: 0 0 2.2mm; }
.lede { font-size: 12pt; }
.muted, .limit { color: var(--muted); font-size: 9.5pt; }
.closing { border-top: 1px solid var(--line); padding-top: 2mm; color: var(--muted); }
.cover { display: flex; flex-direction: column; justify-content: center; min-height: 240mm; }
.cover .brand { font-size: 11pt; letter-spacing: .3em; color: var(--muted); }
.cover h1 { font-size: 34pt; margin: 4mm 0; }
.cover .reader { font-size: 16pt; margin-bottom: 10mm; }
.cover .sub { font-size: 12pt; }
.cover .window { margin-top: 12mm; }
.cover .note { color: var(--muted); font-size: 9pt; }
.badges { display: flex; flex-wrap: wrap; gap: 1.5mm; margin-bottom: 1.5mm; }
.badges.big .badge { font-size: 10pt; padding: .6mm 2.5mm; }
.block p .badge { margin-right: 1mm; vertical-align: 1px; }
.badge { display: inline-block; font-size: 8pt; font-weight: 700; padding: .2mm 1.8mm; border: 1px solid currentColor;
  border-radius: 1mm; background: #fff; }
.sys-bazi .badge, .badge.sys-bazi { color: #8a3415; }
.badge.sys-ziwei { color: #5b3487; } .badge.sys-western { color: #1f4a8f; }
.badge.sys-vedic { color: #7a4c00; } .badge.sys-qimen { color: #145e57; }
.block { border-left: 1.2mm solid #8b9a90; background: var(--paper); padding: 1.4mm 2.6mm; margin: 0 0 1.8mm; break-inside: avoid; }
.block p { margin: 0; }
.block.plain { border-left-color: var(--line); background: transparent; }
.block.sys-bazi, .hero.sys-bazi { border-left-color: var(--bazi); background: var(--bazi-bg); }
.block.sys-ziwei { border-left-color: var(--ziwei); background: var(--ziwei-bg); }
.block.sys-western { border-left-color: var(--western); background: var(--western-bg); }
.block.sys-vedic { border-left-color: var(--vedic); background: var(--vedic-bg); }
.block.sys-qimen { border-left-color: var(--qimen); background: var(--qimen-bg); }
.basis, .labeled { background: var(--paper); border: 1px solid var(--line); border-radius: 1.5mm; padding: 1.4mm 2.6mm; font-size: 9pt; }
.tag { display: inline-block; font-weight: 700; margin-right: 2mm; }
.practice-line { border-left: 1.2mm solid var(--ink); padding-left: 3mm; }
.caution-line { border-left: 1.2mm dashed var(--muted); padding-left: 3mm; }
.hero { border-left: 1.5mm solid; padding: 3mm 4mm; margin-bottom: 4mm; }
.hero .big { font-size: 22pt; margin: 0; } .hero .big span { font-size: 13pt; }
.han { font-family: "HJ Serif", serif; }
table { border-collapse: collapse; width: 100%; margin: 2mm 0 4mm; }
.grid th, .grid td, .parts th, .parts td, .methods th, .methods td { border: 1px solid var(--line); padding: 1mm 1.8mm; vertical-align: top; text-align: left; }
.grid th, .parts th { background: var(--paper); font-weight: 700; }
.grid .han { font-size: 13pt; text-align: center; }
.grid.small td { font-size: 9.5pt; text-align: center; }
.rows tr { break-inside: avoid; }
.rows tr.current td { background: var(--bazi-bg); font-weight: 700; }
.months td { font-size: 9pt; line-height: 1.4; } .months td:last-child { width: 46%; }
.sheetlog td { height: 15mm; } .sheetlog td:first-child { width: 14%; }
.methods th { width: 24%; } .methods td { font-size: 9.5pt; }
.boundary { display: grid; grid-template-columns: 16mm 1fr; gap: 1mm 3mm; }
.boundary dt { font-weight: 700; } .boundary dd { margin: 0; }
.toc { padding-left: 6mm; }
.why { font-size: 8.3pt; line-height: 1.35; color: var(--muted); margin: 0; }
.why th, .why td { border-bottom: 1px solid var(--line); padding: .6mm 1.5mm; text-align: left; vertical-align: top; }
.why th { font-weight: 700; } .why td:last-child { white-space: nowrap; }
</style></head><body>
@BODY@
</body></html>
"""


def document_sentences(markup):
    """Visible text split into sentences, for the no-repetition and privacy checks."""
    text = re.sub(r"<style.*?</style>", " ", markup, flags=re.S)
    text = html.unescape(re.sub(r"<[^>]+>", "\n", text))
    return [s.strip() for s in re.split(r"(?<=[.?!요다])\s+|\n", text) if s.strip()]


def check_document(markup, data):
    """Return problems that must stop delivery."""
    problems = []
    text = html.unescape(re.sub(r"<[^>]+>", " ", re.sub(r"<style.*?</style>", " ", markup, flags=re.S)))
    birth_date, birth_time = data["private"]
    y, m, d = birth_date.split("-")
    for needle in (birth_date, birth_time, f"{y}년 {int(m)}월 {int(d)}일", f"{y}.{m}.{d}"):
        if needle in text:
            problems.append("출생일·출생시각 원문이 문서에 있습니다.")
            break
    if "교차 검증" in text:
        problems.append("'교차 검증' 표현이 있습니다.")
    _, repeated = repetition(markup)
    if repeated:
        problems.append(f"같은 문장이 두 번 이상 나옵니다: {len(repeated)}개")
    return problems


def repetition(markup):
    """(short connective clauses seen more than once, long sentences seen more than once)."""
    counts = {}
    for sentence in document_sentences(markup):
        counts[sentence] = counts.get(sentence, 0) + 1
    short = sorted(s for s, n in counts.items() if n > 1 and 15 <= len(s) < UNIQUE_SENTENCE_CHARS)
    long = sorted(s for s, n in counts.items() if n > 1 and len(s) >= UNIQUE_SENTENCE_CHARS)
    return short, long


def count_pdf_pages(path):
    data = Path(path).read_bytes()
    return len(re.findall(rb"/Type\s*/Page(?![s\w])", data))


def print_pdf(html_text, output):
    from playwright.sync_api import sync_playwright
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "report.html"
        source.write_text(html_text, encoding="utf-8")
        with sync_playwright() as p:
            browser = p.chromium.launch()
            try:
                page = browser.new_page()
                page.route("**/*", lambda route: route.continue_() if route.request.url.startswith("file:")
                           else route.abort())
                page.goto(source.as_uri(), wait_until="load")
                page.evaluate("document.fonts.ready")
                page.pdf(path=str(output), format="A4", print_background=True, prefer_css_page_size=True,
                         display_header_footer=True, header_template="<span></span>",
                         footer_template='<div style="width:100%;font-size:8px;color:#53675c;text-align:center">'
                                         '<span class="pageNumber"></span> / <span class="totalPages"></span></div>')
            finally:
                browser.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="PDF path")
    parser.add_argument("--html", type=Path, help="also keep the print HTML here")
    parser.add_argument("--year", type=int, default=2027)
    parser.add_argument("--min-pages", type=int, default=12)
    parser.add_argument("--max-pages", type=int, default=16)
    args = parser.parse_args(argv)
    try:
        data = collect(json.loads(args.profile.read_text(encoding="utf-8")), year=args.year)
    except (Refused, json.JSONDecodeError) as exc:
        print(f"REFUSED {exc}", file=sys.stderr)
        return 2
    markup = render_html(data)
    problems = check_document(markup, data)
    if problems:
        print("BLOCKED " + " / ".join(problems), file=sys.stderr)
        return 3
    if args.html:
        args.html.write_text(markup, encoding="utf-8")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    print_pdf(markup, args.output)
    pages = count_pdf_pages(args.output)
    size = args.output.stat().st_size
    short, _ = repetition(markup)
    print(json.dumps({"pages": pages, "bytes": size, "systems": len(SYSTEMS) - len(data["missing"]),
                      "repeated_connective_clauses": len(short),
                      "year": args.year, "output": str(args.output)}, ensure_ascii=False))
    if not args.min_pages <= pages <= args.max_pages:
        print(f"BLOCKED 쪽수 {pages}쪽이 {args.min_pages}~{args.max_pages}쪽 범위 밖입니다.", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
