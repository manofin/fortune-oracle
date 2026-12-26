"""The public clock comparison: one calculation, nothing stored, two hour names shared."""
from pathlib import Path
import re
import subprocess
from xml.etree import ElementTree

import pytest

from _harujido_paths import repo_path
from test_harujido_web import PROFILE, app, session  # noqa: F401  (pytest fixture; also adds web/ to the path)
from harujido_web import metrics, service
from metrics_report import read_counts

API = "/api/sundial"
ORIGIN = "http://localhost"
BIRTH = {"birth_date": "1992-03-08", "birth_time": "09:15", "timezone": "Asia/Seoul", "solar_longitude": 126.98}
STATIC = Path(repo_path("web/harujido_web/static"))


def test_comparison_returns_both_clocks_without_saving_or_replacing_a_profile(app):
    client = app.test_client()
    headers = {**session(client), "Origin": ORIGIN}
    for saved in (False, True):
        if saved:
            assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
        before = client.get("/api/session").json
        response = client.post(API, json=BIRTH, headers=headers)
        assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
        result = response.json
        assert result["clock"] == {"time": "09:15", "hour": "사", "day_pillar": "계미", "hour_pillar": "정사"}
        assert result["sundial"] == {"time": "08:31", "hour": "진", "day_pillar": "계미", "hour_pillar": "병진"}
        assert result["day_shift"] == 0 and result["standard_meridian"] == 135
        offsets = result["offsets"]
        assert offsets["longitude"] == pytest.approx(-32.08) and offsets["daylight"] == 0
        assert offsets["total"] == pytest.approx(sum(offsets[k] for k in ("longitude", "equation", "daylight")), abs=1e-5)
        assert client.get("/api/session").json == before
    with app.extensions["harujido_store"].connect() as db:
        dump = "\n".join(db.iterdump())
    for private in (BIRTH["birth_date"], BIRTH["birth_time"], "08:31", "126.98", "병진"):
        assert private not in dump
    assert {row["event"] for row in read_counts(app.config["WEB_STORE"])} == {"visit", "profile_saved"}


@pytest.mark.parametrize("change,clock,sundial,shift,daylight", [
    # Same double hour on both clocks.
    ({"birth_time": "10:30"}, "사", "사", 0, 0),
    # Crossing midnight backwards changes the date, and the solar clock stays in 자시.
    ({"birth_time": "00:20"}, "자", "자", -1, 0),
    # 1988 summer time is removed once.
    ({"birth_date": "1988-07-15", "birth_time": "12:10"}, "오", "사", 0, -60),
    # Korea used 127.5°E in 1955, so Seoul differs from the clock by minutes only.
    ({"birth_date": "1955-02-10", "birth_time": "12:00"}, "오", "오", 0, 0),
    ({"birth_date": "1992-02-05", "birth_calendar": "lunar", "birth_leap_month": False}, "사", "진", 0, 0),
    ({"timezone": "America/New_York", "solar_longitude": -74.01}, "사", "사", 0, 0),
])
def test_historical_offsets_dates_calendars_and_zones(change, clock, sundial, shift, daylight):
    result = service.sundial({**BIRTH, **change})
    assert (result["clock"]["hour"], result["sundial"]["hour"]) == (clock, sundial)
    assert (result["day_shift"], result["offsets"]["daylight"]) == (shift, daylight)


def test_boundary_rejects_foreign_requests_and_invalid_input_before_calculation(app, monkeypatch):
    client = app.test_client()
    assert client.post(API, json=BIRTH).status_code == 401
    headers = session(client)
    assert client.post(API, headers=headers, json=BIRTH).status_code == 403
    assert client.post(API, headers={**headers, "Origin": "https://other.example"}, json=BIRTH).status_code == 403
    assert client.post(API, headers={"Origin": ORIGIN}, json=BIRTH).status_code == 403
    headers["Origin"] = ORIGIN
    monkeypatch.setattr(service, "calculate_bazi_from_profile", lambda *a, **kw: pytest.fail("Unexpected calculation"))
    missing = [{k: v for k, v in BIRTH.items() if k != field} for field in BIRTH]
    changed = [{**BIRTH, **bad} for bad in (
        {"birth_date": "1990-02-29"}, {"birth_date": "2100-12-31"}, {"birth_time": ""}, {"birth_time": "25:00"},
        {"birth_time": 915}, {"timezone": "Mars/Base"}, {"solar_longitude": 181}, {"solar_longitude": "126.98"},
        {"solar_longitude": True}, {"display_name": "private"}, {"use_true_solar_time": False}, {"gender": "female"})]
    for bad in ([], None, *missing, *changed):
        response = client.post(API, json=bad, headers=headers)
        assert response.status_code == 400 and response.json["computed"] is False, bad
        assert "private" not in response.text and BIRTH["birth_date"] not in response.text


