"""Issue #13: the free/paid boundary and the payment notice stay honest.

The browser scripts exercise the behaviour; these checks keep the shipped
markup and the public notice page tied to the same contract:

* every precise report outline item carries a `무료` or `잠김` state and keeps its title,
* the precise sample shows chapter 1 as real text and ends it with `여기까지 무료`,
* the single-question product has its own two-chapter public sample,
* the paid section is one summary card: one price, one /terms link and the
  topic chips that record interest (issue #18),
* refund, terms, business and privacy notices are reachable from that card,
* no countdown, star rating or certainty wording is used to sell.
"""
from html import unescape as html_unescape
import re
from pathlib import Path

import pytest

from test_fortune_oracle_web import app  # noqa: F401  (pytest fixture)

STATIC = Path(__file__).resolve().parents[1] / "web/fortune_web/static"
DOCS = Path(__file__).resolve().parents[1] / "docs"
THEMES = ("relationships", "resources", "career", "study")
PRICES = {"precise_topic_v1": "9,900원", "single_question_v1": "3,900원"}
EXPERIMENT_NOTICE = "가설 가격 · 시험 중 · 청구되지 않음"
NOTICE_LINKS = ("/terms#refund", "/terms#terms", "/terms#business", "/terms#privacy")
FORBIDDEN = ("반드시", "100%", "★", "☆", "별점", "카운트다운", "남은 시간", "마감까지", "곧 마감")


def read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def index_section(html, element_id):
    start = html.index(f'id="{element_id}"')
    start = html.rindex("<", 0, start)
    end = html.index("</section>", start)
    return html[start:end]


def article_blocks(html):
    blocks = {}
    for chunk in html.split('<article class="sample-card"')[1:]:
        product = re.search(r'data-product="([^"]+)"', chunk).group(1)
        blocks[product] = chunk.split("</article>")[0]
    return blocks


def report_block(article):
    return article.split('<details class="sample-report"')[1]


def toc_states(article):
    return re.findall(r'data-toc-state="(free|locked)"', article)


def report_chapters(report):
    return [(state, text) for state, text in re.findall(
        r'<section class="sample-chapter is-(free|locked)"[^>]*data-chapter-state="(?:free|locked)"[^>]*>(.*?)</section>',
        report, flags=re.S)]


def test_premium_outline_marks_every_chapter_and_ends_the_free_part():
    premium = index_section(read("index.html"), "premium-interest")
    states = re.findall(r'data-premium-state="(free|locked)"', premium)
    assert states == ["free"] + ["locked"] * 4
    items = re.findall(r'<li class="premium-toc-item"[^>]*>(.*?)</li>', premium, flags=re.S)
    assert len(items) == 5
    for item in items:
        title = re.search(r'class="premium-toc-title"[^>]*>(.*?)</(?:a|span)>', item, flags=re.S)
        assert title and len(re.sub(r"<[^>]+>", "", title.group(1)).strip()) > 4
    # Issue #20: chapter 01 is its own text that opens in place, not a link back to
    # the free reading's first chapter.
    assert '<details id="premium-free-chapter" class="premium-intro">' in items[0]
    assert 'id="premium-intro-body"' in items[0]
    assert re.findall(r'href="([^"]+)"', items[0]) == ["/samples#sample-question"]
    assert "무료 풀이의 첫 장을 그대로" not in premium and "무료 풀이와 다른 글" in premium
    assert premium.count("무료") >= 4 and premium.count("잠김") >= 4
    boundary = premium.index("여기까지 무료")
    assert boundary > premium.index('<ol id="premium-toc" class="premium-toc">')
    # Phones fold only the one-line scope behind one control placed under the list.
    toggle = premium.index('id="premium-toc-toggle"')
    assert premium.index("</ol>") < toggle < boundary
    assert 'aria-controls="premium-toc"' in premium and 'aria-expanded="false"' in premium
    assert boundary < premium.index('class="premium-topics"')
    assert "결제 기능이 없어" in premium[boundary:]
    # The confirmed boundary sentence, once on the whole home page.
    assert premium.count('class="free-boundary"') == 1 and read("index.html").count("여기까지 무료") == 1
    note = re.search(r'<span class="free-boundary-note">(.*?)</span>', premium[boundary - 200:]).group(1)
    assert note == "다음 대운과 12개월 흐름, 12궁 해설은 정밀 풀이에서"


