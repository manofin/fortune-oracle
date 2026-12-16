"""Issue #13: the free/paid boundary and the payment notice stay honest.

The browser scripts exercise the behaviour; these checks keep the shipped
markup and the public notice page tied to the same contract:

* every precise report outline item carries a `미리보기` or `잠김` state and keeps its title,
* the precise sample shows one engine summary paragraph and ends it with `여기까지 무료`,
* the single-topic product lists five topics, a five-chapter outline and a preview,
* the paid section is one summary card: one price, one /terms link and the
  topic chips that record interest (issue #18),
* refund, terms, business and privacy notices are reachable from that card,
* no countdown, star rating or certainty wording is used to sell.
"""
from html import unescape as html_unescape
import re
from pathlib import Path

import pytest

from test_harujido_web import app  # noqa: F401  (pytest fixture)

STATIC = Path(__file__).resolve().parents[1] / "web/harujido_web/static"
DOCS = Path(__file__).resolve().parents[1] / "docs"
THEMES = ("relationships", "resources", "career", "study", "question")
CHIP_LABELS = ("연애운", "금전운", "일·진로", "공부·준비", "질문 하나")
COMPREHENSIVE_TITLES = ["01 · 지금 내 위치와 시기 한눈에", "02 · 돈의 흐름과 재물 습관", "03 · 일·진로와 나에게 맞는 방식",
                        "04 · 연애·인간관계의 습관", "05 · 10년 대운 흐름과 앞으로 12개월"]
TOPIC_TITLES = ["01 · 지금 내 위치와 시기 한눈에", "02 · 이 주제에서 내가 반복하는 패턴", "03 · 기회로 잡을 선택 vs 피해야 할 실수",
                "04 · 10년 대운과 앞으로 12개월 흐름", "05 · 지금 바로 실행할 행동과 멈출 지점"]
PRICES = {"precise_topic_v1": "9,900원", "single_question_v1": "3,900원"}
EXPERIMENT_NOTICE = "가설 가격 · 시험 중 · 청구되지 않음"
NOTICE_LINKS = ("/terms#refund", "/terms#terms", "/terms#business", "/terms#privacy")
FORBIDDEN = ("반드시", "100%", "★", "☆", "별점", "카운트다운", "남은 시간", "마감까지", "곧 마감",
             "조심", "위험", "흉", "액운", "불길", "손해", "경고")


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
    assert '<span class="toc-state is-free">미리보기</span>' in items[0]
    assert all('<span class="toc-state is-locked">잠김</span>' in item for item in items[1:])
    assert premium.index('id="premium-intro-body"') < premium.index('id="premium-outline"')
    assert premium.count("잠김") == 4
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
    assert note == "돈·일·관계와 다음 대운, 12개월 흐름의 해석은 정밀 풀이에서"


def test_locked_chapters_cover_money_work_relationships_and_the_long_flow():
    premium = index_section(read("index.html"), "premium-interest")
    assert re.findall(r'class="premium-toc-title">([^<]+)</span>', premium) == COMPREHENSIVE_TITLES
    notes = re.findall(r'data-premium-state="locked">.*?<span class="premium-toc-note">(.*?)</span>', premium, flags=re.S)
    assert len(notes) == 4
    for note, scope in zip(notes, ("재백궁", "관록궁", "잘 맞는 상대의 결", "다음 대운까지의 10년 변곡점")):
        assert scope in note, scope
    # Paid copy sells reflection, never health or accident forecasts.
    for word in ("건강", "질병", "사고", "수명"):
        assert word not in premium, word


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
    assert "정밀 풀이" not in note.group(1)
    assert "가설 가격" not in report
    assert 'if (note) note.hidden = false' in flow


def test_one_summary_card_prices_each_tier_once_above_its_choice():
    # Issue #18: one card, not a priced card per topic. Two tiers, each priced once.
    premium = index_section(read("index.html"), "premium-interest")
    assert premium.count('class="premium-summary"') == 1
    assert 'class="premium-card"' not in premium and 'class="premium-grid"' not in premium
    card = premium[premium.index('class="premium-summary"'):]
    assert premium.count("9,900") == 1 and premium.count("3,900") == 1
    assert premium.count("가설 가격") == 2 and "가설 가격 · 판매 준비 중" in card
    topics = card[card.index('class="premium-topics"'):]
    assert card.index('id="premium-price"') < card.index('class="premium-topics"')
    assert "한 주제 정밀 풀이 · 주제당 3,900원" in topics and "5종 · 가설 가격" in topics
    chips = re.findall(r'<button type="button" class="premium-chip" data-premium-interest="([^"]+)" '
                       r'data-premium-label="([^"]+)"[^>]*>([^<]+)</button>', card)
    assert [theme for theme, _, _ in chips] == list(THEMES)
    assert [label for _, label, _ in chips] == list(CHIP_LABELS)
    for theme, label, text in chips:
        assert label == text
        assert f'id="premium-status-{theme}"' in card


