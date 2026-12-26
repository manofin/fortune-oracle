"""Navigate to the full birth form for scenarios that exercise its controls."""

from playwright.sync_api import expect


def settle(page):
    """Wait for fonts and finite transitions, so colours and positions are measured at rest."""
    page.evaluate("""async () => {
        await document.fonts.ready;
        await new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done)));
        const running = () => document.getAnimations().filter(animation => animation.playState === 'running'
            && Number.isFinite(animation.effect.getComputedTiming().endTime));
        while (running().length) await Promise.allSettled(running().map(animation => animation.finished));
    }""")


def wait_for_scroll_end(page):
    """Wait until the page has kept its position for ten frames."""
    page.evaluate("""() => new Promise(done => {
      let last = scrollY, still = 0;
      const frame = () => {
        still = scrollY === last ? still + 1 : 0;
        last = scrollY;
        if (still < 10) requestAnimationFrame(frame); else done();
      };
      requestAnimationFrame(frame);
    })""")


def open_free_entry(page):
    """Follow the introduction's second button to the inline birth form."""
    page.locator('.hero-copy a[href="#free"]').click()
    expect(page.locator("#free")).to_be_in_viewport()


def open_birth_form(page):
    card = page.locator("#profile-card")
    if card.is_visible():
        return
    if page.locator("#reading-panel").is_visible():
        if page.evaluate('matchMedia("(max-width: 45rem)").matches'):
            open_more_menu(page)
            page.locator('#more-rows [data-dest="edit-profile"]').click()
        else:
            page.get_by_role("link", name="정보 수정", exact=True).click()
    else:
        # The keyboard skip link opens the same full form as the wizard handoff.
        page.locator(".skip-input").press("Enter")
    expect(card).to_be_visible()
    expect(page.locator("#birth-date")).to_be_focused()


def open_daily_result(page):
    """Daily-specific scenarios may start on the integrated profile landing tab."""
    if page.locator('[data-view="integrated"]').count():
        open_reading_view(page, "today")
    expect(page.locator("#daily-result")).to_be_visible(timeout=20000)


def open_chart_page(page, name):
    """'나의 팔자' shows one page at a time; turn to the page holding the panel under test.

    Pages: ``origin`` (원국 · 십성), ``markers`` (신살 · 귀인), ``flow`` (대운 · 세운 · 명궁).
    """
    pill = page.locator(f'#chart-section [data-chart-page="{name}"]')
    expect(pill).to_be_visible()
    if pill.get_attribute("aria-pressed") != "true":
        pill.click()
    expect(pill).to_have_attribute("aria-pressed", "true")
    expect(page.locator(f"#chart-page-{name}")).to_be_visible()


def open_more_menu(page):
    page.locator('#bottom-menu [data-dest="more"]').click()
    expect(page.locator("#extra-menu")).to_be_visible()


def open_reading_view(page, view):
    if not page.evaluate('matchMedia("(max-width: 45rem)").matches'):
        page.locator(f'.tabs [data-view="{view}"]').click()
        return
    direct = page.locator(f'#bottom-menu [data-dest="{view}"]')
    if direct.count():
        direct.click()
    else:
        open_more_menu(page)
        page.locator(f'#more-rows [data-dest="{view}"]').click()


def open_delete_dialog(page):
    if page.evaluate('matchMedia("(max-width: 45rem)").matches'):
        open_more_menu(page)
        page.locator('#more-rows [data-dest="delete-profile"]').click()
    else:
        page.locator("#delete-button").click()


def open_special_form(page, view):
    if page.evaluate('matchMedia("(max-width: 45rem)").matches') and page.locator("body").get_attribute("data-route") != view:
        open_reading_view(page, view)
    details = page.locator(f"#{view}-details")
    if details.get_attribute("open") is None:
        details.locator(":scope > summary").click()
