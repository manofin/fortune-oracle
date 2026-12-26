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
SAMPLES = {"precise_topic_v1", "single_question_v1"}
CONTENT_NOTICE = "풀이 내용에 대한 관심만 기록해요."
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


def test_home_replaces_paid_card_with_single_line_2027_notice():
    html = read("index.html")
    premium = index_section(html, "premium-interest")
    assert 'id="premium-jump"' not in html
    assert 'id="new-year-notice-link"' in premium and 'href="/2027"' in premium
    assert "2027 신년 리포트" in premium and "무료 키워드와 미리보기" in premium
    assert not re.search(r"[0-9,]+원", premium)
    for retired in ("종합 정밀 풀이", "한 주제 정밀 풀이", "data-premium-interest", "여기까지 무료", "잠김", "미리보기 ↓"):
        assert retired not in premium, retired
    assert 'href="/2027"' in html and "3,900" not in html and "9,900" not in html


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
    assert 'const note = $("reading-toc-note");' in flow
    assert 'note.hidden = false;' in flow
    assert '지금 리포트 · 전 장 무료' in flow


def test_chips_match_the_labels_the_client_and_server_accept():
    from harujido_web import metrics
    assert metrics.PREMIUM_THEMES == set(THEMES)
    assert metrics.PRODUCT_SAMPLES == SAMPLES | {"new_year_2027_v1"}


def test_samples_keep_notices_and_the_single_topic_link():
    samples = read("samples.html")
    assert 'href="#sample-question"' in samples
    assert 'href="/terms"' in samples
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


def test_samples_keep_the_same_representative_outline_without_pricing():
    article = article_blocks(read("samples.html"))["precise_topic_v1"]
    assert ">종합 정밀 풀이</h3>" in article
    sample_titles = re.findall(r'class="toc-item-title">([^<]+)</span>', article)
    assert sample_titles == COMPREHENSIVE_TITLES
    sample_notes = re.findall(r'이 장에서 다루는 것 · ([^<]+)</p>', article)
    assert len(sample_notes) == 4
    assert re.findall(r'<span class="toc-item-note">([^<]+)</span>', article)[1:] == sample_notes
    assert "9,900원" not in article and CONTENT_NOTICE in article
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
    assert "한 주제 풀이" in strip and "종합 풀이" in strip and 'href="/2027"' in strip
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
    assert "3,900" not in question and "주제당" not in question
    outline = question[question.index('aria-label="한 주제 풀이 목차"'):]
    assert re.findall(r"<li>([^<]+)</li>", outline[:outline.index("</ul>")]) == TOPIC_TITLES
    assert 'data-sample-open="single_question_v1"' in question
    sample = report_block(question)
    chapters = re.findall(r'<section class="sample-chapter"[^>]*>(.*?)</section>', sample, flags=re.S)
    assert len(chapters) == 2
    assert all('<p class="lh-multi">' in chapter for chapter in chapters)
    assert set(re.findall(r"<h3[^>]*>([^<]+)</h3>", sample)) <= set(TOPIC_TITLES)


def test_sample_feedback_keeps_notices_without_suggesting_a_price():
    articles = article_blocks(read("samples.html"))
    assert articles.keys() == SAMPLES
    for product, article in articles.items():
        offer, interest = article.split('<div class="interest-row">')
        assert "판매 준비 중" in offer and f'data-sample-open="{product}"' in offer
        assert "가설 가격" not in article and "sp-price-" not in article
        assert f'id="sp-note-{product}">{CONTENT_NOTICE}</p>' in interest
        assert f'data-sample-interest="{product}" aria-describedby="sp-note-{product} ' in interest
        for link in NOTICE_LINKS:
            assert f'href="{link}"' in article, (product, link)
        assert "결제 기능이 없어" in article


@pytest.mark.parametrize("name", ["index.html", "samples.html", "terms.html", "new-year.html", "concern-preview.html"])
def test_no_countdown_stars_certainty_or_worry_wording_sells_the_product(name):
    html = read(name)
    for word in FORBIDDEN:
        assert word not in html, (name, word)
    assert not re.search(r"(?i)(countdown|timer|rating|star-score)", html), name


def test_public_notice_page_states_every_required_item_without_guessing():
    html = read("terms.html")
    for anchor in ("terms", "refund", "business", "privacy"):
        assert f'id="{anchor}"' in html
    for text in ("이용약관", "환불 조건", "취소·환불 규정과 청약철회", "사업자 정보", "개인정보 처리"):
        assert text in html
    for article_num in range(1, 9):
        assert f"제{article_num}조(" in html
    for legal_text in (
        "3영업일 이내",
        "영업일 기준 3~5일",
        "법정 지연이자",
        "미성년자",
        "중복 결제",
        "전자상거래법 시행령 제6조",
        "계약 또는 청약철회 기록 5년",
        "대금결제 및 재화 등의 공급 기록 5년",
        "소비자 불만 또는 분쟁처리 기록 3년",
        "표시·광고 기록 6개월",
    ):
        assert legal_text in html, legal_text
    assert "판매 개시 전에 이 페이지와 결제 화면에 게시합니다" not in html
    # Nothing is being sold yet, so no amount is charged and no business number is invented.
    assert "결제 기능이 없어 어떤 금액도 청구되지 않습니다" in html
    assert "가설 가격" not in html and "14,900" not in html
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


