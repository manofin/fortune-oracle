"""Loopback-only browser checks for explicitly enabled integrated readings.

Start the temporary preview with the astronomy dependencies, DE440s,
HARUJIDO_WEB_INTEGRATED_ENABLED=1 and HARUJIDO_WEB_BIRTH_LOCATION_ENABLED=1.
"""
import argparse
import copy
import json
import re
from pathlib import Path
import struct
from urllib.parse import urlparse

from harujido_web_browser_forms import open_birth_form, open_delete_dialog, open_reading_view
from playwright.sync_api import sync_playwright, expect


CONTRAST = """(fg, bg) => {
  const lum = color => {
    const [r, g, b] = color.match(/[\\d.]+/g).slice(0, 3).map(Number).map(v => v / 255)
      .map(v => v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const [a, b] = [lum(fg), lum(bg)].sort((x, y) => y - x);
  return (a + 0.05) / (b + 0.05);
}"""


def check_toc_styles(page, output, passed):
    """Every TOC entry looks like a control; the current one stands out in both schemes."""
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        for width in (320, 390):
            page.set_viewport_size({"width": width, "height": 844})
            page.locator("#reading-toc").scroll_into_view_if_needed()
            page.wait_for_timeout(300)            # let the .12s colour transition settle before sampling
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (scheme, width)
            facts = page.evaluate(f"""() => {{
              const contrast = {CONTRAST};
              const links = [...document.querySelectorAll('#reading-toc .toc-list a')];
              const current = links.filter(link => link.getAttribute('aria-current') === 'location');
              const other = links.find(link => !link.hasAttribute('aria-current'));
              const panel = getComputedStyle(document.getElementById('reading-toc')).backgroundColor;
              const cur = getComputedStyle(current[0]), pill = getComputedStyle(current[0], '::after');
              const rest = getComputedStyle(other), chevron = getComputedStyle(other, '::after');
              const clipped = links.filter(link => {{
                const box = link.getBoundingClientRect();
                return box.left < 0 || box.right > innerWidth || link.scrollWidth > link.clientWidth + 1
                  || [...link.children].some(child => {{
                    const r = child.getBoundingClientRect(); return r.left < box.left || r.right > box.right; }});
              }}).length;
              return {{
                current: current.length, clipped,
                heights: links.map(link => link.getBoundingClientRect().height),
                label: contrast(cur.color, cur.backgroundColor),
                fill: contrast(cur.backgroundColor, panel),
                pill: contrast(pill.color, pill.backgroundColor), pillText: pill.content,
                bar: parseFloat(cur.borderLeftWidth),
                restText: contrast(rest.color, rest.backgroundColor),
                restBorder: contrast(rest.borderTopColor, panel),
                restBorderWidth: parseFloat(rest.borderTopWidth),
                chevron: chevron.content,
              }};
            }}""")
            label = (scheme, width, facts)
            assert facts["current"] == 1 and facts["clipped"] == 0, label
            assert min(facts["heights"]) >= 44 - .01, label
            assert facts["label"] >= 4.5 and facts["pill"] >= 4.5 and facts["restText"] >= 4.5, label
            assert facts["fill"] >= 3 and facts["restBorder"] >= 3 and facts["restBorderWidth"] >= 1, label
            assert facts["pillText"] == '"읽는 중"' and facts["chevron"] == '"›"' and facts["bar"] >= 5, label
            page.locator("#reading-toc").screenshot(path=str(output / f"{width}-{scheme}-toc.png"), animations="disabled")
        page.locator("#integrated-methods-section").scroll_into_view_if_needed()
        page.screenshot(path=str(output / f"{width}-{scheme}-methods-folded.png"), animations="disabled")
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 390, "height": 844})
    passed.append("TOC entries are bordered 44px+ controls; the current one is filled with an AA label and pill in light and dark at 320/390px")


PERSPECTIVES = ("bazi", "ziwei", "western", "vedic", "qimen")
SLASH_ID = re.compile(r"(?<![:/A-Za-z0-9_-])[a-z][a-z0-9_-]+/[a-z0-9_/-]+")


def check_visible_report_text(page, actual):
    """Inspect the whole scroll view, including lazily populated disclosures."""
    page.locator("#reading-mode-toggle").click()
    report = page.locator("#integrated-result")
    expect(report.locator(".reading-chapter:visible")).to_have_count(len(actual["chapters"]))
    for panel in report.locator("details:not(.integrated-method)").all():
        panel.evaluate("el => el.open = true")
        if panel.get_attribute("class") != "cross-summary-fold":
            expect(panel).to_have_attribute("data-hydrated", "1")
    for chapter in actual["chapters"]:
        why = chapter["why"]
        fold = report.locator(f'#chapter-{chapter["id"]} .chapter-why')
        if not why["positions"]:
            expect(fold).to_have_count(0)
            continue
        assert any(SLASH_ID.search(rule) for rule in why["rules"])
        expect(fold.locator("li")).to_have_text(why["positions"])
        split_count = chapter["why_split_count"]
        if split_count:
            expect(fold.locator("h4.split")).to_have_text("여러 방향을 짚은 체계 · 집계 제외")
            expect(fold.locator("h4.split + ul li")).to_have_text(why["positions"][-split_count:])
        else:
            expect(fold.locator("h4.split")).to_have_count(0)
        expect(fold.locator(".field-note")).to_have_text(f'{why["period"]} {why["scope"]}')

    # Method cards are an accordion. Check the page while each one is open.
    cards = report.locator("details.integrated-method")
    expect(cards).to_have_count(len(PERSPECTIVES))
    for card in cards.all():
        card.locator("summary").click()
        expect(card.locator(".method-reading")).to_be_visible()
        visible = re.sub(r"https?://\S+", "", page.locator("body").inner_text())
        assert not (leaks := SLASH_ID.findall(visible)), leaks
    page.locator("#reading-mode-toggle").click()


def check_perspective_colors(page, output, actual, passed):
    """Each reading system reads as its own lens: distinct accent, border, tint and ink, all AA."""
    used = {m["method"] for m in actual["methods"]}
    values = {e["id"]: (e["method"], e["label"], e["value"]) for e in actual["evidence"]}
    rows = {(theme["id"], c["method"], frozenset(values[key] for key in c["evidence_ids"]))
            for theme in actual["themes"] for c in theme["claims"]}
    claimed = sorted(method for _, method, _ in rows)
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        for width in (320, 390):
            page.set_viewport_size({"width": width, "height": 844})
            page.locator("#integrated-methods-section").scroll_into_view_if_needed()
            page.wait_for_timeout(150)
            facts = page.evaluate(f"""(ids) => {{
              const contrast = {CONTRAST};
              const css = getComputedStyle;
              const root = css(document.documentElement);
              const paper = css(document.getElementById('integrated-methods-section')).backgroundColor;
              // Token palettes, qimen included: resolve every --sys-<id>-* through a probe.
              const probe = document.createElement('div');
              probe.style.cssText = 'position:absolute;visibility:hidden;border:1px solid';
              const white = (probe.style.color = 'var(--white)', document.body.append(probe), css(probe).color);
              const palettes = ids.map(id => {{
                const get = key => (probe.style.color = `var(--sys-${{id}}-${{key}})`, css(probe).color);
                const p = {{id, accent: get('accent'), bg: get('bg'), ink: get('ink'), border: get('border')}};
                return {{...p, inkBg: contrast(p.ink, p.bg), inkWhite: contrast(p.ink, white),
                  accentBg: contrast(p.accent, p.bg), accentPaper: contrast(p.accent, paper),
                  borderBg: contrast(p.border, p.bg), borderPaper: contrast(p.border, paper)}};
              }});
              probe.remove();
              const cards = [...document.querySelectorAll('#integrated-methods .integrated-method')].map(card => {{
                const c = css(card), q = sel => card.querySelector(sel);
                const label = css(q('.method-label')), state = css(q('.method-state'));
                const takeaway = q('.method-takeaway'), reason = q('.method-reason');
                const interp = [...card.querySelectorAll('.method-interpretation')].map(n => css(n));
                const heads = [...card.querySelectorAll('.method-theme h5')].map(n => css(n).color);
                return {{
                  id: card.dataset.method, accent: c.borderLeftColor, bar: parseFloat(c.borderLeftWidth),
                  border: c.borderTopColor, surface: c.backgroundColor, ink: label.color,
                  label: contrast(label.color, c.backgroundColor),
                  state: contrast(state.color, state.backgroundColor),
                  takeaway: takeaway ? contrast(css(takeaway).color, c.backgroundColor) : null,
                  takeawayInk: takeaway ? css(takeaway).color : null,
                  reason: reason ? contrast(css(reason).color, c.backgroundColor) : null,
                  accentSurface: contrast(c.borderLeftColor, c.backgroundColor),
                  accentPaper: contrast(c.borderLeftColor, paper), borderPaper: contrast(c.borderTopColor, paper),
                  interpOk: interp.every(n => n.borderLeftColor === c.borderLeftColor && parseFloat(n.borderLeftWidth) >= 3
                    && contrast(n.color, c.backgroundColor) >= 4.5),
                  headsOk: heads.every(color => color === label.color),
                }};
              }});
              const tagged = sel => [...document.querySelectorAll(sel)].map(n => {{
                const c = css(n);
                return {{id: n.dataset.method, ink: c.color, accent: c.borderLeftColor,
                  text: contrast(c.color, c.backgroundColor === 'rgba(0, 0, 0, 0)' ? css(document.body).backgroundColor : c.backgroundColor)}};
              }});
              return {{palettes, cards, claims: tagged('.theme-claims .claim-method'),
                claimRows: tagged('.theme-claims > li'), evidence: tagged('#integrated-evidence dt'),
                overflow: document.documentElement.scrollWidth > innerWidth}};
            }}""", list(PERSPECTIVES))
            label = (scheme, width)
            assert not facts["overflow"], label
            palettes = facts["palettes"]
            for key in ("accent", "bg", "ink", "border"):
                assert len({p[key] for p in palettes}) == len(PERSPECTIVES), (label, key, palettes)
            for p in palettes:
                assert p["inkBg"] >= 4.5 and p["inkWhite"] >= 4.5, (label, p)
                assert min(p["accentBg"], p["accentPaper"], p["borderBg"], p["borderPaper"]) >= 3, (label, p)
            cards = facts["cards"]
            assert {c["id"] for c in cards} == used and len(cards) == len(used), (label, cards)
            for key in ("accent", "border", "surface", "ink"):
                assert len({c[key] for c in cards}) == len(cards), (label, key, cards)
            by_id = {p["id"]: p for p in palettes}
            for c in cards:
                p = by_id[c["id"]]
                assert (c["accent"], c["border"], c["surface"], c["ink"]) == (p["accent"], p["border"], p["bg"], p["ink"]), (label, c)
                assert c["bar"] >= 4 and c["label"] >= 4.5 and c["state"] >= 4.5, (label, c)
                assert c["accentSurface"] >= 3 and c["accentPaper"] >= 3 and c["borderPaper"] >= 3, (label, c)
                assert c["takeaway"] is None or (c["takeaway"] >= 4.5 and c["takeawayInk"] == p["ink"]), (label, c)
                assert c["reason"] is None or c["reason"] >= 4.5, (label, c)
                assert c["interpOk"] and c["headsOk"], (label, c)
            assert sorted(x["id"] for x in facts["claims"]) == claimed, label
            assert sorted(x["id"] for x in facts["claimRows"]) == claimed, label
            # Rows and evidence carry the 4px accent bar; the claim badge is outlined in the system border.
            for group, key in (("claims", "border"), ("claimRows", "accent"), ("evidence", "accent")):
                for x in facts[group]:
                    assert x["id"] in by_id and x["accent"] == by_id[x["id"]][key], (label, group, x)
            for group in ("claims", "evidence"):
                for x in facts[group]:
                    assert x["ink"] == by_id[x["id"]]["ink"] and x["text"] >= 4.5, (label, group, x)
            assert len(facts["evidence"]) == len(set(values.values())), label
            page.locator("#integrated-methods-section").screenshot(
                path=str(output / f"{width}-{scheme}-perspectives.png"), animations="disabled")
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 390, "height": 844})
    passed.append("5 system palettes are pairwise distinct and AA (text 4.5, bar/border 3) in light and dark at 320/390px; "
                  "cards, claim labels and evidence rows carry their own system colours")


