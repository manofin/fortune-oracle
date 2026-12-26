"""The 2027 campaign, one-shot keyword and isolated sample receipts."""
from dataclasses import replace
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
import re

from PIL import Image
import pytest

from test_harujido_new_year_pdf import pdf
from test_harujido_web import PROFILE, app, session
from harujido_web import service
from metrics_report import read_counts, read_experiment

API = "/api/2027/keyword"
ORIGIN = "http://localhost"
REPORT = "new_year_2027_v1"
DATE = {"birth_date": pdf.SAMPLES[0][1]["birth_date"]}


def test_one_price_three_printed_pages_and_no_customer_data(app):
    client = app.test_client()
    for path in ("/", "/samples", "/samples/", "/terms", "/privacy"):
        page = client.get(path).text
        # The home introduces the same report at the same price; the other pages show no price.
        assert set(re.findall(r"[\d,]+00원", page)) == ({"14,900원"} if path == "/" else set())
        if path in ("/", "/samples"):
            assert 'href="/2027"' in page
    page = client.get("/2027").text
    assert re.findall(r"[\d,]+원", page) == ["14,900원", "14,900원"]
    assert page.count("14,900원") == 2
    assert "15쪽 PDF" in page and "14,900원 · 판매 준비 중" in page
    assert "가설 가격" not in page
    assert "지금은 결제 기능이 없어 청구되지 않아요" in page
    scope = re.search(r'<p class="offer-scope">(.*?)</p>', page, flags=re.S).group(1)
    for detail in ("출생시각", "성별", "대운 진행 방향", "출생지 시간대", "단건 디지털 PDF", "정기결제 아님",
                   "90일간", "열람 개시 전 7일 이내 전액 환불", "계산 오류·시스템 장애"):
        assert detail in scope, detail
    assert "출생지 정보" not in scope
    assert re.findall(r'data-sample-interest="([^"]+)"', page) == [REPORT]
    for anchor in ("refund", "terms", "business", "privacy"):
        assert f'href="/terms#{anchor}"' in page
    # The answer names what the page and the PDF really give, and claims no accuracy over a chatbot.
    question = re.search(r'<section class="year-question".*?</section>', page, flags=re.S).group(0)
    for detail in ("챗GPT에 사주를 물어보는 것과 무엇이 다른가요?", "잘못 계산할 수 있어요", "정해진 규칙으로 계산한 간지",
                   "힘을 모을 때와 점검할 때", "15쪽 PDF", "캘린더 파일"):
        assert detail in question, detail
    assert not re.search(r"정확|틀려|틀립|진태양시|천체력|용신", question)
    assert "좋은 달, 나쁜 달로 나누지 않아요." in page
    assert DATE["birth_date"] not in page and "2002년 9월 14일" not in page
    assert re.findall(r'/assets/2027/thumb-(\d+)\.webp', page) == ["11", "1", "2"]
    assert re.findall(r'<img src="/assets/2027/page-(\d+)\.webp"', page) == ["11", "1", "2"]
    assert re.findall(r'<section class="sheet\s*" id="([^"]+)"', page) == ["timing", "cover", "overview"]
    assert re.findall(r'id="pick-(\d+)" name="preview-page" checked', page) == ["11"]
    assert re.findall(r'alt="서준 님의 신년 리포트 (\d+)쪽', page) == ["11", "1", "2"]
    assert "서준 님께" in page and "다온" not in page
    assert page.index('id="sheet-11"') < page.index('class="month-intro"') < page.index('src="/assets/2027/page-11.webp"')
    assert page.count('class="period-card"') == 6 and 'class="month-table"' not in page
    files = {f"{prefix}-{n}.webp" for n in (1, 2, 11) for prefix in ("thumb", "page")}
    assets = Path(__file__).resolve().parents[1] / "web/harujido_web/static/2027"
    assert {p.name for p in assets.iterdir()} == files | {f"text-{n}.html" for n in (1, 2, 11)}
    for name in files:
        response = client.get(f"/assets/2027/{name}")
        assert response.mimetype == "image/webp"
        with Image.open(BytesIO(response.data)) as image:
            assert image.size == ((1488, 2105) if name.startswith("page") else (387, 548))
            image.load()
    assert client.get("/assets/2027/page-8.webp").status_code == 404
    assert client.get("/assets/new-year.html").status_code == 404
    assert not client.get_cookie("harujido_session")