def test_locked_chapters_name_what_the_free_chart_leaves_out():
    # The paid part is what chart_boundary.py cuts: later 대운, the other 11 months,
    # the other 11 palaces, and the topic interpretation/action/monthly practice.
    premium = index_section(read("index.html"), "premium-interest")
    notes = re.findall(r'data-premium-state="locked">.*?<span class="premium-toc-note">(.*?)</span>', premium, flags=re.S)
    locked = " ".join(notes)
    for scope in ("다음 대운부터 전체 구간과 해설", "나머지 11궁 해설", "나머지 11개월 월운", "행동 계획"):
        assert scope in locked, scope


def test_free_report_outline_has_no_locked_label_and_says_it_is_all_free():
    # The integrated report is free in every chapter: its own outline is built by
    # reading-flow.js and must not borrow the paid `잠김` state.
    flow = read("reading-flow.js")
    assert "잠김" not in flow
    html = read("index.html")
    report = html[html.index('id="integrated-result"'):html.index('id="chart-section"')]
    note = re.search(r'<p id="reading-toc-note"[^>]*>(.*?)</p>', report, flags=re.S)
    assert "잠김" not in re.sub(r'<p id="reading-toc-note".*?</p>', "", report, flags=re.S)
    assert note and "전 장 무료" in note.group(1)
    assert 'if (note) note.hidden = false' in flow


def test_one_summary_card_prices_once_next_to_the_topic_chips():
    # Issue #18: one card, one price, six topic chips instead of six priced cards.
    premium = index_section(read("index.html"), "premium-interest")
    assert premium.count('class="premium-summary"') == 1
    assert 'class="premium-card"' not in premium and 'class="premium-grid"' not in premium
    card = premium[premium.index('class="premium-summary"'):]
    # 「질문 하나 풀이」 is offered only inside the opened chapter 01 (issue #20), so
    # the representative price is the only one on the card itself.
    intro = premium[premium.index('id="premium-free-chapter"'):premium.index("</details>")]
    outside = premium.replace(intro, "")
    assert card.count("9,900원") == 1 and premium.count("9,900") == 1
    assert outside.count("가설 가격") == 1 and "가설 가격 · 판매 준비 중" in card
    assert card.index('id="premium-price"') < card.index('class="premium-topics"')
    chips = re.findall(r'<button type="button" class="premium-chip" data-premium-interest="([^"]+)" '
                       r'data-premium-label="([^"]+)"[^>]*>([^<]+)</button>', card)
    assert [theme for theme, _, _ in chips] == list(THEMES)
    for theme, label, text in chips:
        assert label == text
        assert f'id="premium-status-{theme}"' in card


def test_question_product_is_offered_only_while_reading_chapter_one():
    html = read("index.html")
    premium = index_section(html, "premium-interest")
    intro = premium[premium.index('id="premium-free-chapter"'):premium.index("</details>")]
    offer = re.search(r'<p id="premium-question-offer"([^>]*)>(.*?)</p>', intro, flags=re.S)
    assert offer and "hidden" in offer.group(1) and "data-premium-intro-ready" in offer.group(1)
    text = re.sub(r"<[^>]+>", "", offer.group(2))
    assert "질문 하나 풀이" in text and f"3,900원 · {EXPERIMENT_NOTICE}" in text
    assert "2장" in text and "별도 상품" in text
    # Not on the home first screen: the offer exists once, inside chapter 01 only.
    assert html.count("질문 하나 풀이") == 1 and html.count("3,900") == 1


def test_the_payment_card_links_once_to_the_notice_page():
    premium = index_section(read("index.html"), "premium-interest")
    terms = premium[premium.index('class="premium-terms"'):]
    assert re.findall(r'href="(/terms[^"]*)"', premium) == ["/terms"]
    assert "환불·약관·사업자·개인정보" in terms
    assert "결제 기능이 없어" in terms
    # The single link still reaches all four notices on the same page.
    notice = read("terms.html")
    for link in NOTICE_LINKS:
        assert f'id="{link.split("#")[1]}"' in notice