SYSTEM_LABELS = {"saju": "사주", "ziwei": "자미", "western": "점성술", "vedic": "베딕", "qimen": "기문"}
SYSTEM_NAMES = {"saju": "사주팔자", "ziwei": "자미두수", "western": "서양 점성술", "vedic": "베딕 점성술", "qimen": "기문둔갑"}
SYSTEM_PALETTE = {"saju": "bazi", "ziwei": "ziwei", "western": "western", "vedic": "vedic", "qimen": "qimen"}
SYSTEM_ORDER = tuple(SYSTEM_LABELS)


def canonical(systems):
    return [s for s in SYSTEM_ORDER if s in systems]


def expected_body_blocks(actual):
    """Server-tagged body paragraphs that must render tinted, in document order."""
    rows = []
    lead = actual.get("cross_summary_block")
    if actual.get("cross_summary") and lead and lead["systems"]:
        rows.append(("lead", lead))
    if supporting := actual.get("supporting_summary_block"):
        rows.append(("lead", supporting))
    for chapter in actual["chapters"]:
        # 원국 근거 is a quiet footnote at the chapter's end, checked in check_basis_footnotes.
        rows.extend((chapter["id"], block) for block in chapter["paragraph_blocks"] if block["systems"])
    return rows


def check_evidence_fonts(page, cdp, chapter):
    """Inspect actual glyph runs, including text split by inline glossary buttons."""
    selector = f"#chapter-{chapter} .chapter-evidence-fold"
    fold = page.locator(selector)
    page.evaluate("document.fonts.ready")
    cards = fold.locator(".system-block[data-method]:visible")
    expect(cards).to_have_count(5)
    assert {card.get_attribute("data-method") for card in cards.all()} == set(PERSPECTIVES)
    assert re.search("[一-鿿]", fold.locator(".chapter-basis-foot").inner_text())
    assert all(re.search("[가-힣]", card.inner_text()) for card in cards.all())
    # CDP counts direct text children. Hidden definition notes have no glyph runs.
    text = fold.evaluate("""el => [...el.querySelectorAll('*')].map(n =>
        n.getClientRects().length ? [...n.childNodes].filter(c => c.nodeType === Node.TEXT_NODE)
          .map(c => c.data).join('') : '')""")
    root = cdp.send("DOM.getDocument")["root"]["nodeId"]
    ids = cdp.send("DOM.querySelectorAll", {"nodeId": root, "selector": selector + " *"})["nodeIds"]
    for node, line in zip(ids, text, strict=True):
        if not line.strip():
            continue
        fonts = cdp.send("CSS.getPlatformFontsForNode", {"nodeId": node})["fonts"]
        assert fonts and all(f["isCustomFont"] and f["familyName"] == "Harujido Sans" for f in fonts), (line, fonts)
        assert sum(f["glyphCount"] for f in fonts) >= len("".join(line.split())), (line, fonts)


def check_tie_layout(fold, options, output, scheme, chapter, width):
    expect(fold.locator(".tie-compare")).to_have_text("방향별 비교")
    checks = fold.locator(".chapter-tie-check:visible")
    assert len(options) == checks.count() >= 2
    for check, option in zip(checks.all(), options):
        expect(check.locator(".label-tag")).to_have_text(f"‘{option['label']}’에 가까울 때")
        expect(check).to_contain_text(option["reading"])
        expect(check).to_contain_text(option["practice"])
    assert checks.evaluate_all("""cards => {
      const bounds = cards.map(c => c.getBoundingClientRect());
      return bounds.every((b,i) => !i || bounds[i-1].bottom < b.top) && document.documentElement.scrollWidth === innerWidth
        && cards.every((c, i) => {
          const b = bounds[i];
          const range = document.createRange();
          range.selectNodeContents(c);
          return b.left >= 0 && b.right <= innerWidth && b.width >= c.parentElement.clientWidth * .85
            && [...c.querySelectorAll('p, .label-tag'), c].every(n =>
              n.scrollWidth <= n.clientWidth && n.scrollHeight <= n.clientHeight
              && parseFloat(getComputedStyle(n).fontSize) >= (n.matches('.label-tag') ? 14 : 16))
            && [...range.getClientRects()].every(r => r.left >= b.left && r.right <= b.right
              && r.top >= b.top && r.bottom <= b.bottom);
        });
    }"""), (chapter, scheme)
    if width == 320:
        fold.locator(".chapter-tie-check").first.screenshot(path=output / f"{width}-{scheme}-{chapter}-tie.png", animations="disabled",
                           style="#reading-progress { visibility: hidden; }")