def test_free_preview_and_personal_report_reference_the_printed_pages(app):
    page = app.test_client().get("/2027").text
    comparison = page.split('<dl class="report-comparison"', 1)[1].split("</dl>", 1)[0]
    assert page.index('class="report-comparison"') < page.index('<details class="year-preview"')
    assert re.findall(r"<dt>(.*?)</dt>", comparison) == ["무료 키워드", "무료 예시", "유료 PDF", "달력 파일"]
    assert "눈여겨볼 한 달과 해 볼 일 한 가지" in comparison

    # Compare the claims to the printed order, including the sample shared on the web.
    profile = dict(pdf.SAMPLES)["sample-02-seojun"]
    assert profile["birth_date"] not in page and "1987년 11월 22일" not in page
    assert profile["birth_time"] not in page
    bundle = pdf.assemble_new_year_report(profile, allow_partial=True)
    document = pdf.render_new_year_html(bundle)
    sheets = re.findall(r'<section class="sheet[^"]*" id="([^"]+)"[^>]*>(.*?)</section>', document, re.S)
    assert len(sheets) == 15
    pages = {name: i for i, (name, _) in enumerate(sheets, 1)}
    content = dict(sheets)
    assert "<table" in content["dayun"] and "십성" in content["dayun"]
    assert "월별 개인화 점검 / 실천" in content["months"]
    assert "입춘부터 다음 입춘 전날까지" in content["months"]
    assert "결정을 앞두고 한 번 더 살펴볼 때를 골랐어요." in page
    # The transcript on the web is the printed sheet, word for word.
    printed = re.search(r'<section class="sheet\s*" id="timing">(.*?)</section>', page, re.S)[1]
    assert printed.split() == content["timing"].split()
    assert content["worksheet"].count("돌아볼 날짜와 기록") == 4
    preview = "·".join(str(pages[key]) for key in ("timing", "cover", "overview"))
    assert f"가상 인물 서준 님의 {preview}쪽" in comparison
    assert f"대운표({pages['dayun']}쪽)" in comparison
    assert f"힘을 모을 때와 점검할 때({pages['timing']}쪽)" in comparison
    assert f"매달·분기 실천({pages['months']}·{pages['worksheet']}쪽)" in comparison


def test_keyword_uses_pdf_year_without_saving_or_replacing_a_profile(app):
    client = app.test_client()
    headers = {**session(client), "Origin": ORIGIN}
    bundle = pdf.assemble_new_year_report(pdf.SAMPLES[0][1], allow_partial=True)
    annual = bundle["seun"]
    month, = [m for m in bundle["monthly"]["months"] if any(c.kind == "일지 합" for c in m["contacts"])]
    assert (month["start_date"], month["end_date"]) == ("2027-04-05", "2027-05-05")
    for saved in (False, True):
        if saved:
            assert client.put("/api/profile", headers=headers, json=PROFILE).status_code == 200
        before = client.get("/api/session").json
        response = client.post(API, json=DATE, headers=headers)
        assert response.status_code == 200 and response.headers["Cache-Control"] == "no-store"
        result = response.json
        assert result.keys() == {"ok", "computed", "keyword", "question", "basis"}
        assert result["ok"] is result["computed"] is True
        assert annual["seun"]["ten_god"] in result["basis"]
        assert result["keyword"] == "芽 움트기"
        assert result["question"].startswith("2027년 4월 5일부터 5월 5일까지는 ")
        assert month["term"] in result["basis"] and "육합" in result["basis"]
        assert all(m["practice"] not in response.text for m in annual["months"])
        assert all(annual[k] not in response.text for k in ("interpretation", "reflection", "caution"))
        other = client.post(API, json={"birth_date": "1992-03-08"}, headers=headers).json
        assert result["keyword"] != other["keyword"] and result["question"] != other["question"]
        assert client.get("/api/session").json == before
    with app.extensions["harujido_store"].connect() as db:
        dump = "\n".join(db.iterdump())
    for value in (DATE["birth_date"], "1992-03-08", result["question"], result["keyword"]):
        assert value not in dump
    assert {r["event"] for r in read_counts(app.config["WEB_STORE"])} == {"visit", "profile_saved"}


