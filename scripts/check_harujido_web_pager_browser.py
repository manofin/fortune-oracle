"""Run with pytest. HARUJIDO_PREVIEW_PYTHON optionally selects the preview interpreter."""
import os
from pathlib import Path
import re
import signal
import subprocess
import sys

import pytest
from playwright.sync_api import expect, sync_playwright

from harujido_web_browser_forms import open_birth_form, open_delete_dialog, open_reading_view, open_special_form

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        yield playwright.chromium.launch()


@pytest.fixture(scope="module")
def preview(request):
    enabled = getattr(request, "param", True)
    env = {key: value for key, value in os.environ.items()
           if not key.startswith("HARUJIDO_") or key == "HARUJIDO_EPHEMERIS_PATH"}
    env["HARUJIDO_WEB_INTEGRATED_ENABLED"] = str(int(enabled))
    with subprocess.Popen([os.getenv("HARUJIDO_PREVIEW_PYTHON", sys.executable),
                           "web/preview.py", "--port", "0"], cwd=ROOT, env=env,
                          stdout=subprocess.PIPE, text=True) as server:
        try:
            match = re.search(r"http://127\.0\.0\.1:\d+", server.stdout.readline())
            assert match, "preview did not report a loopback URL"
            yield match.group()
        finally:
            server.send_signal(signal.SIGINT)
            server.wait(timeout=15)


def register(page):
    open_birth_form(page)
    page.locator("#birth-date").fill("1992-08-14")
    page.locator("#unknown-time").uncheck()
    page.locator("#birth-time").fill("10:30")
    page.locator("#gender").select_option("male")
    page.locator("#save-button").click()
    if page.locator('[data-view="integrated"]').count():
        expect(page.locator("#view-count")).to_have_text("1 / 4", timeout=30000)
        page.locator("#view-next").tap()
    expect(page.locator("#daily-result")).to_be_visible(timeout=30000)


@pytest.fixture
def page(browser, preview, request):
    width = getattr(request, "param", 390)
    context = browser.new_context(viewport={"width": width, "height": 844}, is_mobile=True,
                                  has_touch=True, reduced_motion="reduce")
    try:
        context.route("**/*", lambda route: route.continue_() if
                      route.request.url.startswith(preview + "/") else route.abort())
        tab = context.new_page()
        tab.goto(preview)
        expect(tab.locator("#view-pager")).to_be_hidden()
        register(tab)
        yield tab
    finally:
        context.close()


@pytest.mark.parametrize("page", [320, 390], indirect=True)
def test_mobile_buttons(page):
    expect(page.locator("#natal-summary .natal-reading-line h5").last).to_have_text("비어 있는 오행 · 보완 방향")
    for button, visible, hidden in [("next", "markers", "origin"), ("prev", "origin", "markers")]:
        page.locator("#chart-" + button).tap()
        expect(page.locator("#chart-page-" + visible)).to_be_visible()
        expect(page.locator("#chart-page-" + hidden)).to_be_hidden()
    for button, count, view in [("next", 3, "tomorrow"), ("prev", 2, "today"),
                                ("next", 3, "tomorrow"), ("next", 4, "month"),
                                ("next", 1, "integrated"), ("next", 2, "today")]:
        page.locator("#view-" + button).tap()
        expect(page.locator("#view-count")).to_have_text(f"{count} / 4", timeout=30000)
        expect(page.locator(f'[data-view="{view}"]')).to_have_attribute("aria-pressed", "true")
        if view == "month":
            expect(page.locator("#view-next")).to_have_text("← 통합 성향으로 돌아가기")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("action", ["rerender", "edit", "delete"])
def test_chart_mode_reset(page, action):
    page.locator("#chart-deck-mode").tap()
    expect(page.locator("#chart-page-markers")).to_be_visible()
    expect(page.locator("#chart-pager")).to_be_hidden()
    if action == "rerender":
        page.locator("#view-next").tap()
        expect(page.locator("#view-count")).to_have_text("3 / 4")
    elif action == "edit":
        open_birth_form(page)
        page.locator("#birth-date").fill("1995-05-25")
        page.locator("#save-button").tap()
        expect(page.locator("#profile-card")).to_be_hidden()
        open_reading_view(page, "today")
    else:
        open_delete_dialog(page)
        page.locator("#confirm-delete").tap()
        expect(page.locator("#empty-state")).to_be_visible()
        expect(page.locator("#view-pager")).to_be_hidden()
        register(page)
    expect(page.locator("#chart-count")).to_have_text("1 / 3")
    expect(page.locator("#chart-page-markers")).to_be_hidden()


@pytest.mark.parametrize("status, body", [(503, {"text": "점검 중"}), (200, {"ok": False, "text": "계산 실패"})])
def test_failed_reading(page, status, body):
    headers = {}
    if status == 200:
        # This response will be paired with the already rendered chart.
        chart = page.request.get(page.url.split("#", 1)[0].rstrip("/") + "/api/chart")
        headers = {key: value for key, value in chart.headers.items() if key.startswith("x-harujido-")}
    page.route("**/api/readings/tomorrow", lambda route: route.fulfill(status=status, json=body, headers=headers))
    page.locator("#view-next").tap()
    expect(page.locator("#reading-error")).to_have_text(body["text"])
    expect(page.locator("#view-pager")).to_be_hidden()
    open_reading_view(page, "today")
    expect(page.locator("#view-count")).to_have_text("2 / 4")


