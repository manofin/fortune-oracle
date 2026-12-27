"""The public birth mansions: one sourced rule, computed in the browser, nothing stored."""
from datetime import date, timedelta
import json
from pathlib import Path
import re
import subprocess

from fontTools.ttLib import TTFont
from korean_lunar_calendar import KoreanLunarCalendar
import pytest

from _harujido_paths import repo_path
from test_harujido_web import app as closed_app, session  # noqa: F401  (pytest fixture; also adds web/ to the path)
from harujido_web import metrics, service, stars
from metrics_report import read_counts

STATIC = Path(repo_path("web/harujido_web/static"))
RECORD = Path(repo_path("docs/STAR_SOURCES.md")).read_text(encoding="utf-8")
SCRIPT = (STATIC / "stars.js").read_text(encoding="utf-8")
ORDER = "角亢氐房心尾箕斗女虛危室壁奎婁胃昴畢觜參井鬼柳星張翼軫"
# Star counts given for the Chinese sky in the commentary of volume 1.
COUNTS = dict(zip(ORDER, (2, 4, 4, 4, 3, 9, 4, 6, 4, 2, 3, 2, 2, 16, 3, 3, 7, 8, 3, 10, 8, 5, 8, 7, 6, 22, 4), strict=True))
SIMPLIFIED = {"星": 6, "張": 6, "翼": 12}


@pytest.fixture(autouse=True)
def no_ambient_opt_in(monkeypatch):
    monkeypatch.delenv("HARUJIDO_WEB_STARS_ENABLED", raising=False)


@pytest.fixture
def app(closed_app):  # noqa: F811
    closed_app.config["STARS_ENABLED"] = True
    return closed_app


def run_rule(expression, value):
    """Run the page's own date functions without a page."""
    functions = SCRIPT.split("(() => {")[0]
    code = (f"{functions}\nconst input = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
            f"process.stdout.write(JSON.stringify({expression}));")
    done = subprocess.run(["node", "-e", code], input=json.dumps(value), capture_output=True, text=True, check=True)
    return json.loads(done.stdout)


def test_every_solar_day_matches_the_korean_calendar_and_the_books_second_method():
    calendar, day, expected = KoreanLunarCalendar(), date(1900, 1, 31), []
    while day < date(2050, 1, 1):
        assert calendar.setSolarDate(day.year, day.month, day.day)
        month, count = calendar.lunarMonth, calendar.lunarDay
        # Volume 2: add 13 to the day, then count off by 27 from the month's full-moon mansion.
        left = (count + 13) % 27 or 27
        mansion = ORDER[(ORDER.index(stars.FULL_MOONS[month - 1]) + left - 1) % 27]
        expected.append([day.isoformat(), calendar.lunarYear, month, count, bool(calendar.isIntercalation), mansion])
        day += timedelta(days=1)
    actual = run_rule("""input.days.map(iso => { const l = lunarDate(iso, input.table);
        return [iso, l.year, l.month, l.day, l.leap, birthMansion(l.month, l.day, input.order, input.moons)]; })""",
                      {"days": [row[0] for row in expected], "table": service.lunar_preview_table(),
                       "order": ORDER, "moons": stars.FULL_MOONS})
    assert actual == expected
    assert {row[5] for row in expected} == set(ORDER) and sum(row[4] for row in expected) > 1000


def test_rule_gives_the_books_examples_and_starts_with_the_first_known_month():
    assert run_rule("input.map(([m, d]) => birthMansion(m, d, '%s', '%s'))" % (ORDER, stars.FULL_MOONS),
                    [[2, 5], [2, 17], [2, 15], [1, 1], [12, 30]]) == ["畢", "氐", "角", "室", "室"]
    assert run_rule("['1900-01-30', '1900-01-31'].map(day => lunarDate(day, input))", service.lunar_preview_table()) == [
        None, {"year": 1900, "month": 1, "day": 1, "leap": False}]


def test_readings_are_complete_distinct_and_free_of_verdicts():
    assert "".join(row["hanja"] for row in stars.MANSIONS) == ORDER
    for row in stars.MANSIONS:
        sentences = [row[key] for key in ("headline", "nature", "strength", "care", "source")]
        assert all(sentence.endswith("요.") for sentence in sentences), row["hanja"]
        assert row["headline"].endswith("편이에요.") and row["source"].endswith("적었어요.")
        assert not re.search(r"단명|수명|질병|병이|죽|흉악|사납|음란|부모|집안|자녀|아들|\b아내|남편|재물운|길흉|반드시|무조건|100%",
                             " ".join([row["keyword"], *sentences])), row["hanja"]
        assert f"| {row['reading']}({row['hanja']}) |" in RECORD
    for key in ("keyword", "headline", "nature", "strength", "care", "source"):
        assert len({row[key] for row in stars.MANSIONS}) == 27, key
    assert {row["hanja"] for row in stars.MANSIONS if not row["softened"]} == set("心翼斗")
    assert [row["hanja"] for row in stars.MANSIONS if not row["shape"]] == ["女"]