def test_sample_preview_reads_chapter_one_then_stops_at_the_boundary():
    article = article_blocks(read("samples.html"))["precise_topic_v1"]
    assert toc_states(article) == ["free", "locked", "locked", "locked", "locked"]
    assert article.count("무료") >= 2 and article.count("잠김") >= 4
    report = report_block(article)
    free, *locked = report_chapters(report)
    assert free[0] == "free" and all(state == "locked" for state, _ in locked)
    # Chapter 1 is real reading text, not a caption or an image.
    free_text = re.sub(r"<[^>]+>", "", free[1])
    assert len(free_text.strip()) > 120
    assert free[1].count('<p class="lh-multi">') >= 3
    boundary = report.index("여기까지 무료")
    assert report.index('data-chapter-state="free"') < boundary < report.index('data-chapter-state="locked"')
    assert report.count('class="free-boundary"') == 1
    # Locked chapters keep their titles and one-line scope, never a body.
    for _, locked_text in locked:
        assert "<blockquote>" not in locked_text
        assert "chapter-preview" in locked_text
        assert len(re.sub(r"<[^>]+>", "", locked_text).strip()) < 200


def test_home_and_samples_show_the_same_representative_product():
    # Issue #20 acceptance 3: the precise report has the same name, outline and price.
    home = index_section(read("index.html"), "premium-interest")
    article = article_blocks(read("samples.html"))["precise_topic_v1"]
    name = "정밀 풀이 · 한 주제"
    assert name in home and f">{name}</h2>" in article
    home_titles = re.findall(r'class="premium-toc-title">([^<]+)</span>', home)
    sample_titles = re.findall(r'class="toc-item-title">([^<]+)</span>', article)
    assert home_titles == sample_titles and len(home_titles) == 5
    home_notes = re.findall(r'<span class="premium-toc-note">([^<]+)</span>', home)
    sample_notes = re.findall(r'이 장에서 다루는 것 · ([^<]+)</p>', article)
    assert home_notes[1:] == sample_notes
    assert "9,900원" in home and "판매 준비 중" in home
    assert "9,900원" in article and EXPERIMENT_NOTICE in article
    samples = read("samples.html")
    for retired in ("12,900", "19,900", "내 사용설명서", "대화집", "네 관점"):
        assert retired not in samples, retired


def test_sample_chapter_one_is_the_engine_output_for_the_stated_profile():
    from datetime import datetime, timezone
    from fortune_web import service
    article = article_blocks(read("samples.html"))["precise_topic_v1"]
    kicker = re.search(r'<p class="report-kicker">([^<]+)</p>', article).group(1)
    assert "1992-03-08 09:15 양력 · 여성 · 한국 시간 · 기준일 2026-12-07" in kicker
    profile = {"birth_date": "1992-03-08", "birth_time": "09:15", "gender": "female",
               "timezone": "Asia/Seoul", "birth_calendar": "solar"}
    intro = service.chart(profile, datetime(2026, 12, 7, 3, tzinfo=timezone.utc))["premium_intro"]
    free = report_chapters(report_block(article))[0][1]
    paragraphs = [html_unescape(text) for text in re.findall(r'<p class="lh-multi">(.*?)</p>', free, flags=re.S)]
    assert paragraphs == intro["paragraphs"]
    assert html_unescape(re.search(r'<p class="chapter-basis">(.*?)</p>', free).group(1)) == intro["basis"]


def test_precise_sample_links_to_a_standalone_question_sample():
    articles = article_blocks(read("samples.html"))
    report = report_block(articles["precise_topic_v1"])
    offer = re.search(r'<p class="sample-question-offer[^"]*">(.*?)</p>', report, flags=re.S).group(1)
    assert "질문 하나 풀이" in offer and f"3,900원 · {EXPERIMENT_NOTICE}" in offer
    assert 'href="#sample-question"' in offer
    assert report.index("여기까지 무료") < report.index("sample-question-offer")

    question = articles["single_question_v1"]
    assert 'id="sample-question"' in question and ">질문 하나 풀이</h2>" in question
    assert 'data-sample-open="single_question_v1"' in question
    sample = report_block(question)
    chapters = re.findall(r'<section class="sample-chapter"[^>]*>(.*?)</section>', sample, flags=re.S)
    assert len(chapters) == 2
    assert all('<p class="lh-multi">' in chapter for chapter in chapters)