def test_delete_during_request(page):
    held = []
    page.route("**/api/readings/tomorrow", lambda route: held.append(route))
    with page.expect_request("**/api/readings/tomorrow"):
        page.locator("#view-next").tap()
    expect(page.locator("#view-pager")).to_be_hidden()
    open_delete_dialog(page)
    page.locator("#confirm-delete").tap()
    expect(page.locator("#empty-state")).to_be_visible()
    held[0].fulfill(json={"ok": False, "text": "늦은 응답"})
    expect(page.locator("#view-pager")).to_be_hidden()
    expect(page.locator("#reading-error")).to_be_hidden()


def test_back_forward(page):
    for count in (3, 4):
        page.locator("#view-next").tap()
        expect(page.locator("#view-count")).to_have_text(f"{count} / 4")
    page.go_back()
    expect(page.locator("#view-count")).to_have_text("3 / 4")
    expect(page).to_have_url(re.compile(r"#view-tomorrow$"))
    page.go_forward()
    expect(page.locator("#month-result")).to_be_visible()
    expect(page).to_have_url(re.compile(r"#view-month$"))
    page.evaluate("location.hash = 'view-integrated'")
    expect(page.locator("#integrated-result")).to_be_visible(timeout=10000)
    page.go_back()
    expect(page.locator("#month-result")).to_be_visible()
    page.go_forward()
    expect(page.locator("#integrated-result")).to_be_visible(timeout=10000)
    expect(page).to_have_url(re.compile(r"#view-integrated$"))


def test_saved_profile_direct_hashes(page):
    for view, selector in [("today", "#daily-result"), ("tomorrow", "#daily-result"),
                           ("month", "#month-result"), ("dday", "#date-submit"),
                           ("compat", "#compat-details > summary")]:
        page.evaluate("view => location.hash = view", view)
        page.reload()
        expect(page.locator(selector)).to_be_visible(timeout=30000)
        if view in ("today", "tomorrow", "month"):
            expect(page.locator(f'[data-view="{view}"]')).to_have_attribute("aria-pressed", "true")


def test_chapter_hash(page):
    page.evaluate("location.hash = 'chapter-resources'")
    expect(page.locator("#chapter-resources")).to_be_visible(timeout=10000)
    expect(page.locator("#chapter-prev")).to_be_visible()
    previous = page.locator("#chapter-prev").get_attribute("data-chapter")
    page.locator("#chapter-prev").tap()
    expect(page.locator("#chapter-resources")).to_be_hidden()
    expect(page.locator(f"#chapter-{previous}")).to_be_visible()
    expect(page).to_have_url(re.compile(rf"#chapter-{previous}$"))
    page.go_back()
    expect(page.locator("#chapter-resources")).to_be_visible()
    expect(page).to_have_url(re.compile(r"#chapter-resources$"))
    page.go_forward()
    expect(page.locator(f"#chapter-{previous}")).to_be_visible()
    expect(page).to_have_url(re.compile(rf"#chapter-{previous}$"))


def test_back_from_profile_edit_preserves_dated_reading(page):
    open_special_form(page, "dday")
    page.locator("#date-submit").tap()
    expect(page.locator("#daily-result")).to_be_visible()
    expect(page.locator("#keyword-title")).to_have_text("그날을 준비하는 키워드")
    open_birth_form(page)
    expect(page).to_have_url(re.compile(r"#form-card$"))
    page.go_back()
    expect(page.locator("#profile-card")).to_be_hidden()
    expect(page).to_have_url(re.compile(r"#view-dday$"))
    expect(page.locator("#daily-result")).to_be_visible()
    expect(page.locator("#keyword-title")).to_have_text("그날을 준비하는 키워드")


@pytest.mark.parametrize("preview", [False], indirect=True)
def test_disabled_pager(page):
    requests = []
    page.on("request", lambda req: requests.append(req.url))
    expect(page.locator("#view-prev")).to_be_hidden()
    assert (
        page.locator("#daily-result").bounding_box()["y"]
        < page.locator("#view-pager").bounding_box()["y"]
        < page.locator("#invite-controls").bounding_box()["y"]
        < page.locator("#chart-section").bounding_box()["y"]
    )
    for button, count in [("next", 2), ("prev", 1), ("next", 2), ("next", 3), ("next", 1)]:
        page.locator("#view-" + button).tap()
        expect(page.locator("#view-count")).to_have_text(f"{count} / 3")
        if count == 3:
            expect(page.locator("#view-next")).to_have_text("← 오늘로 돌아가기")
    for fragment in ("view-integrated", "chapter-resources"):
        open_reading_view(page, "month")
        expect(page.locator("#month-result")).to_be_visible()
        page.evaluate("fragment => location.hash = fragment", fragment)
        expect(page).to_have_url(re.compile(r"/$"))
        expect(page.locator("#view-count")).to_have_text("1 / 3")
        page.go_back()
        expect(page.locator("#month-result")).to_be_visible()
        expect(page).to_have_url(re.compile(r"#view-month$"))
        page.go_forward()
        expect(page.locator("#daily-result")).to_be_visible()
        expect(page).to_have_url(re.compile(r"/$"))
    assert not any(url.endswith("/api/readings/integrated") for url in requests)
