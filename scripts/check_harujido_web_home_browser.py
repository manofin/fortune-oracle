"""Exercise the home introduction on a temporary loopback app.

It must keep its layout and contrast from 320px up, lead to the report and to the
free form, and step aside for a reading, the full birth form or a failed connection.
"""
import argparse
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from check_harujido_web_font_budget_browser import preview
from check_harujido_web_integrated_browser import CONTRAST
from check_harujido_web_product_samples_browser import check_text_contrast
from harujido_web_browser_forms import open_birth_form, open_delete_dialog, open_free_entry, settle, wait_for_scroll_end

INTRODUCTION = ".hero-body, .landing"
CONTROLS = ".topnav a, .hero-body a, .landing a, .landing summary, .tools a, #entry-wizard button:enabled"

# Text outside the screen, text that reaches the star chart, and controls too small to press.
LAYOUT = """touch => {
  const issues = [], texts = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode, parent = node.parentElement;
    if (!node.textContent.trim() || !parent.checkVisibility() || parent.closest('.sr-only, .skip')) continue;
    const range = document.createRange(); range.selectNodeContents(node);
    for (const box of range.getClientRects()) {
      texts.push([node.textContent.trim(), box]);
      if (box.left < 0 || box.right > innerWidth + .5) issues.push(['outside', node.textContent.trim()]);
    }
  }
  if (document.documentElement.scrollWidth > innerWidth) issues.push(['page scrolls sideways']);
  for (const holder of document.querySelectorAll('.hero-sheet, .sheets')) {
    const box = holder.getBoundingClientRect();
    const radius = parseFloat(getComputedStyle(holder, '::before').width) / 2;
    const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
    for (const [text, rect] of texts) {
      const dx = Math.max(rect.left - x, 0, x - rect.right), dy = Math.max(rect.top - y, 0, y - rect.bottom);
      if (Math.hypot(dx, dy) < radius) issues.push(['on the chart', text]);
    }
  }
  if (touch) for (const el of document.querySelectorAll('.cta-row a, .offer .primary, .tools li:has(a), .faq summary, .topnav a')) {
    if (el.getBoundingClientRect().height < 43.99) issues.push(['small target', el.textContent.trim()]);
  }
  return issues;
}"""


def check_layout(page, out, width, scheme):
    label = f"{width}-{scheme}"
    expect(page.locator("body")).to_have_attribute("data-state", "empty")
    assert page.evaluate("scrollY") == 0
    for selector in (".hero-copy h1", ".hero-copy .primary", ".hero-copy .secondary"):
        expect(page.locator(selector)).to_be_in_viewport(ratio=1)
    # The other report pages load only when the reader comes near them.
    page.locator(".sheets").scroll_into_view_if_needed()
    page.wait_for_load_state("networkidle")
    sheets = page.locator(".hero-sheet img, .sheets img")
    expect(sheets).to_have_count(4)
    assert sheets.evaluate_all("images => images.every(img => img.complete && img.naturalWidth === 387)"), label
    settle(page)
    issues = page.evaluate(LAYOUT, width < 600)
    assert not issues, (label, issues)
    check_text_contrast(page)
    page.evaluate("scrollTo(0, 0)")
    page.screenshot(path=out / f"{label}.png", full_page=True, animations="disabled")


def check_control_states(page):
    """Hover and keyboard focus keep readable text and a visible outline."""
    page.locator(".faq details").evaluate_all("items => items.forEach(item => { item.open = true; })")
    controls = page.locator(CONTROLS).locator("visible=true")
    assert controls.count() >= 30, controls.count()
    for control in controls.all():
        control.scroll_into_view_if_needed()
        control.hover()
        control.focus()
        settle(page)
        seen = control.evaluate(f"""el => {{
            const contrast = {CONTRAST}, css = getComputedStyle;
            const surface = from => {{
              while (css(from).backgroundColor === 'rgba(0, 0, 0, 0)') from = from.parentElement;
              return css(from).backgroundColor;
            }};
            const label = el.textContent.trim();
            return {{label, text: label ? contrast(css(el).color, surface(el)) : null, ring: contrast(css(el).outlineColor, surface(el.parentElement)),
                     outline: parseFloat(css(el).outlineWidth), hovered: el.matches(':hover'), focused: el.matches(':focus-visible')}};
        }}""")
        assert seen["hovered"] and seen["focused"], seen
        assert (seen["text"] is None or seen["text"] >= 4.5) and seen["ring"] >= 3 and seen["outline"] >= 2, seen


def check_slow_reload(page, year, scrolls):
    """Return to the form, but leave a reader alone who scrolls before loading ends.

    Holding a font puts the end of loading, when the browser restores the old position, after
    the session answer.
    """
    held, font = [], "**/fonts/harujido-serif.woff2"
    page.route(font, lambda route: held.append(route))
    page.reload(wait_until="commit")
    expect(page.locator("body")).to_have_attribute("data-state", "empty")
    expect(year).to_be_in_viewport(ratio=1)
    assert page.evaluate("document.readyState") != "complete"
    if scrolls:
        landed = page.evaluate("scrollY")
        page.mouse.move(100, 300)
        page.mouse.wheel(0, -500)
        page.wait_for_function("landed => scrollY < landed", arg=landed)
        wait_for_scroll_end(page)
    position = page.evaluate("scrollY")
    held.pop().continue_()
    page.wait_for_load_state("load")
    page.wait_for_timeout(300)
    page.unroute(font)
    assert page.evaluate("[scrollY, history.scrollRestoration]") == [position, "auto"], scrolls