def check_body_system_colors(page, output, actual, passed):
    """COLOR-02: unfolded body paragraphs show their system by badge + bar + tint, never colour alone."""
    expected = expected_body_blocks(actual)
    assert expected, "the synthetic report should tag at least one body paragraph"
    cdp = page.context.new_cdp_session(page)
    cdp.send("DOM.enable")
    cdp.send("CSS.enable")
    ties = set()
    rows = []
    for chapter in ("basis", "limits"):
        page.locator(f'#reading-toc a[data-chapter="{chapter}"]').press("Enter")
        fold = page.locator(f"#chapter-{chapter} .chapter-close-fold")
        expect(fold.locator(".chapter-body")).to_have_count(0)
        fold.locator("summary").press("Enter")
        expect(fold.locator(".chapter-body")).to_be_visible()
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        for width in (320, 390):
            page.set_viewport_size({"width": width, "height": 844})
            page.wait_for_timeout(150)
            for chapter in actual["chapters"]:
                if chapter["group"] != "themes":
                    continue
                page.locator(f'#reading-toc a[data-chapter="{chapter["id"]}"]').click()
                body = page.locator(f'#chapter-{chapter["id"]} .chapter-body')
                blocks = chapter["paragraph_blocks"]
                summary = body.locator(":scope > .chapter-summary:first-child")
                core = blocks[0]
                expect(summary.locator("h4, .chapter-summary-label, .chapter-tie-check")).to_have_count(0)
                expect(page.locator(f'#chapter-title-{chapter["id"]}')).to_contain_text(chapter["question"])
                fold = body.locator(".chapter-evidence-fold")
                expect(fold).not_to_have_attribute("open", "")
                expect(summary.locator(".chapter-reading")).to_have_text(core["reading"], use_inner_text=True)
                for selector, text in ((".chapter-contrast", core["contrast_note"]),
                                       (".chapter-basis-line", "근거 " + core["basis_line"] if core["basis_line"] else "")):
                    if text:
                        expect(summary.locator(selector)).to_have_text(text, use_inner_text=True)
                    else:
                        expect(summary.locator(selector)).to_have_count(0)
                expect(summary.locator(".chapter-practice")).to_have_text(
                    "해 볼 것 " + core["practice"], use_inner_text=True)
                expect(fold.locator("summary")).to_have_text("다섯 체계가 각각 본 근거 보기")
                fold.locator("summary").click()
                expect(fold.locator(".chapter-basis-detail")).to_have_text(
                    "상세 근거 " + core["basis_detail"], use_inner_text=True)
                expect(fold.locator(".system-block[data-method]:visible")).to_have_count(5)
                if core["mode"] == "tie":
                    page.evaluate("document.fonts.ready")
                    check_tie_layout(fold, core["tie_options"], output, scheme, chapter["id"], width)
                    if width == 320:
                        ties.add(scheme)
                if width == 320:
                    check_evidence_fonts(page, cdp, chapter["id"])
                roles = ["supporting" if b["system"] in ("vedic", "qimen") else b["role"] for b in blocks[1:]]
                headings = {"evidence": "계산 근거", "supporting": "출생 차트 기준 보조 시선",
                            "majority": "큰 줄기에서 본 근거", "minority": "다른 시각 · 소수 의견",
                            "split": "여러 방향을 짚은 체계 · 집계 제외"}
                assert body.locator(".chapter-evidence-heading:not(.tie-compare)").all_text_contents() == [
                    headings[role] for role in dict.fromkeys(roles)]
                expect(fold.locator(".chapter-closing + .supporting")).to_have_text(headings["supporting"])
                assert sorted(fold.locator(".supporting ~ .system-block[data-method]").evaluate_all(
                    "nodes => nodes.map(n => n.dataset.method)")) == ["qimen", "vedic"]
                layout = body.evaluate(f"""body => {{
                  const card = body.firstElementChild, css = getComputedStyle, contrast = {CONTRAST};
                  const c = css(card), h = css(body.previousElementSibling);
                  const badges = [...card.querySelectorAll('.system-badge')];
                  const titles = [...body.querySelectorAll('.chapter-evidence-heading')];
                  let surface = body;
                  while (css(surface).backgroundColor === 'rgba(0, 0, 0, 0)') surface = surface.parentElement;
                  const bg = css(surface).backgroundColor;
                  const backdrop = n => css(n).backgroundColor === 'rgba(0, 0, 0, 0)'
                    ? backdrop(n.parentElement) : css(n).backgroundColor;
                  const coreText = body.querySelectorAll('.chapter-summary p, .chapter-summary .label-tag, .chapter-basis-detail, .chapter-basis-detail .label-tag, .chapter-tie-check p, .chapter-tie-check .label-tag, .chapter-evidence-fold > summary');
                  const edges = body.querySelectorAll('.chapter-practice, .chapter-tie-check');
                  return [...coreText].every(n => contrast(css(n).color, backdrop(n)) >= 4.5)
                    && [...edges].every(n => contrast(css(n).borderLeftColor, backdrop(n)) >= 3)
                    && document.documentElement.scrollWidth === innerWidth && card.scrollWidth <= card.clientWidth
                    && titles.every(t => contrast(css(t).color, bg) >= 4.5)
                    && titles.filter(t => t.matches('.minority, .split')).every(t => contrast(css(t).borderTopColor, bg) >= 3)
                    && badges.every(b => b.offsetTop === badges[0].offsetTop && b.scrollWidth <= b.clientWidth)
                    && c.boxShadow !== 'none' && contrast(c.borderLeftColor, c.backgroundColor) >= 3
                    && parseFloat(h.fontSize) > parseFloat(css(card.querySelector('.chapter-reading')).fontSize)
                    && Number(h.fontWeight) >= 600 && contrast(h.color, c.backgroundColor) >= 4.5
                    && contrast(c.borderTopColor, c.backgroundColor) >= 3;
                }}""")
                assert layout, (scheme, width, chapter["id"])
                fold.locator("summary").click()
            facts = page.evaluate(f"""() => {{
              const contrast = {CONTRAST};
              const css = getComputedStyle;
              const page = css(document.body).backgroundColor;
              const solid = (node) => {{
                for (let n = node; n; n = n.parentElement) {{
                  const bg = css(n).backgroundColor;
                  if (bg !== 'rgba(0, 0, 0, 0)') return bg;
                }}
                return page;
              }};
              return {{
                blocks: [...document.querySelectorAll('#reading-lead .system-block, #integrated-chapters .system-block:not(.chapter-basis-foot)')].map(b => {{
                  // The cross anchor sits flat inside the hero card, so the card carries its bar and surface.
                  const frame = b.classList.contains('cross-anchor') ? b.closest('#reading-lead') : b;
                  const c = css(frame), text = b.querySelector(':scope > .chapter-reading, :scope > .cross-summary')
                    || b.querySelector(':scope > p'), behind = solid(frame.parentElement);
                  const badges = [...b.querySelectorAll(':scope > .system-badges > .system-badge')].map(n => {{
                    const s = css(n);
                    return {{text: n.textContent, method: n.dataset.method, ink: contrast(s.color, s.backgroundColor),
                      edge: contrast(s.borderTopColor, s.backgroundColor), name: n.getAttribute('aria-label'), title: n.title}};
                  }});
                  // Remove the folded definition to compare the sentence itself.
                  const plain = text.cloneNode(true);
                  plain.querySelectorAll('.label-tag, .term-note').forEach(n => n.remove());
                  return {{chapter: b.closest('[data-chapter]')?.dataset.chapter || 'lead', system: b.dataset.system,
                    method: b.dataset.method || null, text: plain.textContent, bar: parseFloat(c.borderLeftWidth),
                    tint: c.backgroundColor, bg: behind,
                    body: contrast(css(text).color, c.backgroundColor),
                    barTint: contrast(c.borderLeftColor, c.backgroundColor), barPage: contrast(c.borderLeftColor, behind),
                    terms: [...text.querySelectorAll('.term')].map(t => contrast(css(t).color, c.backgroundColor)),
                    badges, listLabel: b.querySelector(':scope > .system-badges').getAttribute('aria-label')}};
                }}),
                overflow: document.documentElement.scrollWidth > innerWidth,
              }};
            }}""")
            label = (scheme, width)
            assert not facts["overflow"], label
            got = facts["blocks"]
            assert [(b["chapter"], b["system"]) for b in got] == [(c, x["system"]) for c, x in expected], (label, got)
            tints = {}
            for b, (_, block) in zip(got, expected):
                order = canonical(block["systems"])
                assert [x["text"] for x in b["badges"]] == [SYSTEM_LABELS[s] for s in order] and b["listLabel"], (label, b)
                assert [(x["name"], x["title"]) for x in b["badges"]] == [(SYSTEM_NAMES[s],) * 2 for s in order], (label, b)
                assert [x["method"] for x in b["badges"]] == [SYSTEM_PALETTE[s] for s in order], (label, b)
                assert all(t >= 4.5 for t in b["terms"]), (label, b)
                if b["chapter"] == "lead":
                    assert b["text"] == block["text"], (label, b)
                else:
                    assert b["text"].strip() == block.get("reading", block["text"]).strip(), (label, b)
                assert b["method"] == (None if block["system"] == "cross" else SYSTEM_PALETTE[block["system"]]), (label, b)
                assert b["bar"] >= 4 and b["body"] >= 4.5 and b["barTint"] >= 3 and b["barPage"] >= 3, (label, b)
                assert all(x["ink"] >= 4.5 and x["edge"] >= 3 for x in b["badges"]), (label, b)
                # The lead cross summary is measured on the single hero card that frames it.
                if block.get("role") == "summary":
                    assert b["tint"] == next(iter(tints["anchor"])), (label, b)
                else:
                    tints.setdefault("anchor" if b["chapter"] == "lead" else b["system"], set()).add(b["tint"])
                rows.append((scheme, width, b["system"], round(b["body"], 2), round(b["barTint"], 2), round(b["barPage"], 2),
                             round(min(x["ink"] for x in b["badges"]), 2)))
            # One tint per system, and single-system tints differ from the neutral cross block and the anchor.
            assert all(len(v) == 1 for v in tints.values()), (label, tints)
            assert len({next(iter(v)) for v in tints.values()}) == len(tints), (label, tints)
            if width == 390:
                page.locator("#reading-lead").screenshot(path=str(output / f"{width}-{scheme}-body-lead.png"), animations="disabled")
                for chapter in ("temperament", "relationships", "basis"):
                    page.locator(f'#reading-toc a[data-chapter="{chapter}"]').click()
                    page.wait_for_timeout(150)
                    page.locator(f"#chapter-{chapter} .chapter-body").screenshot(
                        path=str(output / f"{width}-{scheme}-body-{chapter}.png"), animations="disabled")
                page.locator('#reading-toc a[data-chapter="temperament"]').click()
                expect(page.locator("#chapter-temperament")).to_be_visible()
    assert ties == {"light", "dark"}, "the fixture must exercise both tie criteria at 320px"
    cdp.detach()
    passed.append("320px light/dark tie criteria stack without clipping and all five expanded cards and natal "
                  "Hanja use only self-hosted Harujido Sans glyphs in chapters 02-05")
    worst = {}
    for scheme, width, system, body, bar_tint, bar_page, badge in rows:
        key = (scheme, system)
        cur = worst.get(key, (99, 99, 99, 99))
        worst[key] = tuple(min(a, b) for a, b in zip(cur, (body, bar_tint, bar_page, badge)))
    (output / "body-contrast.json").write_text(json.dumps(
        [{"scheme": s, "system": y, "body_text": v[0], "bar_vs_tint": v[1], "bar_vs_page": v[2], "badge_text": v[3]}
         for (s, y), v in sorted(worst.items())], ensure_ascii=False, indent=1), encoding="utf-8")
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 390, "height": 844})
    passed.append(f"{len(expected)} tagged paragraphs and four chapter leads meet contrast at 320/390px in light "
                  "and dark, with one-line summary badges and headings for each populated evidence group")