def test_each_keyword_has_one_sentence_and_a_personal_solar_month():
    # Twelve consecutive birthdays span all branches, including two repeated day stems.
    rows = [service.new_year_keyword({"birth_date": f"1990-02-{day:02d}"}) for day in range(1, 13)]
    assert len({row["keyword"] for row in rows}) == 10
    assert {row["keyword"] for row in rows} == {kw for kw, _ in service._YEAR_KEYWORDS.values()}
    assert len({row["question"].split("까지는 ")[0] for row in rows}) == 12
    for row in rows:
        assert re.fullmatch(r"[\u3400-\u9FFF\uF900-\uFAFF] [가-힣]+", row["keyword"]), row["keyword"]
        assert re.fullmatch(r"202[78]년 \d+월 \d+일부터 (?:2028년 )?\d+월 \d+일까지는 [^?？.!]+요\.", row["question"])
        assert "육합" in row["basis"] and "한국 시간" in row["basis"]
    assert rows[0]["keyword"] == rows[10]["keyword"]
    assert rows[0]["question"].startswith("2027년 4월 5일부터 5월 5일까지는 ")
    assert rows[10]["question"].startswith("2027년 6월 6일부터 7월 6일까지는 ")
    # The solar year ends in 2028. 입동 is Nov 8 in Korea, Nov 7 in the raw UTC+8 bridge.
    assert rows[3]["question"].startswith("2028년 1월 6일부터 2월 3일까지는 ")
    assert "소한부터 입춘 전날까지" in rows[3]["basis"]
    assert rows[4]["question"].startswith("2027년 12월 7일부터 2028년 1월 5일까지는 ")
    assert rows[5]["question"].startswith("2027년 11월 8일부터 12월 6일까지는 ")
    assert "입동부터 대설 전날까지" in rows[5]["basis"]


def test_keyword_does_not_guess_a_period_if_korean_dates_are_unavailable(app, monkeypatch):
    def missing_dates(_):
        raise ValueError("solar calendar unavailable")

    monkeypatch.setattr(service, "localize_seun", missing_dates)
    client = app.test_client()
    response = client.post(API, headers={**session(client), "Origin": ORIGIN}, json=DATE)
    assert response.status_code == 503 and response.json["computed"] is False
    assert not {"keyword", "question", "basis"}.intersection(response.json)


def test_keyword_rejects_conflicting_month_pillars_and_shifted_solar_terms(app, monkeypatch, tmp_path):
    monkeypatch.setenv("HARUJIDO_EPHEMERIS_PATH", str(tmp_path / "absent.bsp"))
    chart = service.calculate_bazi_from_profile(service.validate_birth(DATE), reference_date="2027-02-06")
    raw = chart.seun
    months = [dict(m) for m in raw["months"]]
    months[2]["pillar"], months[3]["pillar"] = months[3]["pillar"], months[2]["pillar"]

    def shifted(instant):
        return (datetime.fromisoformat(instant) + timedelta(days=365)).isoformat()

    wrong_branches = {**raw, "months": months}
    wrong_year = {**raw, "next_start_at": shifted(raw["next_start_at"]),
                  "months": [{**m, "start_at": shifted(m["start_at"])} for m in raw["months"]]}
    client = app.test_client()
    headers = {**session(client), "Origin": ORIGIN}
    for seun in (wrong_branches, wrong_year):
        monkeypatch.setattr(service, "calculate_bazi_from_profile", lambda *a, **kw: replace(chart, seun=seun))
        response = client.post(API, headers=headers, json=DATE)
        assert response.status_code == 503 and response.json["computed"] is False
        assert not {"keyword", "question", "basis"}.intersection(response.json)