def test_the_client_keeps_chart_preview_validation_and_resets_state():
    app_js = read("app.js")
    assert "function validPremiumIntro" in app_js and "syncPremiumOutline" not in app_js
    assert 'intro.rule_version === "premium-intro-v2"' in app_js
    assert 'intro.basis === ""' in app_js and "paragraphs.length === 1" in app_js
    integrated = app_js[app_js.index("async function loadIntegratedView("):app_js.index("async function loadView(")]
    assert re.search(r"\bawait fetchChart\(\w+, !!cachedReport\)", integrated)
    assert "renderChart(chart, checkedDay, {visible:false});" in integrated
    assert "verifyReadingPair(report, chart)" in integrated
    assert "verifyReadingPair(result, chart)" in integrated


def test_business_footer_and_mail_order_number_boundary(tmp_path):
    import secrets
    from harujido_web import create_app
    from test_harujido_web import PUBLIC_PRIVACY_CONFIG

    all_pages = ("/", "/2027", "/samples", "/terms", "/privacy", "/invite/", "/preview/concern")
    policy_links = (
        '<a href="/terms">이용약관</a> · '
        '<a href="/terms#refund">취소·환불 규정</a> · '
        '<a href="/terms#business">사업자 정보</a> · '
        '<a href="/privacy">개인정보 처리방침</a>'
    )

    # Unset business info keeps footer clean and preserves pre-sale /terms list.
    plain_app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                            "WEB_STORE": str(tmp_path / "plain.sqlite3"), "COOKIE_SECURE": False,
                            "CONCERN_PREVIEW_ENABLED": True,
                            "MAIL_ORDER_NUMBER": "", "SUPPORT_PHONE": ""})
    plain_client = plain_app.test_client()
    for path in all_pages:
        html = plain_client.get(path).get_data(as_text=True)
        assert 'class="footer-business"' not in html
        assert "통신판매업 신고번호" not in html or path == "/terms"
        footer = html.split("<footer", 1)[1].split("</footer>", 1)[0]
        if path == "/terms":
            assert '<a href="/privacy">개인정보 처리방침</a>' in footer
            assert 'href="/terms' not in footer
        else:
            assert policy_links in footer, path
    plain_terms = plain_client.get("/terms").get_data(as_text=True)
    assert '<dl class="business-details">' not in plain_terms
    assert "판매 전 확정" in plain_terms

    # Public config with only existing privacy keys (MAIL_ORDER_NUMBER unset or blank)
    # keeps footer business lines hidden and preserves the pre-sale /terms list, while /privacy stays intact.
    for extra in ({}, {"MAIL_ORDER_NUMBER": ""}, {"MAIL_ORDER_NUMBER": "", "SUPPORT_PHONE": "02-0000-0000"}):
        public_without_mail_order = create_app({
            "TESTING": True, "SECRET_KEY": secrets.token_hex(32),
            "WEB_STORE": str(tmp_path / "public-no-mail.sqlite3"), "COOKIE_SECURE": True,
            "PUBLIC_ORIGIN": "https://harujido.example.test",
            "CONCERN_PREVIEW_ENABLED": True,
            "MAIL_ORDER_NUMBER": "", "SUPPORT_PHONE": "",
            **PUBLIC_PRIVACY_CONFIG,
            **extra,
        })
        no_mail_client = public_without_mail_order.test_client()
        for path in ("/", "/2027", "/samples", "/terms", "/invite/", "/preview/concern"):
            resp = no_mail_client.get(path, base_url="https://harujido.example.test")
            assert resp.status_code == 200
            assert resp.headers["Cache-Control"] == "no-store"
            assert "Set-Cookie" not in resp.headers
            html = resp.get_data(as_text=True)
            assert 'class="footer-business"' not in html
            assert PUBLIC_PRIVACY_CONFIG["OPERATOR_BUSINESS_INFO"] not in html
            assert "02-0000-0000" not in html
        terms_fallback = no_mail_client.get("/terms", base_url="https://harujido.example.test").get_data(as_text=True)
        assert '<dl class="business-details">' not in terms_fallback
        assert "판매 전 확정" in terms_fallback
        privacy_resp = no_mail_client.get("/privacy", base_url="https://harujido.example.test")
        assert privacy_resp.status_code == 200
        privacy_html = privacy_resp.get_data(as_text=True)
        assert PUBLIC_PRIVACY_CONFIG["OPERATOR_BUSINESS_INFO"] in privacy_html
        assert 'class="footer-business"' not in privacy_html

    # Configured env without SUPPORT_PHONE shows partial badge and missing-item note on /terms#business.
    partial = create_app({
        "TESTING": True, "SECRET_KEY": secrets.token_hex(32),
        "WEB_STORE": str(tmp_path / "biz-partial.sqlite3"), "COOKIE_SECURE": True,
        "PUBLIC_ORIGIN": "https://harujido.example.test",
        "CONCERN_PREVIEW_ENABLED": True,
        **PUBLIC_PRIVACY_CONFIG,
        "OPERATOR_BUSINESS_INFO": "가상상점 · 대표 가상인 <script>",
        "MAIL_ORDER_NUMBER": "2099-가상구-0001",
        "SUPPORT_PHONE": "",
    })
    partial_client = partial.test_client()
    for path in all_pages:
        resp = partial_client.get(path, base_url="https://harujido.example.test")
        assert resp.status_code == 200
        assert "Set-Cookie" not in resp.headers
        html = resp.get_data(as_text=True)
        assert 'class="footer-business"' in html, path
        assert "통신판매업 신고번호 2099-가상구-0001" in html, path
        assert "가상상점 · 대표 가상인 &lt;script&gt;" in html, path
        assert "대표전화" not in html, path
        assert "<script>" not in html, path
    partial_terms = partial_client.get("/terms", base_url="https://harujido.example.test").get_data(as_text=True)
    assert '<dl class="business-details">' in partial_terms
    assert "일부 항목 보완 예정" in partial_terms
    assert "미기재 — PG 심사 전 입력 예정" in partial_terms
    assert "미기재 항목" in partial_terms

    # Complete env including SUPPORT_PHONE shows 운영 기준 badge, removes 미기재 항목 note, and escapes phone.
    complete = create_app({
        "TESTING": True, "SECRET_KEY": secrets.token_hex(32),
        "WEB_STORE": str(tmp_path / "biz-complete.sqlite3"), "COOKIE_SECURE": True,
        "PUBLIC_ORIGIN": "https://harujido.example.test",
        "CONCERN_PREVIEW_ENABLED": True,
        **PUBLIC_PRIVACY_CONFIG,
        "OPERATOR_BUSINESS_INFO": "가상상점 · 대표 가상인",
        "MAIL_ORDER_NUMBER": "2099-가상구-0001",
        "SUPPORT_PHONE": "02-0000-0000 <b>",
    })
    complete_client = complete.test_client()
    for path in all_pages:
        resp = complete_client.get(path, base_url="https://harujido.example.test")
        assert resp.status_code == 200
        assert "Set-Cookie" not in resp.headers
        html = resp.get_data(as_text=True)
        assert 'class="footer-business"' in html, path
        assert "대표전화 02-0000-0000 &lt;b&gt;" in html, path
        assert "02-0000-0000 <b>" not in html, path
    complete_terms = complete_client.get("/terms", base_url="https://harujido.example.test").get_data(as_text=True)
    business_section = complete_terms.split('id="business"', 1)[1].split("</section>", 1)[0]
    assert "운영 기준" in business_section
    assert "일부 항목 보완 예정" not in business_section
    assert "미기재 항목" not in business_section
    assert "위 사업자 정보는 서비스 하단과 결제 화면에서도 동일하게 확인할 수 있습니다." in business_section
    assert "02-0000-0000 &lt;b&gt;" in business_section

    # Public origin rejects placeholder/corrupted HARUJIDO_WEB_MAIL_ORDER_NUMBER and HARUJIDO_WEB_SUPPORT_PHONE.
    for key in ("MAIL_ORDER_NUMBER", "SUPPORT_PHONE"):
        for bad in ("TODO", "미기재", "판매 전 확정", "일부 항목 보완 예정", "   ",
                    "02-0000-0000\n", "02-0000-0000HARUJIDO_WEB_SECRET=x"):
            with pytest.raises(RuntimeError, match=f"HARUJIDO_WEB_{key}"):
                create_app({
                    "TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                    "WEB_STORE": str(tmp_path / "bad.sqlite3"), "COOKIE_SECURE": True,
                    "PUBLIC_ORIGIN": "https://harujido.example.test",
                    "MAIL_ORDER_NUMBER": "", "SUPPORT_PHONE": "",
                    **PUBLIC_PRIVACY_CONFIG,
                    key: bad,
                })

    # Local startup also rejects control characters or env artifacts in SUPPORT_PHONE.
    for bad in ("02-0000-0000\n", "02-0000-0000HARUJIDO_WEB_SECRET=x", "02-0000-0000HERMES_SETTING"):
        with pytest.raises(RuntimeError, match="Corrupted Harujido environment settings: HARUJIDO_WEB_SUPPORT_PHONE"):
            create_app({
                "TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                "WEB_STORE": str(tmp_path / "bad-local.sqlite3"), "COOKIE_SECURE": False,
                "PUBLIC_ORIGIN": "",
                "MAIL_ORDER_NUMBER": "",
                "SUPPORT_PHONE": bad,
            })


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
    assert "여기까지 무료" in samples and "잠김" in samples
    assert "/2027" in premium and "new-year-notice-link" in premium
    assert "여기까지 무료" in premium and "잠김" in premium