def check_basis_footnotes(page, output, actual, passed):
    """원국 근거 closes chapters 02-05 as a quiet footnote: after the reading, scene,
    practice and closing, smaller than body text, AA contrast, no overflow, one badge line."""
    assert actual["chapters"][-1]["title"] == "성향 분석의 한계", actual["chapters"][-1]
    expect(page.locator('#reading-toc a[data-chapter="limits"]')).to_contain_text("성향 분석의 한계")
    with_basis = [c for c in actual["chapters"] if c["basis"]]
    assert [c["number"] for c in with_basis] == [2, 3, 4, 5], [c["id"] for c in with_basis]
    titles = ["기질", "관계", "일과 공부", "돈과 시간"]
    assert [chapter["title"] for chapter in with_basis] == titles
    expect(page.locator("#reading-toc-note")).to_contain_text(", ".join(titles))
    for chapter in with_basis:
        expect(page.locator(f'#reading-toc a[data-chapter="{chapter["id"]}"] .toc-title')).to_have_text(chapter["title"])
        expect(page.locator(f'#chapter-title-{chapter["id"]}')).to_contain_text(chapter["title"] + ": ")
    rows = []
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        for width in (320, 390):
            page.set_viewport_size({"width": width, "height": 844})
            for chapter in with_basis:
                page.locator(f'#reading-toc a[data-chapter="{chapter["id"]}"]').click()
                expect(page.locator(f'#chapter-{chapter["id"]}')).to_be_visible()
                page.wait_for_timeout(100)
                fold = page.locator(f'#chapter-{chapter["id"]} .chapter-evidence-fold')
                fold.locator("summary").click()
                expect(fold.locator(".chapter-scene")).to_contain_text(chapter["scene"])
                assert not re.search(r"[?？]", chapter["scene"] + chapter["closing"])
                f = page.evaluate(f"""(id) => {{
                  const contrast = {CONTRAST};
                  const css = getComputedStyle;
                  const solid = (node) => {{
                    for (let n = node; n; n = n.parentElement) {{
                      const bg = css(n).backgroundColor;
                      if (bg !== 'rgba(0, 0, 0, 0)') return bg;
                    }}
                    return css(document.body).backgroundColor;
                  }};
                  const body = document.querySelector(`#chapter-${{id}} .chapter-evidence-fold`);
                  const kids = [...body.children];
                  const kind = n => n.classList.contains('chapter-basis-foot') ? 'basis'
                    : n.classList.contains('chapter-scene') ? 'scene' : n.classList.contains('chapter-practice') ? 'practice'
                    : n.classList.contains('chapter-closing') ? 'closing' : 'paragraph';
                  const foot = body.querySelector(':scope > .chapter-basis-foot');
                  const text = foot.matches('p') ? foot : foot.querySelector('.chapter-basis');
                  const t = css(text), f = css(foot);
                  const para = body.querySelector(':scope > .system-block:not(.chapter-basis-foot) > p, :scope > p:not(.chapter-basis-foot)');
                  const badges = [...foot.querySelectorAll('.system-badge')];
                  return {{order: kids.map(kind), size: parseFloat(t.fontSize), lineHeight: parseFloat(t.lineHeight) / parseFloat(t.fontSize),
                    paraSize: parseFloat(css(para).fontSize), text: text.textContent, color: t.color,
                    ink: contrast(t.color, solid(foot)), bar: parseFloat(f.borderLeftWidth), tint: f.backgroundColor,
                    label: contrast(css(text.querySelector('.label-tag')).color, solid(foot)),
                    badges: badges.map(n => {{ const s = css(n); return {{top: Math.round(n.getBoundingClientRect().top),
                      size: parseFloat(s.fontSize), ink: contrast(s.color, s.backgroundColor)}}; }}),
                    nextIsWhy: !body.parentElement.nextElementSibling || body.parentElement.nextElementSibling.classList.contains('chapter-why'),
                    overflow: document.documentElement.scrollWidth > innerWidth
                      || foot.getBoundingClientRect().right > innerWidth + .5}};
                }}""", chapter["id"])
                label = (scheme, width, chapter["id"])
                order = f["order"]
                assert order[-1] == "basis" and order.count("basis") == 1, (label, order)
                expected_tail = [k for k in ("scene", "closing") if chapter[k]]
                assert [k for k in order if k != "paragraph"] == expected_tail + ["basis"], (label, order)
                assert order.index("basis") > max(i for i, k in enumerate(order) if k == "paragraph"), (label, order)
                assert f["text"].startswith("원국 근거") and f["nextIsWhy"], (label, f)
                assert f["size"] <= 14 and f["size"] < f["paraSize"] and f["lineHeight"] <= 1.6, (label, f)
                assert f["bar"] <= 2 and f["tint"] == "rgba(0, 0, 0, 0)", (label, f)
                assert f["ink"] >= 4.5 and f["label"] >= 4.5, (label, f)
                assert all(b["ink"] >= 4.5 and b["size"] <= 12 for b in f["badges"]), (label, f)
                assert len({b["top"] for b in f["badges"]}) <= 1, (label, f)   # badges stay on one line
                assert not f["overflow"], (label, f)
                rows.append({"scheme": scheme, "width": width, "chapter": chapter["id"], "font_px": f["size"],
                             "body_px": f["paraSize"], "text_contrast": round(f["ink"], 2),
                             "badge_contrast": round(min([b["ink"] for b in f["badges"]] or [99]), 2)})
                if width == 390 and chapter["id"] == "temperament":
                    page.locator(f'#chapter-{chapter["id"]} .chapter-body').screenshot(
                        path=str(output / f"{width}-{scheme}-basis-foot.png"), animations="disabled")
                fold.locator("summary").click()
    (output / "basis-footnote.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 390, "height": 844})
    page.locator('#reading-toc a[data-chapter="temperament"]').click()
    expect(page.locator("#chapter-temperament")).to_be_visible()
    passed.append("원국 근거 sits last in chapters 02-05 (after paragraphs/scene/practice/closing) at <=14px, "
                  "smaller than body text, text/badges >= 4.5, no overflow, one badge line at 320/390 light/dark")


def check_system_palettes_in_body(page, output, passed):
    """Check text, badges, inline terms and bars for every active palette."""
    rows = []
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        for width in (320, 390):
            page.set_viewport_size({"width": width, "height": 844})
            page.wait_for_timeout(100)
            facts = page.evaluate(f"""(ids) => {{
              const contrast = {CONTRAST};
              const css = getComputedStyle;
              const host = document.querySelector('#integrated-chapters .chapter-body');
              const solid = (node) => {{
                for (let n = node; n; n = n.parentElement) {{
                  const bg = css(n).backgroundColor;
                  if (bg !== 'rgba(0, 0, 0, 0)') return bg;
                }}
                return css(document.body).backgroundColor;
              }};
              const behind = solid(host);
              return ids.map(id => {{
                const wrap = document.createElement('div');
                wrap.className = 'system-block'; wrap.dataset.method = id;
                wrap.innerHTML = `<ul class="system-badges"><li class="system-badge" data-method="${{id}}">가나</li></ul>`
                  + '<p>가상 문장 <span class="term-wrap"><button type="button" class="term">가상 용어</button></span></p>';
                host.append(wrap);
                const c = css(wrap), badge = css(wrap.querySelector('.system-badge'));
                const r = {{id, tint: c.backgroundColor,
                  body: contrast(css(wrap.querySelector('p')).color, c.backgroundColor),
                  term: contrast(css(wrap.querySelector('.term')).color, c.backgroundColor),
                  badge: contrast(badge.color, badge.backgroundColor), badgeEdge: contrast(badge.borderTopColor, badge.backgroundColor),
                  barTint: contrast(c.borderLeftColor, c.backgroundColor), barPage: contrast(c.borderLeftColor, behind)}};
                wrap.remove();
                return r;
              }});
            }}""", list(PERSPECTIVES))
            for f in facts:
                assert min(f["body"], f["term"], f["badge"]) >= 4.5, (scheme, width, f)
                assert min(f["badgeEdge"], f["barTint"], f["barPage"]) >= 3, (scheme, width, f)
                rows.append({"scheme": scheme, "width": width, **{k: (round(v, 2) if isinstance(v, float) else v)
                                                                   for k, v in f.items()}})
            assert len({f["tint"] for f in facts}) == len(facts), (scheme, width, facts)
    (output / "palette-contrast.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 390, "height": 844})
    passed.append("all 5 system palettes keep body/badge/term link >= 4.5 and bar/badge edge >= 3 on their tint "
                  "in light and dark at 320/390px")


def check_cross_anchor(page, output, passed):
    """Measure the five badges in the live cross summary and the introduction."""
    fold = page.locator("#reading-lead .cross-summary-fold")
    toggle = fold.locator("summary")
    expect(toggle).to_have_text("다섯 체계 교차 요약 보기")
    expect(fold).not_to_have_attribute("open", "")
    expect(fold.locator(".cross-anchor:visible")).to_have_count(0)
    assert toggle.bounding_box()["height"] >= 44
    toggle.press("Enter")
    expect(fold.locator(".cross-anchor:visible")).to_have_count(2)
    expect(fold.locator(".lead-boundary + .cross-anchor .cross-kicker")).to_have_text("출생 차트 기준 보조 시선")
    expect(page.locator("#reading-lead .cross-anchor .system-badge")).to_have_count(5)
    expect(page.locator("#chapter-intro")).to_be_visible()
    page.evaluate("document.fonts.ready.then(() => true)")
    for scheme in ("light", "dark"):
        page.emulate_media(color_scheme=scheme)
        for width in (320, 390):
            page.set_viewport_size({"width": width, "height": 844})
            page.locator("#reading-lead").scroll_into_view_if_needed()
            page.wait_for_timeout(150)
            facts = page.evaluate("""() => {
              const css = getComputedStyle;
              const lead = document.getElementById('reading-lead');
              const fold = lead.querySelector('.cross-summary-fold');
              const anchor = fold.querySelector('.cross-anchor');
              const rows = [...fold.querySelectorAll('.cross-anchor'), ...document.querySelectorAll('#chapter-intro .system-block[data-system=cross]')]
                .map(block => {
                  const row = block.querySelector('.system-badges');
                  const bounds = block.getBoundingClientRect(), box = row.getBoundingClientRect();
                  const badges = [...row.children].map(n => {
                    const r = n.getBoundingClientRect();
                    return {text: n.textContent, name: n.getAttribute('aria-label'), title: n.title,
                            top: r.top, left: r.left, right: r.right};
                  });
                  return {left: Math.max(bounds.left, box.left), right: Math.min(bounds.right, box.right),
                          overflow: row.scrollWidth - row.clientWidth, badges};
                });
              const a = css(lead), own = css(anchor), text = css(anchor.querySelector('.cross-summary'));
              // One card, one bar: nothing inside the hero draws its own left bar, frame or shadow.
              // (Badges keep their 1px outline on every side; a bar is any left edge thicker than that.)
              const innerBars = [...lead.querySelectorAll('*')].filter(n => parseFloat(css(n).borderLeftWidth) > 1)
                .map(n => n.className || n.tagName);
              const lenses = [...document.querySelectorAll('#integrated-chapters .system-block:not(.chapter-summary)')];
              const kicker = anchor.querySelector(':scope > .cross-kicker');
              return {
                order: [...lead.children].map(el => el.className),
                kicker: kicker ? kicker.textContent : null,
                kickerFirst: anchor.firstElementChild === kicker,
                rows,
                shadow: a.boxShadow, radius: parseFloat(a.borderTopLeftRadius),
                frame: parseFloat(a.borderTopWidth), bar: parseFloat(a.borderLeftWidth), surface: a.backgroundColor,
                innerBars, ownShadow: own.boxShadow, ownFrame: parseFloat(own.borderTopWidth),
                ownSurface: own.backgroundColor, ownBottom: parseFloat(own.borderBottomWidth),
                divider: parseFloat(css(fold).borderTopWidth),
                size: parseFloat(text.fontSize), weight: Number(text.fontWeight),
                lensSize: Math.max(...lenses.map(b => parseFloat(css(b.querySelector(':scope > p')).fontSize))),
                lensWeight: Math.max(...lenses.map(b => Number(css(b.querySelector(':scope > p')).fontWeight))),
                lensShadow: lenses.map(b => css(b).boxShadow).filter(v => v !== 'none'),
                lensTints: lenses.map(b => css(b).backgroundColor),
                documentWidth: document.documentElement.scrollWidth,
              };
            }""")
            label = (scheme, width)
            assert facts["documentWidth"] == width, (label, facts)
            assert facts["order"] == ["lead-kicker", "lead-conclusion", "lead-personal-fact", "lead-analogy",
                                      "cross-summary-fold"]
            expect(fold.locator(".lead-boundary dt")).to_have_text(["입력", "계산", "해석"])
            expect(fold.locator(".lead-boundary")).to_be_visible()
            assert facts["kicker"] == "교차 요약" and facts["kickerFirst"], (label, facts)
            assert len(facts["rows"]) >= 3, (label, facts)
            for index, row in enumerate(facts["rows"]):
                badges = row["badges"]
                systems = SYSTEM_ORDER[:3] if index == 0 else SYSTEM_ORDER[3:] if index == 1 else SYSTEM_ORDER
                assert [b["text"] for b in badges] == [SYSTEM_LABELS[s] for s in systems], (label, badges)
                assert [(b["name"], b["title"]) for b in badges] == [(SYSTEM_NAMES[s],) * 2 for s in systems], (label, badges)
                tops = [b["top"] for b in badges]
                assert max(tops) - min(tops) <= 2, (label, row)
                assert all(row["left"] <= b["left"] < b["right"] <= row["right"] for b in badges), (label, row)
                assert row["overflow"] == 0, (label, row)
            # Stronger than any lens paragraph: elevated, framed, larger and heavier text, its own surface.
            assert facts["shadow"] != "none" and not facts["lensShadow"], (label, facts)
            assert facts["radius"] >= 8 and facts["frame"] >= 1 and facts["bar"] >= 4, (label, facts)
            assert facts["size"] > facts["lensSize"] and facts["weight"] > facts["lensWeight"], (label, facts)
            assert facts["surface"] not in facts["lensTints"], (label, facts)
            assert facts["innerBars"] == [] and facts["ownShadow"] == "none" and facts["ownFrame"] == 0, (label, facts)
            assert facts["ownSurface"] == "rgba(0, 0, 0, 0)" and facts["divider"] == 1 and facts["ownBottom"] == 0, (label, facts)
            if width == 320:
                page.locator("#reading-lead").screenshot(path=str(output / f"{width}-{scheme}-cross-anchor.png"),
                                                         animations="disabled")
    toggle.press("Enter")
    expect(fold.locator(".cross-anchor:visible")).to_have_count(0)
    page.emulate_media(color_scheme="light")
    page.set_viewport_size({"width": 390, "height": 844})
    passed.append("three main and two supporting badges fit their own rows in the summary and five in chapter "
                  "paragraphs at 320/390px in light and dark, with full accessible names and zero overflow")


def check_cross_pole_text(summary, actual):
    text = actual["cross_summary"]
    assert summary.text_content() == text
    expected = [{"text": text[item["start"]:item["end"]], "method": SYSTEM_PALETTE[item["system"]]}
                for item in actual["cross_summary_block"]["highlights"]]
    spans = summary.locator(":scope > .cross-pole")
    assert spans.evaluate_all("nodes => nodes.map(n => ({text: n.textContent, method: n.dataset.method}))") == expected
    return expected


def check_cross_pole_styles(page, output, actual):
    lead = page.locator("#reading-lead")
    fold = lead.locator(".cross-summary-fold")
    fold.locator("summary").click()
    summary = fold.locator(".cross-summary")
    expect(summary).to_be_visible()
    expected = check_cross_pole_text(summary, actual)
    supporting = actual["supporting_summary_block"]
    expected += check_cross_pole_text(fold.locator(".supporting-summary"), {
        "cross_summary": supporting["text"], "cross_summary_block": supporting,
    })
    assert {item["method"] for item in expected} == set(PERSPECTIVES)
    assert [item["text"] for item in expected if item["method"] == "ziwei"] == ["‘꾸준함’", "‘새 시도’"]
    assert summary.locator('[data-method="ziwei"]').first.evaluate(
        "el => el.nextSibling.nodeType === Node.TEXT_NODE && el.nextSibling.textContent === '과 '")
    rows = []
    for scheme, surface in (("light", "rgb(255, 253, 247)"), ("dark", "rgb(32, 47, 41)")):
        page.emulate_media(color_scheme=scheme)
        for width in (320, 390):
            page.set_viewport_size({"width": width, "height": 844})
            page.evaluate("document.fonts.ready.then(() => true)")
            facts = summary.evaluate(f"""summary => {{
              const contrast = {CONTRAST}, css = getComputedStyle;
              const card = css(summary.closest('#reading-lead')).backgroundColor;
              const fold = summary.closest('details');
              return {{
                card, lineHeight: parseFloat(css(summary).lineHeight) / parseFloat(css(summary).fontSize),
                overflow: document.documentElement.scrollWidth > innerWidth || summary.scrollWidth > summary.clientWidth,
                spans: [...fold.querySelectorAll('.cross-pole')].map(span => {{
                  const s = css(span), box = span.getBoundingClientRect();
                  const bounds = span.parentElement.getBoundingClientRect();
                  return {{
                    method: span.dataset.method,
                    text_bg: contrast(s.color, s.backgroundColor),
                    underline_bg: contrast(s.borderBottomColor, s.backgroundColor),
                    underline_card: contrast(s.borderBottomColor, card),
                    layout: s.display === 'inline' && s.whiteSpace === 'nowrap' && s.fontWeight === '760'
                      && s.borderBottomWidth === '2px' && parseFloat(s.borderLeftWidth) <= 1
                      && span.getClientRects().length === 1 && box.left >= bounds.left && box.right <= bounds.right,
                  }};
                }}),
              }};
            }}""")
            label = (scheme, width)
            assert facts["card"] == surface and abs(facts["lineHeight"] - 1.6) < .01, (label, facts)
            assert not facts["overflow"], (label, facts)
            assert len(facts["spans"]) == len(expected), (label, facts)
            for span in facts["spans"]:
                assert span["layout"] and span["text_bg"] >= 4.5, (label, span)
                assert span["underline_bg"] >= 3 and span["underline_card"] >= 3, (label, span)
                rows.append({"scheme": scheme, "width": width, **span})
            if width == 390:
                # Give the whole card room above the fixed dock in the cropped capture.
                page.set_viewport_size({"width": width, "height": int(lead.bounding_box()["height"]) + 160})
                lead.screenshot(path=str(output / f"390-{scheme}-cross-poles-tie.png"), animations="disabled")
                page.set_viewport_size({"width": width, "height": 844})
    page.emulate_media(color_scheme="light", forced_colors="active")
    assert fold.locator(".cross-pole").evaluate_all("""nodes => nodes.every(span => {
      const style = getComputedStyle(span);
      return style.borderBottomColor === style.color && style.borderBottomWidth === '2px';
    })""")
    page.emulate_media(forced_colors="none")
    fold.locator("summary").click()
    minima = {key: round(min(row[key] for row in rows), 3)
              for key in ("text_bg", "underline_bg", "underline_card")}
    (output / "cross-pole-contrast.json").write_text(
        json.dumps({"minima": minima, "spans": rows}, indent=2) + "\n", encoding="utf-8")
    return minima


def check_cross_pole_fallback(page, actual):
    block = actual["cross_summary_block"]
    first, second, *rest = block["highlights"]
    for invalid in (
        None, [], {}, [None], [{**first, "system": "cross"}], [{**first, "start": -1}],
        [{**first, "end": len(block["text"]) + 1}], [{**first, "start": 0.5}],
        [{**first, "end": first["start"]}], [first, {**second, "start": first["end"] - 1}],
        [second, first, *rest],
    ):
        fixture = {**actual, "cross_summary_block": {**block, "highlights": invalid}}
        if invalid is None:
            del fixture["cross_summary_block"]["highlights"]
        page.evaluate("result => HarujidoReadingFlow.attach(result)", fixture)
        summary = page.locator("#reading-lead .cross-summary")
        assert summary.text_content() == actual["cross_summary"]
        expect(summary.locator("*")).to_have_count(0)

    # The client must count the same characters as Python before slicing.
    prefix = "🙂 "
    text = prefix + actual["cross_summary"]
    shifted = [{**item, "start": item["start"] + len(prefix), "end": item["end"] + len(prefix)}
               for item in block["highlights"]]
    fixture = {**actual, "cross_summary": text, "cross_summary_block": {**block, "text": text, "highlights": shifted}}
    page.evaluate("result => HarujidoReadingFlow.attach(result)", fixture)
    check_cross_pole_text(page.locator("#reading-lead .cross-summary"), fixture)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8884")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    origin = urlparse(args.url)
    assert origin.hostname in {"localhost", "127.0.0.1"}, "Temporary loopback preview only"
    args.output.mkdir(parents=True, exist_ok=True)
    errors, external, events, passed = [], [], [], []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
        context.add_init_script("""
          window.reportInk = [];
          const fill = CanvasRenderingContext2D.prototype.fillText;
          CanvasRenderingContext2D.prototype.fillText = function(text, x, y, ...rest) {
            if (this.font.startsWith('38px ') && y >= 228 && y <= 1146) window.reportInk.push(String(text));
            return fill.call(this, text, x, y, ...rest);
          };
        """)
        def only_local(route):
            target = urlparse(route.request.url)
            if target.netloc != origin.netloc:
                external.append(target.netloc); route.abort(); return
            if target.path == "/api/events":
                events.append(route.request.post_data_json)
            route.continue_()
        context.route("**/*", only_local)
        page = context.new_page(); page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(args.url)
        assert page.evaluate("fetch('/healthz').then(r=>r.json()).then(r=>r.version)") == "local-preview"
        expect(page.locator("#empty-state")).to_be_visible()
        assert page.locator("body").get_attribute("data-integrated-enabled") == "true", "Enable the preview's report flag explicitly"
        assert page.locator("body").get_attribute("data-birth-location-enabled") == "true", "Enable the preview's location flag explicitly"

        def register(unknown=False, gender="female", birth_date="1996-04-18"):
            open_birth_form(page)
            page.locator("#display-name").fill("가상<나>")
            page.locator("#birth-date").fill(birth_date)
            page.locator("#gender").select_option(gender)
            if not unknown:
                page.locator("#unknown-time").uncheck(); page.locator("#birth-time").fill("09:30")
                page.locator("#city-preset").select_option("서울")
            page.locator("#save-button").click()
            expect(page.locator("#integrated-result")).to_be_visible(timeout=30000)

        def remove():
            open_delete_dialog(page); page.locator("#confirm-delete").click()
            expect(page.locator("#empty-state")).to_be_visible(timeout=15000)
            expect(page.locator("#delete-dialog")).to_be_hidden()

        register()
        expect(page.locator('.tabs > button').first).to_have_attribute("data-view", "integrated")
        expect(page.locator('.tabs > button').first).to_have_attribute("aria-pressed", "true")
        expect(page.locator("#integrated-result")).to_be_visible(timeout=30000)
        expect(page.locator("#chart-section")).to_be_hidden()
        disclosures = page.locator("#integrated-result details:not(.cross-summary-fold)")
        assert disclosures.evaluate_all("""nodes => nodes.every(d => !d.open && !d.dataset.hydrated
          && d.childNodes.length === 1 && d.firstChild.matches('summary'))""")
        expect(page.locator(".chapter-evidence-fold")).to_have_count(4)
        actual = page.evaluate("fetch('/api/readings/integrated').then(r=>r.json())")
        assert actual["computed"] and actual["scope"] == "natal"
        assert tuple(m["method"] for m in actual["methods"]) == PERSPECTIVES
        assert all(m["used_in_reading"] and m["status"] == "ready" for m in actual["methods"]), actual["methods"]
        expect(page.locator("#integrated-failures")).to_be_hidden()
        expect(page.locator("#reading-lead .cross-summary")).to_have_text(actual["cross_summary"])
        check_cross_pole_text(page.locator("#reading-lead .cross-summary"), actual)
        expect(page.locator("#reading-lead > *").first).to_have_class("lead-kicker")
        assert page.locator("#reading-lead").evaluate("""el =>
            ['#integrated-methods-section', '#integrated-chapters'].every(selector =>
              el.compareDocumentPosition(document.querySelector(selector)) & Node.DOCUMENT_POSITION_FOLLOWING)""")
        assert page.locator("#reading-lead > p").first.text_content() == actual["lead"]["conclusion"]
        # The reading comes first: TOC, chapters, pager and glossary all precede the
        # folded "풀이에 사용한 체계" block, which stays closed until asked for.
        assert page.locator("#integrated-methods-section").evaluate("""el =>
            ['#reading-toc', '#integrated-chapters', '#chapter-pager', '#reading-glossary'].every(selector =>
              el.compareDocumentPosition(document.querySelector(selector)) & Node.DOCUMENT_POSITION_PRECEDING)
            && !el.open""")
        expect(page.locator("#integrated-methods")).to_have_count(0)
        invite = page.locator("#reading-lead + #invite-controls")
        toc = page.locator("#time-frame + #reading-toc")
        expect(invite).to_be_visible()
        expect(toc).to_be_visible()
        frame_box, toc_box = page.locator("#time-frame").bounding_box(), toc.bounding_box()
        assert 0 <= toc_box["y"] - (frame_box["y"] + frame_box["height"]) < 120, (frame_box, toc_box)
        passed.append("one-line summary leads, then the invite, timing card, and TOC")
        for private in ("가상<나>", "1996-04-18", "09:30"):
            assert private not in actual["text"]
        check_cross_anchor(page, args.output, passed)
        # Chapters read one at a time: turn from 01 to 02 with the pager, which names it.
        expect(page.locator("#chapter-next")).to_contain_text("다음 장 · 02")
        page.locator("#chapter-next").click()
        expect(page.locator("#chapter-temperament")).to_be_visible()
        check_toc_styles(page, args.output, passed)
        page.locator("#integrated-methods-section > summary").press("Enter")
        expect(page.locator("#integrated-methods")).to_be_visible()
        expect(page.locator('.integrated-method[data-state="ready"]')).to_have_count(5)
        # Populate the nested and fallback rows before testing every system color.
        for panel in page.locator("details.integrated-method, .theme-evidence, #integrated-facts").all():
            expect(panel.locator(":scope > *")).to_have_count(1)
            panel.evaluate("el => el.open = true")
            expect(panel).to_have_attribute("data-hydrated", "1")
            panel.evaluate("el => el.open = false")
        check_perspective_colors(page, args.output, actual, passed)
        check_body_system_colors(page, args.output, actual, passed)
        check_basis_footnotes(page, args.output, actual, passed)
        check_system_palettes_in_body(page, args.output, passed)
        panels = page.locator("#integrated-methods")
        facts = {fact["id"]: fact for fact in actual["evidence"]}
        assert panels.locator("details[open]").count() == 0
        for method in actual["methods"]:
            panel = panels.locator(f'.integrated-method[data-method="{method["method"]}"]')
            toggle = panel.locator("summary")
            if not method["used_in_reading"]:
                expect(toggle).to_have_count(0)
                expect(panel).to_contain_text(method["reason"])
                continue
            toggle.focus()
            toggle.press("Enter")
            expect(panels.locator("details[open]")).to_have_count(1)
            expect(panel.locator(".method-takeaway")).to_have_text(method["takeaway"])
            reading = panel.locator(".method-reading")
            expect(reading).to_be_visible()
            names = [theme["title"] for theme in actual["themes"]
                     if any(c["method"] == method["method"] for c in theme["claims"])]
            expect(reading.locator(".method-theme h5")).to_have_text(names)
            claims = [claim for theme in actual["themes"] for claim in theme["claims"]
                      if claim["method"] == method["method"]]
            for claim in claims:
                row = reading.locator(".method-claim").filter(has_text=claim["text"])
                for fact_id in claim["evidence_ids"]:
                    fact = facts[fact_id]
                    expect(row.filter(has_text=fact["label"]).filter(has_text=fact["value"]).first).to_be_visible()
            if method["method"] == "bazi":
                page.set_viewport_size({"width": 320, "height": 640})
                panel.evaluate("el => window.scrollBy({top: el.getBoundingClientRect().top - 16, behavior:'instant'})")
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
                page.screenshot(path=args.output / "small-phone-method.png", animations="disabled")
        panels.locator("details[open] > summary").click()
        expect(panels.locator("details[open]")).to_have_count(0)
        passed.append("keyboard selection opens one method with its own takeaway and linked calculation values")
        why = page.locator("#chapter-temperament .chapter-why")
        why_style = why.locator("summary").evaluate("""el => {
            const s = getComputedStyle(el), before = getComputedStyle(el, '::before');
            return {
                cursor: s.cursor, content: before.content,
                width: parseFloat(before.borderLeftWidth), transform: before.transform,
            };
        }""")
        assert why_style["cursor"] == "pointer" and why_style["content"] != "none" and why_style["width"] >= 6, why_style
        glossary_style = page.locator("#reading-glossary > summary").evaluate("""el => {
            const s = getComputedStyle(el), after = getComputedStyle(el, '::after');
            return {
                cursor: s.cursor, content: after.content,
                borderBottom: parseFloat(after.borderBottomWidth),
            };
        }""")
        assert glossary_style["cursor"] == "pointer" and glossary_style["content"] != "none" and glossary_style["borderBottom"] >= 1.5, glossary_style
        why.locator("summary").click()
        expect(why).to_have_attribute("open", "")
        expect(why.locator("ul").first).to_be_visible()
        assert why.locator("li").count() >= 5
        passed.append("real integrated API shows five ready systems and their sourced natal themes")

        for width, height, name in ((320, 640, "small-phone"), (390, 844, "mobile"), (1280, 900, "desktop")):
            page.set_viewport_size({"width":width, "height":height})
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            tab = '#bottom-menu [data-dest="integrated"]' if width <= 720 else '[data-view="integrated"]'
            assert page.locator(tab).bounding_box()["height"] >= 44 - .01
            page.screenshot(path=str(args.output / f"{name}-integrated.png"), animations="disabled", full_page=True)
        page.set_viewport_size({"width":390, "height":844})
        passed.append("320px, mobile and desktop layouts fit without horizontal overflow and keep 44px tabs")

        page.evaluate("window.reportInk = []")
        page.locator("#open-integrated-share").click()
        expect(page.locator("#download-integrated-share")).to_be_enabled(timeout=60000)
        drawn = "".join(page.evaluate("window.reportInk"))
        assert drawn == actual["text"].replace("\n", ""), "Canvas body must preserve every original character"
        count = int(page.locator("#integrated-page-number").inner_text().split("/")[1])
        assert count > 1, "The full report must paginate instead of shrinking or truncating"
        with page.expect_download() as pending:
            page.locator("#download-integrated-share").click()
        path = args.output / "integrated-page-01.png"; pending.value.save_as(path)
        raw = path.read_bytes()
        assert raw[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", raw[16:24]) == (1080, 1350)
        assert len(raw) > 20000
        page.locator("#integrated-page-next").click()
        expect(page.locator("#integrated-page-number")).to_have_text(f"2 / {count}")
        expect(page.locator("#integrated-page-prev")).to_be_enabled()
        page.screenshot(path=str(args.output / "mobile-integrated-share.png"), animations="disabled")
        page.locator("#close-integrated-share").click()
        # Sharing must work even when the reader never opened the plain text.
        expect(page.locator("#integrated-text")).to_have_count(0)
        page.locator("#integrated-original summary").click()
        expect(page.locator("#integrated-text")).to_be_visible()
        assert page.locator("#integrated-text").text_content() == actual["text"]
        page.locator("#integrated-original summary").click()
        passed.append("1080x1350 paginated PNG preserves every report character and page navigation/download work")
        check_visible_report_text(page, actual)
        passed.append("all chapters and disclosures retain the Korean calculation basis without visible slash IDs")

        boundary_text = "\n  공백과 줄바꿈 보존\r\n\n" + "긴단어己丑🙂가" * 90 + "\n\n끝  \n"
        pagination = page.evaluate("""async text => {
          window.reportInk = [];
          const pages = await HarujidoIntegratedCard.render(text);
          return {source:pages.map(page=>page.text).join(''), ink:window.reportInk.join(''),
                  count:pages.length, sizes:pages.map(page=>page.blob.size)};
        }""", boundary_text)
        assert pagination["source"] == boundary_text
        assert pagination["ink"] == boundary_text.replace("\r", "").replace("\n", "")
        assert pagination["count"] > 1 and min(pagination["sizes"]) > 5000
        passed.append("PNG pagination preserves leading/trailing spaces, blank lines, CRLF, long words and Unicode graphemes")

        # New fields remain explicit, numeric and independent of the selected timezone.
        open_birth_form(page)
        page.locator("#city-preset").select_option("custom")
        page.locator("#birthplace-text").fill("가상 도시")
        page.locator("#birth-latitude").fill("37.5665")
        page.locator("#birth-longitude").fill("")
        page.locator("#save-button").click()
        expect(page.locator("#form-error")).to_contain_text("위도와 경도를 함께")
        page.locator("#birth-longitude").fill("126.978")
        # Switch to a two-way tie with different evidence.
        page.locator("#display-name").fill("새독자")
        page.locator("#birth-date").fill("1990-05-17")
        page.locator("#birth-time").fill("12:30")
        page.locator("#gender").select_option("male")
        page.locator("#save-button").click(); expect(page.locator("#integrated-result")).to_be_visible(timeout=30000)
        saved = page.evaluate("fetch('/api/session').then(r=>r.json()).then(r=>r.profile)")
        expect(page.locator("#reading-lead")).to_contain_text("새독자")
        assert "가상<나>" not in page.locator("#integrated-result").text_content()
        expect(page.locator("#integrated-result [data-hydrated]")).to_have_count(0)
        replacement = page.evaluate("fetch('/api/readings/integrated').then(r=>r.json())")
        chapter = replacement["chapters"][1]
        options = chapter["paragraph_blocks"][0]["tie_options"]
        assert len(options) == 2
        page.locator('#reading-toc a[data-chapter="temperament"]').click()
        page.set_viewport_size({"width": 320, "height": 844})
        fold = page.locator("#chapter-temperament .chapter-evidence-fold")
        expect(fold.locator(".chapter-tie-check")).to_have_count(0)
        fold.locator("summary").press("Enter")
        for scheme in ("light", "dark"):
            page.emulate_media(color_scheme=scheme)
            page.evaluate("document.fonts.ready")
            check_tie_layout(fold, options, args.output, scheme, chapter["id"], 320)
        expect(fold.locator(".chapter-basis-foot")).to_be_visible()
        expect(fold.locator(".chapter-basis")).to_have_text("원국 근거 " + chapter["basis"], use_inner_text=True)
        page.emulate_media(color_scheme="light")
        passed.append("replacement clears hydrated panels and shows both behavioral checks at 320px in both themes")
        assert saved["latitude"] == 37.5665 and saved["longitude"] == 126.978
        assert saved["birthplace_text"] == "가상 도시" and saved["timezone"] == "Asia/Seoul"
        page.reload(); expect(page.locator("#integrated-result")).to_be_visible(timeout=30000)
        expect(page.locator("#city-preset")).to_have_value("custom")
        expect(page.locator("#birth-latitude")).to_have_value("37.5665")
        passed.append("optional coordinates require both values, serialize as numbers and round-trip with city/timezone")

        # Partial data and text containing markup must render as text, never HTML.
        fixture = copy.deepcopy(actual)
        fixture["cross_summary_block"]["systems"].reverse()
        fixture["glossary"] = fixture["glossary"][:3]
        fixture["summary"] = ["가상 <img src=x onerror=alert(1)> 성찰 문장"]
        fixture["chapters"][0]["why"]["rules"] = ["foo/bar"]
        fixture["chapters"][1]["paragraphs"] = ["가상 <img src=x onerror=alert(1)> 성찰 문장"]
        fixture["limitations"].append("추가 안내")
        # Previous schema-v1 reports did not carry a method takeaway.
        for method in fixture["methods"]:
            method.pop("takeaway", None)
        fixture["methods"][3].update(status="unavailable", used_in_reading=False, reason="가상 천체력 미설치")
        page.route("**/api/readings/integrated", lambda route: route.fulfill(response=route.fetch(), json=fixture))
        page.reload(wait_until="domcontentloaded"); expect(page.locator("#integrated-result")).to_be_visible()
        expect(page.locator("#chapter-temperament")).to_contain_text("<img src=x")
        expect(page.locator("#chapter-intro .chapter-why")).to_have_count(0)
        expect(page.locator("#integrated-limits-section")).to_be_visible()
        expect(page.locator("#integrated-limitations li")).to_have_text(["추가 안내"])
        assert page.locator(".cross-anchor .system-badge").all_text_contents() == list(SYSTEM_LABELS.values())
        expect(page.locator("#reading-glossary > summary")).to_have_text("자주 나오는 말 3가지")
        # Paragraphs that no longer match their server tags fall back to plain, untinted text.
        assert page.locator("#chapter-temperament .chapter-body > p").filter(has_text="<img src=x").count() == 1
        assert page.locator("#chapter-temperament .chapter-body > .system-block > p").filter(has_text="<img src=x").count() == 0
        assert page.locator("#integrated-result img").count() == 0
        method = page.locator('details.integrated-method[data-method="bazi"]')
        expect(page.locator("#integrated-methods-section")).not_to_have_attribute("open", "")
        page.locator("#integrated-methods-section > summary").click()
        expect(page.locator(".integrated-method").nth(3)).to_contain_text("풀이에서 제외")
        method.locator("summary").click()
        expect(method.locator(".method-reading")).to_be_visible()
        expect(method.locator(".method-takeaway")).to_have_count(0)
        page.unroute("**/api/readings/integrated")
        passed.append("partial system availability remains explicit and all interpretation text is escaped")

        # When chapters are unavailable the list view must still carry the two natal readings.
        legacy = {**actual, "chapters": []}
        page.route("**/api/readings/integrated", lambda route: route.fulfill(response=route.fetch(), json=legacy))
        page.reload(wait_until="domcontentloaded")
        expect(page.locator("#integrated-themes > h4")).to_have_text("출생 차트 기준 보조 시선")
        expect(page.locator("#integrated-themes > p:last-child")).to_have_text(actual["supporting_summary_block"]["text"])
        expect(page.locator("#integrated-themes")).to_be_visible()
        page.unroute("**/api/readings/integrated")
        passed.append("list fallback keeps supporting readings below the themes")

        page.route("**/api/readings/integrated", lambda route: route.fulfill(status=503, json={"ok":False, "computed":False, "text":"계산 근거가 없습니다."}))
        page.reload(wait_until="domcontentloaded")
        expect(page.locator("#reading-error")).to_contain_text("계산 근거가 없습니다")
        expect(page.locator("#integrated-result")).to_be_hidden()
        expect(page.locator("#integrated-text, #integrated-result [data-hydrated], #integrated-methods")).to_have_count(0)
        page.unroute("**/api/readings/integrated")
        passed.append("failed integrated response clears the previous report and share state")

        mismatch = {**fixture, "schema_version":2}
        page.route("**/api/readings/integrated", lambda route: route.fulfill(response=route.fetch(), json=mismatch))
        page.reload(wait_until="domcontentloaded")
        expect(page.locator("#reading-error")).to_contain_text("리포트 형식을 확인하지 못했습니다")
        open_reading_view(page, "today"); expect(page.locator("#daily-result")).to_be_visible(timeout=20000)
        page.unroute("**/api/readings/integrated")
        passed.append("unsupported report version fails safely while existing daily readings remain usable")

        wrong_source = copy.deepcopy(actual)
        fact = wrong_source["evidence"][0]
        fact["method"] = "western" if fact["method"] == "bazi" else "bazi"
        for broken in (
            [],
            {**actual, "methods":[None] * 5},
            {**actual, "methods":actual["methods"][:-1]},
            {**actual, "methods":[*actual["methods"][:-1], actual["methods"][0]]},
            {**actual, "methods":[{**actual["methods"][0], "takeaway":{}}, *actual["methods"][1:]]},
            {**actual, "evidence":[None]},
            {**actual, "themes":[None]},
            {**actual, "themes":[{**actual["themes"][0], "claims":[None]}]},
            {**actual, "themes":[{**actual["themes"][0], "agreements":[None]}]},
            {**actual, "limitations":[{"private":"synthetic-internal-value"}]},
            wrong_source,
        ):
            page.route("**/api/readings/integrated", lambda route: route.fulfill(response=route.fetch(), json=broken))
            # Start with an empty browser cache to exercise the fixture.
            page.evaluate("history.replaceState(history.state, '', '#view-integrated')")
            page.reload(wait_until="domcontentloaded")
            expect(page.locator("#reading-error")).to_contain_text("리포트 형식을 확인하지 못했습니다")
            expect(page.locator("#integrated-result")).to_be_hidden()
            assert "synthetic-internal-value" not in page.locator("body").inner_text()
            page.unroute("**/api/readings/integrated")
        passed.append("malformed nested methods, themes, claims, evidence and limits fail before rendering or exporting")

        page.reload(wait_until="domcontentloaded"); expect(page.locator("#integrated-result")).to_be_visible(timeout=30000)
        page.evaluate("""() => {
          window.originalToBlob = HTMLCanvasElement.prototype.toBlob;
          HTMLCanvasElement.prototype.toBlob = function(callback) { callback(null); };
        }""")
        page.locator("#open-integrated-share").click()
        expect(page.locator("#integrated-share-status")).to_contain_text("이미지를 만들지 못했습니다")
        expect(page.locator("#download-integrated-share")).to_be_disabled()
        expect(page.locator("#integrated-share-canvas")).to_be_hidden()
        page.locator("#close-integrated-share").click()
        page.evaluate("() => { HTMLCanvasElement.prototype.toBlob = window.originalToBlob; }")
        passed.append("PNG encoder failure preserves readable text and provides no stale download")

        held = []
        page.route("**/api/readings/integrated", lambda route: held.append(route))
        page.reload(wait_until="domcontentloaded")
        expect(page.locator("#loading")).to_be_visible()
        page.wait_for_function("() => document.getElementById('loading').hidden === false")
        remove(); assert held
        held[0].fulfill(json=actual)
        page.unroute("**/api/readings/integrated")
        expect(page.locator("#integrated-result")).to_be_hidden()
        expect(page.locator("#integrated-text, #integrated-result [data-hydrated], #integrated-methods")).to_have_count(0)
        expect(page.locator("#birthplace-text")).to_have_value("")
        passed.append("late integrated response cannot restore a deleted profile, result or location")

        register(gender="unknown")
        expect(page.locator("#integrated-failures")).to_be_hidden()
        expect(page.locator("#reading-lead")).to_contain_text("전통 계산에 쓸 성별이 지정되지 않아 제외했어요.")
        remove()
        passed.append("unspecified gender explains the Ziwei exclusion without a calculation failure notice")

        register(unknown=True)
        open_reading_view(page, "integrated"); expect(page.locator("#integrated-result")).to_be_visible(timeout=30000)
        expect(page.locator("#integrated-failures")).to_be_hidden()
        expect(page.locator("#reading-lead")).to_contain_text("출생시각을 몰라서 시간에 따라 달라지는 계산은 제외했어요.")
        page.locator("#integrated-methods-section > summary").click()
        for method in ("ziwei", "western", "vedic", "qimen"):
            expect(page.locator(f'.integrated-method[data-method="{method}"]')).to_contain_text("풀이에서 제외")
        passed.append("unknown birth time keeps available interpretations and marks time-dependent systems as excluded")
        page.evaluate("""() => {
          window.originalToBlob = HTMLCanvasElement.prototype.toBlob;
          HTMLCanvasElement.prototype.toBlob = function(callback, ...args) {
            return window.originalToBlob.call(this, blob => { window.releaseReport = () => callback(blob); }, ...args);
          };
        }""")
        page.locator("#open-integrated-share").click()
        page.wait_for_function("() => typeof window.releaseReport === 'function'")
        page.locator("#close-integrated-share").click(); remove()
        page.evaluate("() => { window.releaseReport(); HTMLCanvasElement.prototype.toBlob = window.originalToBlob; }")
        expect(page.locator("#integrated-share-dialog")).to_be_hidden()
        expect(page.locator("#download-integrated-share")).to_be_disabled()
        assert page.locator("#integrated-share-canvas").get_attribute("width") == "0"
        passed.append("late PNG encoding after close/deletion cannot restore pages or enable export")

        register(birth_date="1996-04-19")
        tied = page.evaluate("fetch('/api/readings/integrated').then(r=>r.json())")
        contrast_minima = check_cross_pole_styles(page, args.output, tied)
        passed.append("five system colors and two separate Ziwei poles preserve the exact summary at 320/390px "
                      "in light and dark, with AA contrast, intact wrapping and a forced-colors underline")
        check_cross_pole_fallback(page, tied)
        passed.append("missing or malformed cross-summary highlights fall back to plain text, and Unicode offsets stay exact")
        # Restore the app's post-render hooks after exercising the flow directly.
        page.reload(wait_until="domcontentloaded")
        expect(page.locator("#integrated-result")).to_be_visible(timeout=30000)
        remove()
        # Anonymous deep-link to #view-month syncs CTA/save/wizard labels with actual submit target.
        page.goto(args.url + "/#view-month")
        expect(page.locator("#empty-state")).to_be_visible()
        expect(page.locator(".hero .cta")).to_contain_text("내 사주로 이번 달 흐름 보기")
        expect(page.locator("#save-button")).to_contain_text("저장하고 이번 달 흐름 보기")
        expect(page.locator("#wizard-submit")).to_contain_text("이번 달 흐름 보기")
        page.goto(args.url + "/")
        expect(page.locator(".hero .cta")).to_contain_text("내 사주로 성향 보기")
        expect(page.locator("#save-button")).to_contain_text("저장하고 내 성향 보기")
        expect(page.locator("#wizard-submit")).to_contain_text("내 성향 보기")
        assert page.evaluate("localStorage.length + sessionStorage.length") == 0
        assert not errors and not external, {"errors":errors, "external":external}
        for event in events:
            assert set(event) == {"event", "view"}
        assert {"event":"reading_viewed", "view":"integrated"} in events
        passed.append("no browser persistence, external requests, JavaScript errors or personal metric labels")
        browser.close()
    result = {"passed":passed, "page_errors":errors, "external_requests":external, "cross_pole_contrast_minima":contrast_minima,
              "scope":"local Chromium; synthetic profiles and explicit response fixtures; no production or native OS sharing"}
    (args.output / "integrated-browser-result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