def test_failed_calculation_and_revoked_session_return_no_result(app, monkeypatch):
    client = app.test_client()
    headers = {**session(client), "Origin": ORIGIN}
    real = service.sundial(BIRTH)
    monkeypatch.setattr(service, "sundial", lambda payload: None)
    response = client.post(API, headers=headers, json=BIRTH)
    assert response.status_code == 503 and "sundial" not in response.json

    def revoke(payload):
        app.extensions["harujido_store"].delete(client.get_cookie("harujido_session").value)
        return real

    monkeypatch.setattr(service, "sundial", revoke)
    response = client.post(API, headers=headers, json=BIRTH)
    assert response.status_code == 401 and "sundial" not in response.json


def test_page_is_public_static_and_linked_from_home(app):
    client = app.test_client()
    for path in ("/sundial", "/sundial/"):
        response = client.get(path)
        assert response.status_code == 200 and "Set-Cookie" not in response.headers
    page = response.text
    assert 'property="og:url" content="http://localhost/sundial"' in page
    assert 'href="/sundial"' in client.get("/").text
    # The method and its limits stay visible next to the Joseon story.
    assert "조선 시대 계산법을 재현한 것은 아니에요" in page and "해가 진 뒤의 시각도" in page
    assert "계산에만 쓰고 저장하지 않아요" in page
    # The home link leads to a form that does store birth data, so say so beside it.
    assert "홈에 입력한 출생정보는 서버에 최대 90일 저장돼요" in page.split('class="result-next"')[1][:300]
    assert client.get("/assets/share/sundial.png").status_code == 200
    assert read_counts(app.config["WEB_STORE"])[0]["view"] == "home"
    assert {(r["view"], r["count"]) for r in read_counts(app.config["WEB_STORE"])} == {("home", 1), ("sundial_v1", 2)}


def test_share_measurements_need_no_profile_and_reject_personal_labels(app):
    client = app.test_client()
    headers = session(client)
    for event in ("shared_link_visit", "share_requested"):
        payload = {"event": event, "view": metrics.SUNDIAL}
        assert client.post("/api/events", headers=headers, json=payload).status_code == 403
        assert client.post("/api/events", headers={**headers, "Origin": ORIGIN}, json=payload).status_code == 202
        assert client.post("/api/events", headers={**headers, "Origin": ORIGIN},
                           json={"event": event, "view": "진시"}).status_code == 400
    counts = {(r["event"], r["view"]): r["count"] for r in read_counts(app.config["WEB_STORE"])}
    assert counts[("share_requested", metrics.SUNDIAL)] == counts[("shared_link_visit", metrics.SUNDIAL)] == 1


def test_card_renderer_accepts_only_two_hour_names():
    script = (STATIC / "sundial.js").read_text(encoding="utf-8")
    assert re.findall(r"drawCard\((.*?)\)[; ]", script) == [
        "canvas, clock, sundial", '$("sundial-card"), data.clock.hour, data.sundial.hour']
    for storage in ("localStorage", "sessionStorage", "document.cookie", "innerHTML"):
        assert storage not in script
    subprocess.run(["node", "--check", str(STATIC / "sundial.js")], check=True)


@pytest.mark.parametrize("stars", [False, True])
def test_search_files_list_public_pages_only(app, stars):
    app.config["STARS_ENABLED"] = stars
    client = app.test_client()
    robots = client.get("/robots.txt")
    assert robots.mimetype == "text/plain" and "Set-Cookie" not in robots.headers
    assert "Disallow: /api/\n" in robots.text and "Sitemap: http://localhost/sitemap.xml" in robots.text
    sitemap = client.get("/sitemap.xml")
    assert sitemap.mimetype == "application/xml"
    urls = [node.text for node in ElementTree.fromstring(sitemap.data).findall(".//{*}loc")]
    assert urls[:3] == ["http://localhost/", "http://localhost/sundial", "http://localhost/2027"]
    assert ("http://localhost/stars" in urls) is stars
    for url in urls:
        page = client.get(url.removeprefix("http://localhost"))
        assert page.status_code == 200 and "noindex" not in page.text
        assert f'rel="canonical" href="{url}"' in page.text or url.endswith(("/samples", "/terms", "/privacy"))
    assert not any(part in url for url in urls for part in ("/invite", "/preview", "/api"))


def test_new_year_page_names_its_search_topic(app):
    page = app.test_client().get("/2027").text
    title = re.search(r"<title>(.+?)</title>", page).group(1)
    assert title.startswith("2027 신년운세")
    assert "신년운세" in re.search(r'<p class="edition">(.+?)</p>', page).group(1)


def test_home_collects_optional_gender_and_puts_failures_after_the_summary(app):
    page = app.test_client().get("/").text
    entry = page[page.index('id="entry-wizard"'):page.index('id="wizard-submit"')]
    assert re.findall(r'data-gender="(\w+)" aria-pressed="(\w+)"', entry) == [("female", "false"), ("male", "false")]
    assert page.index('id="reading-lead"') < page.index('id="integrated-failures"')
