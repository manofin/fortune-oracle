"""The home introduction: what it shows must match the report, the tools and the data it cites."""
from hashlib import sha256
from html import unescape
from pathlib import Path
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree

from PIL import Image
import pytest

from _harujido_paths import repo_path
from test_harujido_new_year_pdf import bundle  # noqa: F401  (pytest fixture)
from test_harujido_web import app  # noqa: F401  (pytest fixture; also adds web/ to the path)
from harujido_web import yut

STATIC = Path(repo_path("web/harujido_web/static"))
REPORT_PAGE = (STATIC / "2027/text-11.html").read_text(encoding="utf-8")
DISCLAIMER = ("사건이나 결과를 예측하지 않아요. 결정을 앞두고 한 번 더 살펴볼 때를 골랐어요. "
              "투자·의료·법률 문제는 전문가와 상의하세요.")


@pytest.fixture(params=[False, True], ids=["stars-off", "stars-on"])
def home(app, request):
    """Every claim on the page holds before and after /stars opens."""
    app.config["STARS_ENABLED"] = request.param
    return app.test_client().get("/").text


def words(markup):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def introduction(html):
    """Everything a first visitor reads: the hero and the sections up to the footer, without the reading panel."""
    hero = html[html.index('class="hero-body"'):html.index("</header>")]
    before, rest = html[html.index("<main>"):html.index("</main>")].split('<article id="invite-reading"', 1)
    return hero + before + rest[rest.index('class="landing offer"'):]


def test_sections_follow_the_visit_from_headline_to_disclaimer(home):
    assert re.search(r"<h1[^>]*>(.*?)</h1>", home)[1] == "결정 전 시기를 살피는<br>조선·고려 천문 역법 지도"
    order = ['class="cta-row"', 'class="year-strip"', 'class="hero-sheet"', 'id="why-title"', 'id="free"',
             'id="entry-wizard"', 'class="tools"', 'class="landing offer"', 'id="sources"', 'id="faq-title"',
             'class="stored"', 'class="disclaimer"']
    places = [home.index(mark) for mark in order]
    assert places == sorted(places)
    assert home.count('<div class="reason">') == 3
    assert f'<p class="disclaimer">{DISCLAIMER}</p>' in home and DISCLAIMER in words(REPORT_PAGE)
    # The first button sells the report, the second starts with something free.
    rows = re.findall(r'<p class="cta-row">(.*?)</p>', home)
    assert len(rows) == 2 and len(set(rows)) == 1
    assert re.findall(r'class="(\w+)" href="([^"]+)"', rows[0]) == [("primary", "/2027"), ("secondary", "#free")]


def share_texts(html):
    return dict(re.findall(r'<meta (?:property|name)="((?:og|twitter):(?:title|description))" content="([^"]+)">', html))


def test_shared_link_shows_the_headline_and_what_the_hero_says(home):
    shared = share_texts(home)
    headline = words(re.search(r"<h1[^>]*>(.*?)</h1>", home)[1])
    assert shared["og:title"] == shared["twitter:title"] == f"{headline} — 하루지도"
    assert shared["og:description"] == shared["twitter:description"]
    lead = words(re.search(r'<p class="hero-lead">(.*?)</p>', home)[1])
    for promise in ("힘을 모을 때와 점검할 때를 골라요. 왜 그때인지도 함께 적어 드려요.", "실제 천체력", "옛 책력"):
        assert promise in lead and promise in shared["og:description"], promise