def test_chips_match_the_labels_the_client_and_server_accept():
    from harujido_web import metrics
    assert metrics.PREMIUM_THEMES == set(THEMES)
    declared = re.search(r"const PREMIUM_THEMES = new Set\(\[([^\]]+)\]\)", read("app.js")).group(1)
    assert set(re.findall(r'"(\w+)"', declared)) == set(THEMES)
    assert metrics.PRODUCT_SAMPLES == set(PRICES)


def test_preview_card_links_to_the_single_topic_sample():
    html = read("index.html")
    premium = index_section(html, "premium-interest")
    assert premium.count('href="/samples#sample-question"') == 1
    assert premium.index('id="premium-outline"') < premium.index('href="/samples#sample-question"')
    assert html.count("3,900") == 1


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


def test_sample_preview_reads_one_paragraph_then_stops_at_the_boundary():
    article = article_blocks(read("samples.html"))["precise_topic_v1"]
    assert toc_states(article) == ["free", "locked", "locked", "locked", "locked"]
    assert re.findall(r'class="toc-item-title">([^<]+)</span>', article) == COMPREHENSIVE_TITLES
    assert article.count('class="toc-state is-free">미리보기') == 2 and article.count("잠김") >= 4
    report = report_block(article)
    free, *locked = report_chapters(report)
    assert free[0] == "free" and all(state == "locked" for state, _ in locked)
    assert free[1].count("<p") == free[1].count('<p class="lh-multi">') == 1
    assert "첫 대운은" in free[1]
    boundary = report.index("여기까지 무료")
    assert report.index('data-chapter-state="free"') < boundary < report.index('data-chapter-state="locked"')
    assert report.count('class="free-boundary"') == 1
    assert '돈·일·관계와 다음 대운, 12개월 흐름의 해석은 정밀 풀이에서' in report
    # Locked chapters keep their titles and one-line scope, never a body.
    for _, locked_text in locked:
        assert "<blockquote>" not in locked_text
        assert "chapter-preview" in locked_text
        assert len(re.sub(r"<[^>]+>", "", locked_text).strip()) < 200


def test_home_and_samples_show_the_same_representative_product():
    # Issue #20 acceptance 3: the precise report has the same name, outline and price.
    home = index_section(read("index.html"), "premium-interest")
    article = article_blocks(read("samples.html"))["precise_topic_v1"]
    name = "종합 정밀 풀이"
    assert name in home and f">{name}</h3>" in article
    home_titles = re.findall(r'class="premium-toc-title">([^<]+)</span>', home)
    sample_titles = re.findall(r'class="toc-item-title">([^<]+)</span>', article)
    assert home_titles == sample_titles and len(home_titles) == 5
    home_notes = re.findall(r'<span class="premium-toc-note">([^<]+)</span>', home)
    sample_notes = re.findall(r'이 장에서 다루는 것 · ([^<]+)</p>', article)
    assert home_notes[1:] == sample_notes
    assert re.findall(r'<span class="toc-item-note">([^<]+)</span>', article) == home_notes
    assert "9,900원" in home and "판매 준비 중" in home
    assert "9,900원" in article and EXPERIMENT_NOTICE in article
    samples = read("samples.html")
    for retired in ("12,900", "19,900", "내 사용설명서", "대화집", "네 관점"):
        assert retired not in samples, retired


def test_sample_paragraph_matches_the_pdf_and_omits_the_rest():
    from test_harujido_new_year_pdf import pdf

    article = article_blocks(read("samples.html"))["precise_topic_v1"]
    kicker = re.search(r'<p class="report-kicker">([^<]+)</p>', article).group(1)
    assert "1992-03-08 09:15 양력 · 여성 · 한국 시간 · 기준 연도 2027년" in kicker
    profile = {"birth_date": "1992-03-08", "birth_time": "09:15", "gender": "female",
               "timezone": "Asia/Seoul", "birth_calendar": "solar"}
    bundle = pdf.assemble_new_year_report(profile, year=2027, allow_partial=True)
    pdf_page = pdf._dayun(bundle)
    assert bundle["dayun"]["current_index"] is not None
    first = re.search(r'<p>([^<]+)</p>', pdf_page).group(1)
    free = report_chapters(report_block(article))[0][1]
    paragraphs = re.findall(r'<p class="lh-multi">(.*?)</p>', free, flags=re.S)
    assert paragraphs == [first]
    report_text = html_unescape(re.sub(r"<[^>]+>", "", report_block(article)))
    for locked in (*bundle["dayun"]["summary"][1:], bundle["dayun"]["interpretation"], bundle["dayun"]["reflection"]):
        assert locked and locked not in report_text