def check_visit(context, base, width):
    """First visit, full form and back, a reading, a reload, deletion and deep links."""
    page = context.new_page()
    page.goto(base)
    introduction, year = page.locator(INTRODUCTION), page.locator("#wizard-year")
    sections = introduction.count()
    assert sections == 5

    def expect_introduction(shown):
        expect(introduction.locator("visible=true")).to_have_count(sections if shown else 0)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    expect_introduction(True)
    open_free_entry(page)
    expect(year).to_be_in_viewport(ratio=1)
    if width == 390:
        expect(page.locator("#wizard-submit")).to_be_in_viewport(ratio=1)

    page.locator("#wizard-full-form").click()
    expect(page.locator("#profile-card")).to_be_in_viewport()
    expect_introduction(False)
    # A phone may reload the tab while the reader looks up the time of birth.
    for scrolls in (True, False):
        check_slow_reload(page, year, scrolls)
    page.locator("#wizard-full-form").click()
    expect_introduction(False)
    page.go_back()
    expect_introduction(True)
    expect(year).to_be_focused()
    expect(year).to_be_in_viewport(ratio=1)

    year.click()
    page.keyboard.type("19920814")
    page.locator("#wizard-submit").click()
    expect(page.locator("#reading-lead")).to_be_visible(timeout=20000)
    expect_introduction(False)
    assert page.evaluate("scrollY") == 0

    # Next time the reading opens directly and the report page in the hero is not downloaded.
    page.goto(base, wait_until="networkidle")
    expect(page.locator("#reading-lead")).to_be_visible(timeout=20000)
    expect_introduction(False)
    assert not page.evaluate("performance.getEntriesByType('resource').some(r => r.name.includes('/2027/'))")
    open_birth_form(page)
    expect_introduction(False)
    page.go_back()

    open_delete_dialog(page)
    page.locator("#confirm-delete").click()
    expect_introduction(True)
    expect(year).to_be_focused()
    expect(year).to_be_in_viewport(ratio=1)

    for address in ("/#view-month", "/#form-card", "/#start-reading"):
        page.goto("about:blank")
        page.goto(base + address)
        expect(page.locator("body")).to_have_attribute("data-state", "empty")
        expect(year).to_be_in_viewport(ratio=1)
    expect(year).to_be_focused()
    assert page.evaluate("[localStorage.length, sessionStorage.length]") == [0, 0]
    page.close()


def check_failed_connection(context, base):
    page = context.new_page()
    page.route("**/api/session", lambda route: route.fulfill(status=503, json={"ok": False}), times=1)
    page.goto(base)
    notice = page.locator("#entry-error")
    expect(notice).to_be_in_viewport(ratio=1)
    expect(page.locator(".hero-copy .primary")).to_be_in_viewport(ratio=1)
    expect(page.locator(".hero-sheet img")).to_be_visible()
    page.locator("#sources").scroll_into_view_if_needed()
    expect(notice).to_be_in_viewport(ratio=1)
    page.locator("#wizard-year").click()
    page.keyboard.type("19920814")
    page.locator("#wizard-submit").click()
    expect(page.locator("#reading-lead")).to_be_visible(timeout=20000)
    expect(notice).to_be_hidden()
    page.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    with preview() as base, preview(STARS_ENABLED=True) as stars_base, sync_playwright() as playwright:
        browser, problems = playwright.chromium.launch(), []

        def open_context(**options):
            context = browser.new_context(**options)

            def local(route):
                if route.request.url.startswith((base + "/", stars_base + "/")):
                    return route.continue_()
                problems.append(route.request.url)
                return route.abort()

            context.route("**/*", local)
            context.on("weberror", lambda error: problems.append(str(error.error)))
            return context

        for width, height, scheme in ((320, 640, "light"), (320, 640, "dark"), (390, 844, "light"), (390, 844, "dark"),
                                      (768, 1024, "light"), (1440, 900, "light"), (1440, 900, "dark")):
            with open_context(viewport={"width": width, "height": height}, color_scheme=scheme) as context:
                page = context.new_page()
                page.goto(base)
                check_layout(page, args.output, width, scheme)
                if width == 1440:
                    check_control_states(page)
                # The same page once /stars is public.
                page.goto(stars_base)
                expect(page.locator('.tools a[href="/stars"]')).to_have_count(1)
                check_layout(page, args.output, width, f"{scheme}-stars")
                if width == 1440:
                    check_control_states(page)
            print(f"PASS {width} {scheme}: layout, targets, chart and contrast")
        for width, height in ((390, 844), (1440, 900)):
            with open_context(viewport={"width": width, "height": height}, reduced_motion="reduce") as context:
                check_visit(context, base, width)
            with open_context(viewport={"width": width, "height": height}) as context:
                check_failed_connection(context, base)
            print(f"PASS {width}: form, reading, deletion, deep links and a failed connection")
        # Without JavaScript the introduction still reads and shows the report page.
        with open_context(viewport={"width": 390, "height": 844}, java_script_enabled=False) as context:
            page = context.new_page()
            page.goto(base)
            expect(page.locator(".hero-sheet img")).to_be_visible()
            open_free_entry(page)
            expect(page.locator("#entry-help")).to_be_in_viewport()
        browser.close()
        assert not problems, problems


if __name__ == "__main__":
    main()