def test_common_share_image_prints_the_headline_and_names_no_product(app, home):  # noqa: F811
    """Five pages share this picture, so it carries no report, price or year."""
    headline = words(re.search(r"<h1[^>]*>(.*?)</h1>", home)[1])
    picture = STATIC / "share/harujido-og.png"
    version = sha256(picture.read_bytes()).hexdigest()[:8]
    with Image.open(picture) as image:
        texts = {image.text["Description"]}  # The builder records what it printed.
    for path in ("/", "/samples", "/invite/", "/terms", "/privacy"):
        page = app.test_client().get(path).text
        address = re.search(r'<meta property="og:image" content="[^"]+(/assets/share/[^"]+)">', page)[1]
        assert address == f"/assets/share/harujido-og.png?v={version}", path
        texts.add(re.search(r'<meta property="og:image:alt" content="([^"]+)">', page)[1])
    assert len(texts) == 2
    for text in texts:
        assert headline in text and not re.search(r"\d|리포트", text), text


def test_previews_repeat_the_printed_report(home, bundle):  # noqa: F811
    heading = re.search(r'id="year-title">([^<]+)', home)[1]
    assert heading == re.search(r"<h2>([^<]+)", REPORT_PAGE)[1]
    strip = re.search(r'<ol class="year-strip">(.*?)</ol>', home)[1]
    printed = re.search(r'<ol class="strip">(.*?)</ol>', REPORT_PAGE)[1]
    months = re.findall(r'<li(?: class="([\w-]+)")?><b>([^<]+)</b>([^<]*)</li>', strip)
    assert len(months) == 12
    assert months == re.findall(r'<li(?: class="([\w-]+)")?>([^<]+)<small>([^<]*)</small></li>', printed)

    ground, period, _ = re.findall(r'<(?:dl|div) class="slip">(.*?)</(?:dl|div)>', home)
    start = bundle["seun"]["months"][0]
    clock = re.fullmatch(r"2027-0(\d)-0(\d) (\d\d):(\d\d)", start["start_kst"])
    assert start["term"] == "입춘"
    entries = [words(item) for item in re.findall(r"<dd>(.*?)</dd>", ground)]
    assert entries[0] == "{}월 {}일 {}시 {}분 (한국 시간)".format(*clock.groups())
    bases = [words(item).replace(" / ", " ") for item in re.findall(r'class="basis">([^<]+)', REPORT_PAGE)]
    assert entries[1] in bases
    when, *advice = [words(item) for item in re.findall(r"<dd>(.*?)</dd>", period)]
    card = next(card for card in REPORT_PAGE.split('<article class="period-card">') if f">{when}<" in card)
    assert advice == re.findall(r"<dd>([^<]+)</dd>", card) and len(advice) == 3
    assert "가상 인물 서준 님" in home


def test_old_phrase_and_clock_offset_come_from_the_tools(home):
    quote = re.search(r'<p class="serif old">([^<]+)</p><p>([^<]+)</p>', home)
    assert (quote[1], quote[2]) in {(lot["text"], lot["translation"]) for lot in yut.LOTS}
    assert home.count(f"{len(yut.LOTS)}개 가운데 하나") == 2
    seoul = re.search(r'서울.*?(\d{3}\.\d+)', (STATIC / "birth-cities.js").read_text(encoding="utf-8"), re.S)
    minutes = round((135 - float(seoul[1])) * 4)
    assert f"서울에서는 시계보다 평균 {minutes}분쯤 늦어요." in home


def test_every_link_opens_and_unreleased_tools_have_none(app, home):
    client, pages = app.test_client(), {"": home}
    for href in set(re.findall(r'<a [^>]*href="([^"]+)"', home)):
        link = urlsplit(href)
        if link.scheme:
            assert link.scheme == "https", href
            assert f'href="{href}" target="_blank" rel="noopener noreferrer"' in home, href
            # On a phone the archive's desktop pop-up ended at its front page; /m/ opens on both.
            assert link.hostname != "kabc.dongguk.edu" or link.path.startswith("/m/content/"), href
            continue
        if link.path not in pages:
            response = client.get(link.path)
            assert response.status_code == 200, href
            pages[link.path] = response.text
        if link.fragment:
            assert f'id="{link.fragment}"' in pages[link.path], href
    cards = re.findall(r"<li>(.*?)</li>", re.search(r'<ul class="tools".*?</ul>', home, re.S)[0])
    assert [words(card).split(" ")[0] for card in cards] == ["해시계", "윷점", "숙요경"]
    for card in cards:
        assert (card.count("<a ") == 1) != ("준비 중" in card), card
    assert ('href="/stars"' in cards[2]) is app.config["STARS_ENABLED"]
    assert ("준비 중인 27수" in home) is not app.config["STARS_ENABLED"]


