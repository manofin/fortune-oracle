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
