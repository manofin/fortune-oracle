"""Navigate to the full birth form for scenarios that exercise its controls."""

from playwright.sync_api import expect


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