def test_price_states_that_nothing_is_charged_yet(home):
    assert re.findall(r"[\d,]+원", home) == ["14,900원", "14,900원"]
    assert "14,900원 · 판매 준비 중" in home and words(re.search(r'<p class="price">(.*?)</p>', home)[1]) == "14,900원 판매 준비 중"
    assert home.count("15쪽 PDF + 캘린더 파일(.ics)") == 2
    offer = words(home[home.index('class="landing offer"'):home.index('id="sources"')])
    for detail in ("한 번 사는 상품이고 정기결제가 아니에요", "지금은 결제 기능이 없어 청구되지 않아요",
                   "관심 표시는 구매나 예약이 아니에요", "열두 달 타임라인", "근거 라벨", "이름과 출생정보는 담지 않아요"):
        assert detail in offer, detail
    assert "출시 알림도 보내지 않아요" in home


def test_introduction_claims_no_accuracy_and_no_fate(home):
    text = words(" ".join([introduction(home), *share_texts(home).values()]))
    assert "같은 말이 겹쳐도 맞을 가능성이 높아지지 않아요" in text
    found = re.findall(r"적중|정확도|확률|보장|무위험|틀림없|반드시|100%|족집게|용한|단명|흉|액운|불길|재앙|파멸|최고의|유일한|1위", text)
    assert not found, found
    # Records are cited with what they are used for, including where they are not used.
    uses = [words(item) for item in re.findall(r"<dd>(<b>쓰임</b>.*?)</dd>", home)]
    assert len(uses) == 4
    assert "풀이에는 쓰지 않아요" in uses[2] and "2027 리포트에는 쓰지 않아요" in uses[3]


def test_storage_table_separates_browser_server_and_saved(app, home):  # noqa: F811
    table = re.search(r'<div class="stored">(.*?)</div>', home, re.S)[1]
    rows = dict(re.findall(r"<dt>([^<]+)</dt><dd>([^<]+)</dd>", table))
    if app.config["STARS_ENABLED"]:
        assert "이 브라우저 안에서만" in rows.pop("27수 별자리")
    assert list(rows) == ["윷점", "해시계, 2027 무료 키워드", "생년월일로 보는 무료 풀이"]
    assert "이 브라우저 안에서만" in rows["윷점"]
    assert "서버에서 계산하고 입력은 저장하지 않아요" in rows["해시계, 2027 무료 키워드"]
    assert "서버에 최대 90일 저장" in rows["생년월일로 보는 무료 풀이"]
    assert 'href="/privacy"' in table


def test_star_chart_is_a_plain_drawing_with_28_lodges(app, home):
    response = app.test_client().get("/assets/icons/star-chart.svg")
    assert response.status_code == 200 and response.mimetype == "image/svg+xml"
    svg = ElementTree.fromstring(response.data)
    assert {element.tag.rpartition("}")[2] for element in svg.iter()} == {"svg", "g", "circle", "path"}
    assert not any(name.startswith("on") or "href" in name or "url(" in value
                   for element in svg.iter() for name, value in element.items())
    lodges = svg.find("{http://www.w3.org/2000/svg}g/{http://www.w3.org/2000/svg}path").get("d")
    assert len(re.findall(r"M\d+ \d+L\d+ \d+", lodges)) == lodges.count("M") == 28
    # It is decoration: only the stylesheet names it.
    assert "star-chart" not in home
    assert (STATIC / "home.css").read_text(encoding="utf-8").count("/assets/icons/star-chart.svg") == 1
