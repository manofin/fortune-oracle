"""Navigate to the full birth form for scenarios that exercise its controls."""

from playwright.sync_api import expect


def open_birth_form(page):
    card = page.locator("#profile-card")
    if card.is_visible():
        return
    if page.locator("#reading-panel").is_visible():
        page.get_by_role("link", name="정보 수정").click()
    else:
        # The keyboard skip link opens the same full form as the wizard handoff.
        page.locator(".skip-input").press("Enter")
    expect(card).to_be_visible()
    expect(page.locator("#birth-date")).to_be_focused()


def open_daily_result(page):
    """Daily-specific scenarios may start on the integrated profile landing tab."""
    if page.locator('[data-view="integrated"]').count():
        page.locator('[data-view="today"]').click()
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