def test_comprehensive_sample_links_to_the_single_topic_sample():
    html = read("samples.html")
    articles = article_blocks(html)
    report = report_block(articles["precise_topic_v1"])
    offer = re.search(r'<p class="sample-question-offer[^"]*">(.*?)</p>', report, flags=re.S).group(1)
    assert 'href="#sample-question"' in offer and "준비하고 있어요" not in offer and "3,900" not in offer
    strip = re.search(r'<nav[^>]*id="sample-price-strip"[^>]*>(.*?)</nav>', html, flags=re.S).group(1)
    assert "한 주제 3,900원" in strip and "종합 9,900원" in strip and "판매 전" in strip
    assert 'href="#sample-question"' in strip and 'href="#sample-precise"' in strip
    ids = set(re.findall(r'\bid="([^"]+)"', html))
    fragments = set(re.findall(r'href="#([^"]+)"', html))
    assert fragments <= ids, sorted(fragments - ids)
    assert 'href="#sample-question"' in offer
    assert report.index("여기까지 무료") < report.index("sample-question-offer")


def test_single_topic_card_lists_five_topics_the_outline_and_a_preview():
    question = article_blocks(read("samples.html"))["single_question_v1"]
    assert 'id="sample-question"' in question and ">한 주제 정밀 풀이</h3>" in question
    topics = re.findall(r"<li><strong>([^<]+)</strong>", question)
    assert topics == ["연애운", "금전운", "일·진로", "공부·준비", "질문 하나 (맞춤 고민)"]
    assert "각 3,900원" in question and "주제당 <strong" in question
    outline = question[question.index('aria-label="한 주제 풀이 목차"'):]
    assert re.findall(r"<li>([^<]+)</li>", outline[:outline.index("</ul>")]) == TOPIC_TITLES
    assert 'data-sample-open="single_question_v1"' in question
    sample = report_block(question)
    chapters = re.findall(r'<section class="sample-chapter"[^>]*>(.*?)</section>', sample, flags=re.S)
    assert len(chapters) == 2
    assert all('<p class="lh-multi">' in chapter for chapter in chapters)
    assert set(re.findall(r"<h3[^>]*>([^<]+)</h3>", sample)) <= set(TOPIC_TITLES)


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
def test_no_countdown_stars_certainty_or_worry_wording_sells_the_product(name):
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
    store = app.extensions["harujido_store"]

    def forbidden(*_args, **_kwargs):
        pytest.fail("The public notice must only read the static document")

    monkeypatch.setattr(store, "connect", forbidden)
    client = app.test_client()
    for path in ("/terms", "/terms/"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.mimetype == "text/html"
        assert "Set-Cookie" not in response.headers
        assert client.get_cookie("harujido_session") is None
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["X-Frame-Options"] == "DENY"
    assert client.get("/terms").get_data(as_text=True).count('id="privacy"') == 1


def test_the_client_fills_only_the_pdf_preview_from_the_matching_chart_and_resets_it():
    app_js = read("app.js")
    assert "function drawPremiumIntro" in app_js and "syncPremiumOutline" not in app_js
    assert 'intro.rule_version === "premium-intro-v2"' in app_js
    assert 'intro.basis === ""' in app_js and "paragraphs.length === 1" in app_js
    # Check the integrated view itself. Other views also fetch charts.
    integrated = app_js[app_js.index("async function loadIntegratedView("):app_js.index("async function loadView(")]
    assert re.search(r"\bawait fetchChart\(\w+, !!cachedReport\)", integrated)
    assert "if (chart === cachedTiming) drawPremiumIntro(chart);" in integrated
    assert "renderChart(chart, checkedDay, {visible:false});" in integrated
    assert "verifyReadingPair(report, chart)" in integrated
    assert "verifyReadingPair(result, chart)" in integrated
    chart = app_js[app_js.index("function drawChart("):app_js.index("function drawMonth(")]
    clear = app_js[app_js.index("function clearResults("):app_js.index("const CHART_PAGES")]
    assert "drawPremiumIntro(result);" in chart and "drawPremiumIntro(null);" in clear
    # Use text nodes and keep the paid fields outside the renderer.
    body = app_js[app_js.index("function drawPremiumIntro"):app_js.index("async function recordPremiumInterest")]
    assert "innerHTML" not in body and 'reportElement("p", "", intro.paragraphs[0])' in body
    assert "interpretation" not in body and "reflection" not in body


def test_docs_state_the_boundary_and_the_notice_rules():
    spec = (DOCS / "HARUJIDO_PRODUCT_SPEC.md").read_text(encoding="utf-8")
    design = (DOCS / "WEB_DESIGN.md").read_text(encoding="utf-8")
    for text in ("무료/유료 경계와 결제 고지", "여기까지 무료", "잠김", "카운트다운", "별점", "/terms"):
        assert text in spec, text
    for text in ("무료/유료 경계와 결제 신뢰", "여기까지 무료", "잠김", "카운트다운", "별점"):
        assert text in design, text


def test_the_checks_cover_the_boundary():
    premium = (Path(__file__).resolve().parents[1] / "scripts/check_harujido_web_premium_interest_browser.py").read_text(encoding="utf-8")
    samples = (Path(__file__).resolve().parents[1] / "scripts/check_harujido_web_product_samples_browser.py").read_text(encoding="utf-8")
    for source in (premium, samples):
        assert "여기까지 무료" in source and "잠김" in source
