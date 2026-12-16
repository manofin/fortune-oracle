"""The 2027 campaign, one-shot keyword and isolated sample receipts."""
from dataclasses import replace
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
        assert not re.search(r"(?:3,?900|9,?900|14,?900)원", page)
        if path in ("/", "/samples"):
            assert 'href="/2027"' in page
    page = client.get("/2027").text
    assert re.findall(r"[\d,]+원", page) == ["14,900원", "14,900원"]
    assert "12쪽 PDF" in page and "판매 준비 중" in page and "청구되지 않음" in page
    assert re.findall(r'data-sample-interest="([^"]+)"', page) == [REPORT]
    for anchor in ("refund", "terms", "business", "privacy"):
        assert f'href="/terms#{anchor}"' in page
    assert DATE["birth_date"] not in page and "2002년 9월 14일" not in page
    assert re.findall(r'<img src="/assets/2027/page-(\d+).webp"', page) == ["1", "2", "9"]
    assert re.findall(r'<section class="sheet\s*" id="([^"]+)"', page) == ["cover", "overview", "months"]
    assert page.split('class="month-table"', 1)[1].split("</table>", 1)[0].count("<tr>") == 13
    files = {f"{prefix}-{n}.webp" for n in (1, 2, 9) for prefix in ("thumb", "page")}
    assets = Path(__file__).resolve().parents[1] / "web/harujido_web/static/2027"
    assert {p.name for p in assets.iterdir()} == files | {f"text-{n}.html" for n in (1, 2, 9)}
    for name in files:
        response = client.get(f"/assets/2027/{name}")
        assert response.mimetype == "image/webp"
        with Image.open(BytesIO(response.data)) as image:
            assert image.size == ((1488, 2105) if name.startswith("page") else (387, 548))
            image.load()
    assert client.get("/assets/2027/page-8.webp").status_code == 404
    assert client.get("/assets/new-year.html").status_code == 404
    assert not client.get_cookie("harujido_session")


def test_keyword_uses_pdf_year_without_saving_or_replacing_a_profile(app):
    client = app.test_client()
    headers = {**session(client), "Origin": ORIGIN}
    bundle = pdf.assemble_new_year_report(pdf.SAMPLES[0][1], allow_partial=True)
    annual = bundle["seun"]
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
        assert "다시 시작" == result["keyword"] and result["question"]
        assert all(annual[k] not in response.text for k in ("interpretation", "reflection", "caution"))
        other = client.post(API, json={"birth_date": "1992-03-08"}, headers=headers).json
        assert result["keyword"] != other["keyword"] and result["question"] != other["question"]
        assert client.get("/api/session").json == before
    with app.extensions["harujido_store"].connect() as db:
        dump = "\n".join(db.iterdump())
    for value in (DATE["birth_date"], "1992-03-08", result["question"], result["keyword"]):
        assert value not in dump
    assert {r["event"] for r in read_counts(app.config["WEB_STORE"])} == {"visit", "profile_saved"}


def test_day_stems_all_have_a_keyword_including_a_solar_term_date():
    prompts = [service.new_year_keyword({"birth_date": f"1990-02-{day:02d}"}) for day in range(1, 11)]
    assert len({row["keyword"] for row in prompts}) == 10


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