def test_figures_have_the_recorded_stars_and_disclose_what_is_simplified():
    for row in stars.MANSIONS:
        name, points, lines = row["hanja"], row["figure"]["stars"], row["figure"]["lines"]
        assert len(points) == SIMPLIFIED.get(name, COUNTS[name]), name
        assert ("drawing" in row) == (name in SIMPLIFIED), name
        assert max(abs(value) for point in points for value in point[:2]) <= 100
        assert {star for line in lines for star in line} <= set(range(len(points))) and row["segments"]
    # A double star is drawn by its bright component: the belt of 參 (Orion) is evenly bright.
    belt = next(row for row in stars.MANSIONS if row["hanja"] == "參")["figure"]["stars"][:3]
    assert all(star[2] < 2.5 for star in belt)
    assert {row["hanja"] for row in stars.MANSIONS if row["narrow"]} == set("室壁角房女亢")
    for row in stars.MANSIONS:
        x0, y0, width, height = map(int, row["view_box"].split())
        assert width > 0 and height > 0
        for x, y, r in row["dots"]:
            assert x0 <= x - r and x + r <= x0 + width and y0 <= y - r and y + r <= y0 + height, (
                row["hanja"], row["view_box"], x, y, r)


def test_duplicate_readings_show_hanja_in_ring(app):
    assert {row["hanja"] for row in stars.MANSIONS if row["duplicate_reading"]} == {"危", "胃"}
    page = app.test_client().get("/stars").text
    assert re.findall(r'class="ring-hanja"[^>]*>([^<]+)</text>', page) == ["危", "胃"]


def test_page_stays_closed_until_the_operator_opens_it(closed_app):  # noqa: F811
    assert closed_app.config["STARS_ENABLED"] is False
    client = closed_app.test_client()
    for path in ("/stars", "/stars/"):
        response = client.get(path)
        assert response.status_code == 404 and response.json["error"] == "feature_unavailable"
    assert not read_counts(closed_app.config["WEB_STORE"])
    assert "/stars" not in client.get("/sitemap.xml").text + client.get("/").text
    assert "별자리 페이지" not in client.get("/privacy").text
    headers = {**session(client), "Origin": "http://localhost"}
    for event in ("shared_link_visit", "share_requested"):
        assert client.post("/api/events", headers=headers, json={"event": event, "view": metrics.STARS}).status_code == 400


def test_page_is_public_and_readable_without_a_session_or_script(app):
    client = app.test_client()
    for path in ("/stars", "/stars/"):
        response = client.get(path)
        assert response.status_code == 200 and "Set-Cookie" not in response.headers
    page = response.text
    assert page.count("data-star=") == page.count("data-cell=") == 27
    for row in stars.MANSIONS:
        assert all(row[key] in page for key in ("headline", "nature", "strength", "care", "source"))
        assert f"{row['reading']}({row['hanja']}) 별자리" in page
    assert page.count("간략한 그림이에요.") == 3 and "옛 글자(梨格)의 뜻이 분명하지 않아" in page
    # Birthdays stay here, but the home link leads to a form that stores them.
    assert "이 기기에서만 계산하고 보내거나 저장하지 않아요" in page
    assert "홈에 입력한 출생정보는 서버에 최대 90일 저장돼요" in page.split('class="result-next"')[1][:300]
    assert "나크샤트라와는 다를 수 있어요" in page
    # The content security policy blocks inline styles and scripts.
    assert " style=" not in page and not re.search(r"<script(?![^>]*src=)", page)
    assert all(url.replace("&", "&amp;") in page for url in stars.SOURCES.values())
    assert client.get("/assets/share/stars.png").status_code == 200
    assert "http://localhost/stars</loc>" in client.get("/sitemap.xml").text
    assert "별자리 페이지에 입력한 생년월일은 브라우저에서만" in client.get("/privacy").text
    assert {(r["view"], r["count"]) for r in read_counts(app.config["WEB_STORE"])} == {("stars_v1", 2)}


def test_share_measurements_need_no_profile_and_reject_a_mansion(app):
    client = app.test_client()
    headers = {**session(client), "Origin": "http://localhost"}
    for event in ("shared_link_visit", "share_requested"):
        assert client.post("/api/events", headers=headers, json={"event": event, "view": metrics.STARS}).status_code == 202
        assert client.post("/api/events", headers=headers, json={"event": event, "view": "室"}).status_code == 400


def test_script_keeps_the_birthday_in_the_page():
    for storage in ("localStorage", "sessionStorage", "document.cookie", "innerHTML"):
        assert storage not in SCRIPT
    assert set(re.findall(r'"(/api/[a-z/]+)"', SCRIPT)) == {"/api/session", "/api/events"}
    assert re.findall(r"drawCard\((.*)\)[; ]", SCRIPT) == ["nameOf(star), keyword, sky", "name, keyword, sky"]
    assert re.findall(r"measure\((.*?)\)", SCRIPT) == [
        "event, view = VIEW", '"shared_link_visit"', '"channel_visit", channel', *['"share_requested"'] * 3]
    subprocess.run(["node", "--check", str(STATIC / "stars.js")], check=True)


def test_page_font_and_home_core_cover_the_page_without_other_downloads():
    faces = [TTFont(STATIC / f"fonts/{name}.woff2").getBestCmap() for name in ("pretendard-core", "harujido-stars")]
    copy = "".join((STATIC / name).read_text(encoding="utf-8")
                   for name in ("stars.html", "stars.js", "birth-calendar.js", "../star_mansions.json"))
    missing = {char for char in copy if ord(char) >= 32 and not any(ord(char) in face for face in faces)}
    assert not missing, sorted(missing)