def test_sample_card_prices_and_notices_sit_with_the_interest_button():
    articles = article_blocks(read("samples.html"))
    assert articles.keys() == PRICES.keys()
    for product, article in articles.items():
        offer, interest = article.split('<div class="interest-row">')
        price = f'<strong id="sp-price-{product}">{PRICES[product]}</strong>'
        assert offer.index(price) < offer.index(f'data-sample-open="{product}"')
        assert EXPERIMENT_NOTICE in offer
        assert f'id="sp-note-{product}">{EXPERIMENT_NOTICE}</p>' in interest
        assert f'data-sample-interest="{product}" aria-describedby="sp-price-{product} sp-note-{product} ' in interest
        for link in NOTICE_LINKS:
            assert f'href="{link}"' in article, (product, link)
        assert "결제 기능이 없어" in article


@pytest.mark.parametrize("name", ["index.html", "samples.html", "terms.html"])
def test_no_countdown_stars_or_certainty_wording_sells_the_product(name):
    html = read(name)
    for word in FORBIDDEN:
        assert word not in html, (name, word)
    assert not re.search(r"(?i)(countdown|timer|rating|star-score)", html), name


def test_public_notice_page_states_every_required_item_without_guessing():
    html = read("terms.html")
    for anchor in ("terms", "refund", "business", "privacy"):
        assert f'id="{anchor}"' in html
    for text in ("이용약관", "환불 조건", "사업자 정보", "개인정보 처리"):
        assert text in html
    # Nothing is being sold yet, so no amount is charged and no business number is invented.
    assert "결제 기능이 없어 어떤 금액도 청구되지 않습니다" in html
    assert "판매가 시작되면" in html
    assert not re.search(r"사업자등록번호\s*[:：]?\s*\d", html)
    assert not re.search(r"통신판매업\s*신고\s*(?:번호)?\s*[:：]?\s*제?\s*\d", html)
    # One page for all four notices: every card links to it, and it links back.
    assert 'href="/samples"' in html and 'href="/"' in html
    # Reachable before a profile exists, from the free report's own footer.
    assert 'href="/terms"' in read("index.html") and 'href="/terms"' in read("samples.html")


def test_notice_page_is_public_and_creates_no_session(app, monkeypatch):
    store = app.extensions["fortune_store"]

    def forbidden(*_args, **_kwargs):
        pytest.fail("The public notice must only read the static document")

    monkeypatch.setattr(store, "connect", forbidden)
    client = app.test_client()
    for path in ("/terms", "/terms/"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.mimetype == "text/html"
        assert "Set-Cookie" not in response.headers
        assert client.get_cookie("fortune_session") is None
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["X-Frame-Options"] == "DENY"
    assert client.get("/terms").get_data(as_text=True).count('id="privacy"') == 1


def test_the_client_fills_chapter_one_from_the_chart_and_resets_it():
    app_js = read("app.js")
    assert "function drawPremiumIntro" in app_js and "syncPremiumOutline" not in app_js
    assert 'intro.rule_version === "premium-intro-v1"' in app_js
    # Drawn with every chart, cleared with every view change, and fetched for the
    # integrated view, which does not render the chart itself.
    assert "drawPremiumIntro(result);" in app_js and "drawPremiumIntro(null);" in app_js
    assert 'api("/api/chart").then(chart => { if (mine === generation) drawPremiumIntro(chart); })' in app_js
    # Text only: the chapter is never injected as HTML.
    body = app_js[app_js.index("function drawPremiumIntro"):app_js.index("async function recordPremiumInterest")]
    assert "innerHTML" not in body and "reportElement(\"p\", \"\", text)" in body


def test_docs_state_the_boundary_and_the_notice_rules():
    spec = (DOCS / "FORTUNE_ORACLE_PRODUCT_SPEC.md").read_text(encoding="utf-8")
    design = (DOCS / "WEB_DESIGN.md").read_text(encoding="utf-8")
    for text in ("무료/유료 경계와 결제 고지", "여기까지 무료", "잠김", "카운트다운", "별점", "/terms"):
        assert text in spec, text
    for text in ("무료/유료 경계와 결제 신뢰", "여기까지 무료", "잠김", "카운트다운", "별점"):
        assert text in design, text


def test_the_checks_cover_the_boundary():
    premium = (Path(__file__).resolve().parents[1] / "scripts/check_fortune_web_premium_interest_browser.py").read_text(encoding="utf-8")
    samples = (Path(__file__).resolve().parents[1] / "scripts/check_fortune_web_product_samples_browser.py").read_text(encoding="utf-8")
    for source in (premium, samples):
        assert "여기까지 무료" in source and "잠김" in source