def test_keyword_boundary_rejects_invalid_data_before_calculation(app, monkeypatch):
    client = app.test_client()
    assert client.post(API, json=DATE).status_code == 401
    headers = session(client)
    assert client.post(API, headers=headers, json=DATE).status_code == 403
    assert client.post(API, headers={**headers, "Origin": "https://other.example"}, json=DATE).status_code == 403
    assert client.post(API, headers={"Origin": ORIGIN}, json=DATE).status_code == 403
    headers["Origin"] = ORIGIN
    monkeypatch.setattr(service, "calculate_bazi_from_profile", lambda *a, **kw: pytest.fail("Unexpected calculation"))
    for bad in ({}, [], {"birth_date": "1990-02-29"}, {"birth_date": "2100-12-31"},
                {"birth_date": 19901231}, {**DATE, "name": "private"}, {**DATE, "birth_time": "10:20"}):
        response = client.post(API, json=bad, headers=headers)
        assert response.status_code == 400 and response.json["computed"] is False
        assert DATE["birth_date"] not in response.text and "private" not in response.text


def test_uncertain_chart_and_revocation_do_not_yield_a_keyword(app, monkeypatch):
    client = app.test_client()
    headers = {**session(client), "Origin": ORIGIN}
    real = service.calculate_bazi_from_profile(service.validate_birth(DATE), reference_date="2027-02-06")
    for chart in (replace(real, eight_char={"day": ""}), replace(real, seun=None),
                  replace(real, seun={**real.seun, "pillar": "甲子"})):
        monkeypatch.setattr(service, "calculate_bazi_from_profile", lambda *a, **kw: chart)
        response = client.post(API, headers=headers, json=DATE)
        assert response.status_code == 503 and response.json["computed"] is False
        assert "keyword" not in response.json

    def revoke(*_args, **_kwargs):
        app.extensions["harujido_store"].delete(client.get_cookie("harujido_session").value)
        return real

    monkeypatch.setattr(service, "calculate_bazi_from_profile", revoke)
    result = client.post(API, headers=headers, json=DATE)
    assert result.status_code == 401 and "keyword" not in result.json


def test_year_interest_is_separate_from_old_examples_and_profile_metrics(app):
    client = app.test_client()
    headers = {**session(client), "Origin": ORIGIN}

    def send(event, view=REPORT, **extra):
        return client.post("/api/events", headers=headers, json={"event": event, "view": view, **extra})

    assert send("product_sample_viewed", "precise_topic_v1").status_code == 202
    assert send("product_sample_interest").status_code == 409
    assert send("product_sample_viewed").status_code == 202
    assert send("product_sample_interest", "single_question_v1").status_code == 409
    assert send("product_sample_interest", **DATE).status_code == 400
    assert send("product_sample_interest", price=14900).status_code == 400
    assert send("premium_interest").status_code == 400
    assert send("product_sample_interest").status_code == 202
    assert send("product_sample_interest").status_code == 202
    state = client.get("/api/session").json
    assert state["interest"]["product_sample_interest"] == [REPORT] and not state["profile"]
    summary = read_experiment(app.config["WEB_STORE"], "2026-10-28", "2026-10-28", "abcdef1")
    assert summary["product_sample_interest"] == {REPORT: 1}
    assert summary["product_click_to_view"][REPORT]["views"] == 1
