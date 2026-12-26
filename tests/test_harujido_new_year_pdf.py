"""Offline annual report coverage using local chart bridges and Python PDF fixtures."""
from copy import deepcopy
import importlib.util
from html import escape
from itertools import combinations
import os
from pathlib import Path
import re
import zlib

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/build_harujido_new_year_pdf.py"
SPEC = importlib.util.spec_from_file_location("harujido_new_year_pdf", SCRIPT)
pdf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pdf)

@pytest.fixture(autouse=True)
def no_astronomy(monkeypatch, tmp_path):
    monkeypatch.setenv("HARUJIDO_EPHEMERIS_PATH", str(tmp_path / "absent.bsp"))


@pytest.fixture
def bundle():
    _, profile = pdf.SAMPLES[0]
    return pdf.assemble_new_year_report(profile, allow_partial=True)


def sheet(html, name):
    return re.search(rf'<section\b[^>]* id="{name}">(.*?)</section>', html, re.S)[1]


@pytest.mark.parametrize("name,profile", pdf.SAMPLES, ids=[name for name, _ in pdf.SAMPLES])
def test_synthetic_adult_samples(name, profile):
    bundle = pdf.assemble_new_year_report(profile, allow_partial=True)
    output = pdf.render_new_year_html(bundle)
    assert profile["display_name"] in output
    assert set(bundle["eight_char"]) == {"year", "month", "day", "time"}
    assert len(bundle["dayun"]["cycles"]) == 12
    assert sum(c["is_current"] for c in bundle["dayun"]["cycles"]) == 1
    assert "<h2>현재 대운과 인생의 위치</h2>" in sheet(output, "dayun")
    assert bundle["ziwei"]["status"] == "ready"
    assert len(bundle["ziwei"]["palaces"]) == 12
    assert output.count('<section class="sheet') == 15
    board = sheet(output, "ziwei-board")
    assert board.count("data-branch=") == 12 and "<button" not in board
    assert "2027년 유년" in board and output.index(board) < output.index(sheet(output, "ziwei-year"))
    annual = sheet(output, "ziwei-year")
    assert all(term in annual for term in ("2027-03-01", "丁未", "화록", "화권", "화과", "화기", "대한 사화", "홍란", "천희"))
    assert annual.count("필수 배치") == min(3, sum(r["status"] == "detected" for r in bundle["ziwei"]["formations"]["rules"]))
    assert pdf.validate_html_report(output, profile)["external_urls"] == 0
    if name == "sample-01-daon":
        assert bundle["ziwei"]["palaces"][0]["is_empty"]
        counts = bundle["elements"].values()
        assert list(counts).count(max(counts)) >= 2
        assert "명궁 공궁" in output


def test_annual_span_and_actions(bundle):
    report = bundle["seun"]
    annual = report["seun"]
    assert bundle["reference_date"] == "2027-02-04"
    assert (annual["pillar"], annual["start_date"], annual["end_date"]) == (
        "丁未", "2027-02-04", "2028-02-03",
    )
    assert len(report["months"]) == 12
    assert report["months"][0]["start_date"] == annual["start_date"]
    assert report["months"][-1]["end_date"] == annual["end_date"]
    assert all(row["practice"] == pdf.MONTH_PRACTICE[row["ten_god"]] for row in report["months"])
    html = pdf.render_new_year_html(bundle)
    assert "<dt>세운</dt>" in html and "<dt>월운</dt>" in html
    assert "출생 성향만 다루므로" not in html
    months = sheet(html, "months")
    assert "같은 십성이 다시 오는 달은 앞선 달의 실천을 점검하고 이어 가도록 연결했습니다." in months
    assert ("앞서 살펴본 타고난 성향과 달리, 이 장에서는 사주 대운과 세운을 바탕으로 "
            "2027년의 흐름을 읽습니다.") in months
    assert "이 화면" not in html
    rows = re.findall(r"<tr><td>.*?</tr>", months, re.S)
    assert len(rows) == 12
    first = {}
    followups = []
    for month, row in zip(report["months"], rows, strict=True):
        god = month["ten_god"]
        assert months.count(escape(pdf.MONTH_PRACTICE[god])) == 1
        if god in first:
            first_month = f"{int(first[god]['start_date'].split('-')[1])}월"
            expected = pdf.MONTH_FOLLOWUP[god].format(month=first_month)
            followups.append(expected)
        else:
            first[god] = month
            expected = pdf.MONTH_PRACTICE[god]
        assert f"<td>{escape(expected)}<br>" in row
    assert [text.split("에 ", 1)[0] for text in followups] == ["2월", "3월"]
    assert set(pdf.MONTH_FOLLOWUP) == set(pdf.MONTH_PRACTICE)
    actions = [re.search(r"</span> \d+월에는 ([^<]+)", row)[1] for row in rows]
    assert len(set(actions)) == 12


def test_timing_sheet_states_its_rule_and_the_year_of_january(bundle):
    page = sheet(pdf.render_new_year_html(bundle), "timing")
    assert page.count("<li") == 12 and page.count("’28 1월") == 1 and "<li>1월" not in page
    assert page.count('class="period-card"') == len(bundle["timing"])
    assert "태어난 날과 대운의 아래 글자가 이달과 육합·충을 이룰 때, 태어난 날과 이달이 같은 글자로 겹칠 때" in page
    assert "태어난 날의 글자가 든 삼합을 이달 글자가 완성할 때예요." in page
    assert "사건이나 결과를 예측하지 않아요." in page


@pytest.mark.parametrize("birth_date,clock,gender,year,text", (
    ("1990-02-17", "12:00", "male", 2027, "해당하는 달이 모두 점검할 때와 겹쳐, 근거를 그쪽에 함께 적었어요."),
    ("2002-02-21", "02:00", "male", 2027, ""),
    ("1980-09-16", "", "unknown", 2028, "내 사주와 글자가 맞닿는"),
))
def test_timing_and_actions_on_charts_found_in_review(birth_date, clock, gender, year, text):
    profile = dict(birth_date=birth_date, birth_time=clock, unknown_time=not clock, gender=gender, timezone="Asia/Seoul")
    bundle = pdf.assemble_new_year_report(profile, year=year, allow_partial=True)
    assert text in sheet(pdf.render_new_year_html(bundle), "timing")
    assert len({month["action"] for month in bundle["monthly"]["months"]}) == 12


def test_output_files_must_not_overwrite_each_other(tmp_path, capsys):
    path = str(tmp_path / "report.pdf")
    with pytest.raises(SystemExit):
        pdf.main(["--birth-date", "1990-06-15", "--unknown-time", "--output", path, "--calendar-out", path])
    assert "서로 다른 경로" in capsys.readouterr().err and not list(tmp_path.iterdir())


def test_calendar_option_writes_the_marked_months_only(tmp_path, monkeypatch, bundle):
    monkeypatch.setattr(pdf, "render_pdf_from_html", lambda html, path, **_: path.write_bytes(b"pdf"))
    monkeypatch.setattr(pdf, "validate_pdf_bytes", lambda *_, **__: {})
    first, second = tmp_path / "a.ics", tmp_path / "b.ics"
    for path in (first, second):
        pdf._report_files(bundle, tmp_path / "report.pdf", calendar_out=path)
    text = first.read_bytes().decode()
    assert text.count("BEGIN:VEVENT") == len(bundle["timing"])
    uids = [set(re.findall("UID:(.*)", path.read_bytes().decode())) for path in (first, second)]
    assert not uids[0] & uids[1]
    assert bundle["profile"]["birth_date"].replace("-", "") not in text


def _assert_personal_pages_differ(left, right):
    months_left, months_right = (sheet(html, "months") for html in (left, right))
    summary_pattern = r"월운 접점</h3><p>(.*?)</p>"
    assert re.search(summary_pattern, months_left)[1] != re.search(summary_pattern, months_right)[1]
    monthly = [re.findall(r'<span class="month-contact">(.*?)</span> \d+월에는 ([^<]+)', html)
               for html in (months_left, months_right)]
    assert [len(rows) for rows in monthly] == [12, 12]
    paired_months = list(zip(*monthly, strict=True))
    assert sum(label_a != label_b for (label_a, _), (label_b, _) in paired_months) >= 4
    assert sum(action_a != action_b for (_, action_a), (_, action_b) in paired_months) >= 4
    cards = [re.findall(r'<div class="worksheet">.*?</h3>(.*?)<div class="grid">', sheet(html, "worksheet"), re.S)
             for html in (left, right)]
    assert [len(rows) for rows in cards] == [4, 4]
    assert all(a != b for a, b in zip(*cards, strict=True))
    questions = [[re.search(r"<p>([^<]+\?)</p>", card)[1] for card in report] for report in cards]
    assert all(a != b for a, b in zip(*questions, strict=True))
    prompts = [[question.split("에 비춰 볼 때, ", 1)[1] for question in report] for report in questions]
    assert sum(a != b for a, b in zip(*prompts, strict=True)) >= 3


def test_same_day_stem_different_day_branch_and_dayun_differs_on_pages_9_and_10():
    synthetic_geng = (
        dict(birth_date="1990-06-04", birth_time="11:15", gender="female"),
        dict(birth_date="1986-05-26", birth_time="08:24", gender="female"),
    )
    profiles = [*(profile for _, profile in pdf.SAMPLES), *synthetic_geng]
    bundles = [pdf.assemble_new_year_report(profile, allow_partial=True) for profile in profiles]
    assert [b["eight_char"]["day"] for b in bundles] == ["乙酉", "乙亥", "庚申", "庚子", "庚午"]
    cycles = [next(c["pillar"] for c in b["dayun"]["cycles"] if c["is_current"]) for b in bundles]
    assert cycles[:2] == ["丙午", "丁未"]
    assert cycles[3] != cycles[4]
    outputs = [pdf.render_new_year_html(b) for b in bundles]
    for left, right in [*combinations(outputs[:3], 2), tuple(outputs[3:])]:
        _assert_personal_pages_differ(left, right)
    assert "일지 酉 충 3월" in outputs[0] and "일지 亥 충 5월" in outputs[1]
    assert "대운 합(육합)" in sheet(outputs[0], "months")
    assert "대운 중첩(간지·십성)" in sheet(outputs[1], "months")
    assert "삼합 금 동참" in sheet(outputs[0], "months")
    assert "삼합 목 완성" in sheet(outputs[1], "months")
    focus = [[quarter["focus"]["calendar_month"] for quarter in b["monthly"]["quarters"]] for b in bundles[:2]]
    assert focus == [[3, 7, 9, 12], [2, 5, 8, 1]]


@pytest.mark.parametrize("profile", [
    dict(birth_date="2003-01-24", birth_time="06:00", gender="female"),
    dict(birth_date="2003-11-20", unknown_time=True),
])
def test_quarter_focus_outranks_empty_months(profile):
    bundle = pdf.assemble_new_year_report(profile, allow_partial=True)
    monthly = bundle["monthly"]
    assert monthly["months"][6]["calendar_month"] == 8
    assert monthly["months"][6]["contacts"] == []
    focus = monthly["quarters"][2]["focus"]
    assert (focus["calendar_month"], focus["pillar"], focus["contacts"][0].kind) == (9, "己酉", "일지 동지")
    worksheet = sheet(pdf.render_new_year_html(bundle), "worksheet")
    assert "3분기 집중 구간 · 9월(백로 己酉)" in worksheet
    if profile.get("unknown_time"):
        spring_focus = monthly["quarters"][1]["focus"]
        assert (spring_focus["calendar_month"], spring_focus["contacts"][0].kind) == (5, "삼합")
        assert "대운" not in worksheet


def test_kst_boundaries_from_bridge_fallback(bundle):
    months = bundle["seun"]["months"]
    assert bundle["seun"]["source"] == "lunar-javascript"
    assert months[0]["term"] == "입춘" and months[0]["start_kst"] == "2027-02-04 10:46"
    assert months[8]["term"] == "한로" and months[8]["end_date"] == "2027-11-07"
    assert months[9]["term"] == "입동" and months[9]["start_date"] == "2027-11-08"
    assert months[9]["start_kst"] == "2027-11-08 00:38"
    assert months[-1]["term"] == "소한" and months[-1]["end_date"] == "2028-02-03"
    html = pdf.render_new_year_html(bundle)
    body = sheet(html, "months")
    assert "양력 기간 (KST)" in body and "11-08 00시 38분" in body
    assert "lunar-javascript 절기표를 한국 시간으로 환산했습니다." in body
    assert "2027-11-07" in sheet(html, "worksheet") and "2027-11-08" in sheet(html, "worksheet")


def test_solar_term_clock_format_is_independent_of_birth_time():
    stamps = []
    for clock in ("10:46", "10:47"):
        profile = dict(birth_date="1990-06-15", birth_time=clock, gender="female")
        bundle = pdf.assemble_new_year_report(profile, allow_partial=True)
        months = sheet(pdf.render_new_year_html(bundle), "months")
        assert clock not in months
        stamps.append(re.findall(r'<span class="dates">(\d{2}-\d{2} \d{2}시 \d{2}분)</span>', months))
    assert len(stamps[0]) == 12 and stamps[0][0] == "02-04 10시 46분"
    assert stamps[0] == stamps[1]


def test_calculation_scope_appears_only_on_basis_sheet(bundle):
    html = pdf.render_new_year_html(bundle)
    assert html.count(pdf.SCOPE_MARK) == 1
    basis = sheet(html, "basis")
    assert pdf.SCOPE_MARK in basis
    chapters = [chapter for chapter in bundle["integrated"]["chapters"] if chapter["group"] == "themes"]
    assert len(chapters) == 4
    for chapter in chapters:
        evidence, _, scope = chapter["basis"].partition(pdf.SCOPE_MARK)
        assert evidence and escape(evidence.strip()) in sheet(html, chapter["id"])
        assert all(escape(part) in basis for part in scope.strip().removesuffix(".").split(" / "))


def test_cover_cross_summary_privacy_and_notices(bundle):
    html = pdf.render_new_year_html(bundle)
    profile = bundle["profile"]
    assert profile["birth_date"] not in html and profile["birth_time"] not in html
    assert all(word in html for word in pdf.REQUIRED)
    assert html.count("날짜는 사주 기준") == 1
    assert re.search(r"\(한국 시간\)\s*<br>날짜는 사주 기준</p>", sheet(html, "cover"))
    assert all(word not in html for word in pdf.FORBIDDEN)
    assert "http://" not in html and "https://" not in html
    assert "file://" in html and ".woff2" in html
    assert html.count('class="cover-emblem"') == 1
    assert '<span class="cover-emblem" aria-hidden="true"></span>' in sheet(html, "cover")
    emblem = pdf.STATIC / "icons/compass-full-light.svg"
    assert emblem.is_file() and emblem.as_uri() in html
    assert re.search(r'<span class="cross-pole" data-method="bazi">‘[^’]+’</span>', html)
    toc = re.search(r'<nav class="toc card".*?</nav>', sheet(html, "cover"), re.S)[0]
    assert "이 리포트의 구성" in toc and "1부 성향" in toc and "2부 시기" in toc
    assert re.findall(r"<li>(.*?)</li>", toc) == [
        "한눈에 보기", "원국 요약", "자미두수 12궁 명반", "자미두수 유년과 격국", "기질", "관계", "일과 공부", "돈과 시간",
        "현재 대운", "힘을 모을 때와 점검할 때", "2027년 12개월 흐름", "분기별 실천 메모", "계산 근거", "용어와 한계",
    ]
    assert re.findall(r'<section class="sheet chapter"[^>]*>.*?<h2>(.*?)</h2>', html, re.S) == [
        "기질", "관계", "일과 공부", "돈과 시간",
    ]
    raw = pdf.render_new_year_html(bundle, include_raw_birth=True)
    assert profile["birth_date"] in raw and profile["birth_time"] in raw
    assert pdf.validate_html_report(raw, profile, raw_birth_allowed=True)["raw_birth_allowed"]
    with pytest.raises(ValueError, match="원문"):
        pdf.validate_html_report(raw, profile)


def test_natal_support_is_below_the_main_reading_and_never_duplicated(bundle, monkeypatch):
    from test_harujido_integrated_boundary import build, complete_cards

    integrated = build(monkeypatch, complete_cards())
    html = pdf.render_new_year_html({**bundle, "integrated": integrated})
    heading = "<h3>출생 차트 기준 보조 시선</h3>"
    for section, last in (("overview", "년의 읽기"), ("temperament", "실천 제안"), ("basis", "서양 점성술")):
        content = sheet(html, section)
        assert content.count(heading) == 1
        main, support = content.split(heading)
        assert last in main and 'data-method="western"' in main
        for method in ("vedic", "qimen"):
            assert f'data-method="{method}"' not in main
            assert support.count(f'class="badge" data-method="{method}"') == 1
    for chapter in integrated["chapters"]:
        if chapter["group"] != "themes":
            continue
        content = sheet(html, chapter["id"])
        for method in ("vedic", "qimen"):
            cards = [b for b in chapter["paragraph_blocks"] if b["system"] == method]
            assert content.count(f'class="method" data-method="{method}"') == len(cards)
            for card in cards:
                assert escape(card["text"]) in content.partition(heading)[2]


def test_worksheet_rechecks_majority_even_for_older_chapter_blocks(bundle):
    def with_count(peak):
        result = deepcopy(bundle["integrated"])
        for chapter in result["chapters"]:
            if chapter["group"] == "themes":
                chapter["paragraph_blocks"][0].update(top_pole="structure", top_count=peak, system_count=5)
        return pdf.assemble_new_year_report(pdf.SAMPLES[0][1], allow_partial=True, integrated_report_fn=lambda _: result)

    divided, majority = with_count(2), with_count(3)
    assert "장에서 앞선" not in pdf._worksheet(divided)
    assert pdf._worksheet(divided).count("기질 장에서 살핀 평소 반응") == 4
    assert pdf._worksheet(majority).count("장에서 앞선 ‘꾸준함’") == 4
    assert pdf._months(divided) == pdf._months(majority)
    for a, b in zip(divided["monthly"]["quarters"], majority["monthly"]["quarters"], strict=True):
        assert {k: v for k, v in a.items() if k != "theme"} == {k: v for k, v in b.items() if k != "theme"}


def test_unknown_clock_keeps_honest_limits():
    profile = {"birth_date": "1990-06-15", "birth_time": "13:37", "unknown_time": True, "gender": "male"}
    bundle = pdf.assemble_new_year_report(profile, allow_partial=True)
    assert bundle["profile"]["birth_time"] == ""
    assert set(bundle["eight_char"]) == {"year", "month", "day"}
    assert bundle["dayun"]["status"] == bundle["ziwei"]["status"] == "insufficient_input"
    html = pdf.render_new_year_html(bundle)
    assert "<th scope=\"col\">시주</th>" not in html
    assert html.count('<section class="sheet') == 12
    assert "<li>돈과 시간</li>" not in sheet(html, "cover")
    assert 'id="resources"' not in html
    assert "계산 근거 없음" not in html
    assert "돈과 시간은 계산 근거가 없어 뺐어요." in sheet(html, "overview")
    assert "자미두수 12궁 명반" not in html
    assert bundle["ziwei"]["reason"] in html
    assert "13:37" not in html
    assert len(bundle["seun"]["months"]) == 12
    assert "출생 차트 기준 보조 시선" not in html
    cover = sheet(html, "cover")
    assert "해석 포함:" in cover and "해석 제외:" in cover
    assert "자미두수, 서양 점성술, 베딕 점성술, 기문둔갑 (출생시각 미상)" in cover
    assert "출생시각 미상으로 시주를 제외하고 생년·생월·생일 3주 기준으로 계산했습니다." in cover
    assert "<strong>사주 대운 미산출</strong> · 출생시각 미상" in cover
    assert "<li>사주 대운 미산출</li>" in cover
    assert "<li>현재 대운</li>" not in cover
    assert "<strong>현재 구간</strong> · 사주 대운" not in cover
    dayun = sheet(html, "dayun")
    assert "<h2>사주 대운 미산출</h2>" in dayun
    assert re.findall(r"<p>(.*?)</p>", dayun) == [bundle["dayun"]["reason"]]
    assert "이 장에서는 사주 세운을 바탕으로 2027년의 흐름을 읽습니다." in sheet(html, "months")
    assert "대운" not in sheet(html, "worksheet")
    assert "일지 亥" in sheet(html, "worksheet") and "보완 오행" in sheet(html, "worksheet")


def test_ready_dayun_outside_report_year_shows_timeline_without_current_cycle():
    profile = dict(birth_date="2025-05-17", birth_time="04:30", gender="female")
    bundle = pdf.assemble_new_year_report(profile, allow_partial=True)
    assert bundle["dayun"]["status"] == "ready"
    assert bundle["dayun"]["current_index"] is None
    html = pdf.render_new_year_html(bundle)
    cover, dayun = (sheet(html, name) for name in ("cover", "dayun"))
    assert "<strong>대운 표</strong> · 기준 연도 구간 밖(전체 대운 표 제공)" in cover
    assert "<li>대운 표 (기준 연도 밖)</li>" in cover
    assert "현재 구간" not in cover and "<li>현재 대운</li>" not in cover
    assert "<h2>사주 대운 표와 기준 연도</h2>" in dayun
    assert "2027년은 첫 대운 시작 전입니다." in dayun
    assert "2031년 11월에 시작하는 것으로 계산됩니다" in dayun
    assert "<table" in dayun and 'class="current"' not in dayun
    assert all(escape(line) in dayun for line in bundle["dayun"]["limits"])


def test_cover_discloses_missing_gender_and_ephemeris():
    bundle = pdf.assemble_new_year_report({"birth_date": "1990-06-15", "birth_time": "13:37"}, allow_partial=True)
    cover = sheet(pdf.render_new_year_html(bundle), "cover")
    assert "해석 제외:" in cover
    assert "자미두수 (성별 미입력)" in cover
    assert "서양 점성술, 베딕 점성술, 기문둔갑 (천체력 미연결)" in cover
    assert "<strong>사주 대운 미산출</strong> · 성별 미입력" in cover
    assert "<strong>현재 구간</strong> · 사주 대운" not in cover
    assert "3주 기준" not in cover


def test_unknown_clock_on_solar_term_boundary_only_claims_confirmed_pillars():
    bundle = pdf.assemble_new_year_report({"birth_date": "1990-06-06", "unknown_time": True}, allow_partial=True)
    assert set(bundle["eight_char"]) == {"year", "day"}
    html = pdf.render_new_year_html(bundle)
    assert html.count('<section class="sheet') == 11
    cover = sheet(html, "cover")
    assert "<li>일과 공부</li>" not in cover and "<li>돈과 시간</li>" not in cover
    assert 'id="work"' not in html and 'id="resources"' not in html
    assert "일과 공부, 돈과 시간은 계산 근거가 없어 뺐어요." in sheet(html, "overview")
    assert "출생시각 미상으로 시주를 제외했습니다." in cover
    assert "절기 경계가 겹쳐 확인된 년주·일주만으로 계산했습니다." in cover
    assert "3주 기준" not in cover


@pytest.mark.parametrize("profile,expected_pages", [
    ({"birth_date": "1990-06-15", "unknown_time": True, "gender": "male"}, 12),
    ({"birth_date": "1990-06-06", "unknown_time": True}, 11),
])
def test_report_files_validates_dynamic_partial_page_count(monkeypatch, tmp_path, profile, expected_pages):
    bundle = pdf.assemble_new_year_report(profile, allow_partial=True)
    rendered = {"pages": expected_pages}

    def fake_render(_html, pdf_path, *, preview_dir=None):
        pdf_path.write_bytes(_pdf_fixture(count=rendered["pages"], content=b"BT (ok) Tj ET"))
        return {"external_requests": 0}

    monkeypatch.setattr(pdf, "render_pdf_from_html", fake_render)
    qa = pdf._report_files(bundle, tmp_path / "partial.pdf")
    assert qa["passed"] is True and qa["pages"] == expected_pages

    rendered["pages"] = 13
    with pytest.raises(ValueError, match=f"{expected_pages}~{expected_pages}"):
        pdf._report_files(bundle, tmp_path / "wrong.pdf")


@pytest.mark.parametrize("date,leap,solar,label", [
    ("1987-08-23", False, "1987-10-15", "음력 1987년 8월 23일(양력 1987년 10월 15일)"),
    ("1987-06-01", True, "1987-07-26", "음력 1987년 윤6월 1일(양력 1987년 7월 26일)"),
])
def test_personal_cover_and_converted_dayun_match_solar(date, leap, solar, label):
    common = dict(birth_time="14:30", gender="female", timezone="Asia/Seoul")
    lunar = pdf.assemble_new_year_report(dict(common, birth_date=date, birth_calendar="lunar",
                                              birth_leap_month=leap), allow_partial=True)
    regular = pdf.assemble_new_year_report(dict(common, birth_date=solar), allow_partial=True)
    assert lunar["eight_char"] == regular["eight_char"]
    assert lunar["dayun"] == regular["dayun"] and lunar["dayun"]["status"] == "ready"
    redacted = pdf.render_new_year_html(lunar)
    assert "양력으로 바꿔 계산" in sheet(redacted, "basis")
    assert label not in redacted and "14:30" not in redacted
    personal = pdf.render_new_year_html(lunar, include_birth_date=True)
    assert label in sheet(personal, "cover") and personal.count(label) == 1
    assert "14:30" not in personal
    assert label in pdf.render_new_year_html(lunar, include_raw_birth=True)
    profile = lunar["profile"]
    with pytest.raises(ValueError, match="원문"):
        pdf.validate_html_report(personal, profile)
    for misplaced in (redacted, redacted.replace("</body>", f"<p>{label}</p></body>"),
                       personal.replace('id="cover"', 'id="other"')):
        with pytest.raises(ValueError, match="표지"):
            pdf.validate_html_report(misplaced, profile, birth_date_allowed=True)
    with pytest.raises(ValueError, match="표지"):
        pdf.validate_pdf_bytes(_pdf_fixture(), profile, birth_date_allowed=True)
    for extra in (date, solar, "14:30", label, label.partition("(")[0]):
        with pytest.raises(ValueError, match="원문"):
            pdf.validate_html_report(personal + extra, profile, birth_date_allowed=True)


def test_only_personal_pdf_allows_explicit_birth_date(tmp_path, monkeypatch, capsys):
    args = ["--include-birth-date"]
    with pytest.raises(SystemExit) as error:
        pdf.main([*args, "--samples-dir", str(tmp_path)])
    assert error.value.code == 2 and not list(tmp_path.iterdir())
    capsys.readouterr()

    def check_cover(bundle, output, **kwargs):
        assert kwargs["include_birth_date"] is True
        html = pdf.render_new_year_html(bundle, include_birth_date=True)
        assert "양력 1990년 6월 15일" in sheet(html, "cover")
        return {"passed": True}

    monkeypatch.setattr(pdf, "_report_files", check_cover)
    assert pdf.main([*args, "--birth-date", "1990-06-15", "--unknown-time", "--allow-partial",
                     "--output", str(tmp_path / "personal.pdf")]) == 0
    assert "1990" not in capsys.readouterr().out


def test_korean_lunar_leap_month_with_shichen():
    profile = dict(birth_date="2001-04-02", birth_time="14:00", birth_time_precision="shichen",
                   gender="female", birth_calendar="lunar", birth_leap_month=True, timezone="한국 시간")
    bundle = pdf.assemble_new_year_report(profile, allow_partial=True)
    normalized = bundle["profile"]
    assert normalized["birth_date"] == "2001-05-24"
    assert normalized["birth_date_input"] == profile["birth_date"]
    assert normalized["birth_time_precision"] == "shichen"
    assert normalized["timezone"] == "Asia/Seoul"
    html = pdf.render_new_year_html(bundle)
    assert "한국 음력 윤달" in html and "시진의 대표값" in html
    for value in (profile["birth_date"], normalized["birth_date"], profile["birth_time"]):
        with pytest.raises(ValueError, match="원문"):
            pdf.validate_html_report(html + value, profile)


@pytest.mark.parametrize("change", [
    {"birth_date": "2001-02-30"}, {"birth_time": "25:00"}, {"gender": "invalid"},
    {"timezone": "Nowhere/Invalid"}, {"birth_time_precision": "shichen", "birth_time": "12:17"},
    {"birth_date": "2001-05-01", "birth_calendar": "lunar", "birth_leap_month": True},
])
def test_invalid_profiles_are_rejected(change):
    def never_called(_):
        pytest.fail("invalid input reached the integrated engine")

    profile = {"birth_date": "1990-06-15", "birth_time": "13:37", **change}
    with pytest.raises(ValueError):
        pdf.assemble_new_year_report(profile, integrated_report_fn=never_called)


def test_ephemeris_path_scope_restores_environment_after_failure(monkeypatch, tmp_path):
    previous = str(tmp_path / "prior.bsp")
    target = tmp_path / "new.bsp"
    profile = {"birth_date": "1990-06-15", "unknown_time": True}
    monkeypatch.setenv("HARUJIDO_EPHEMERIS_PATH", previous)

    def integrated(normalized):
        assert normalized["timezone"] == "Asia/Seoul"
        assert os.environ["HARUJIDO_EPHEMERIS_PATH"] == str(target)
        raise RuntimeError("injected calculation error")

    with pytest.raises(RuntimeError):
        pdf.assemble_new_year_report(profile, ephemeris=target, integrated_report_fn=integrated, allow_partial=True)
    assert os.environ["HARUJIDO_EPHEMERIS_PATH"] == previous
    monkeypatch.delenv("HARUJIDO_EPHEMERIS_PATH")
    with pytest.raises(RuntimeError):
        pdf.assemble_new_year_report(profile, ephemeris=target, integrated_report_fn=integrated, allow_partial=True)
    assert "HARUJIDO_EPHEMERIS_PATH" not in os.environ


@pytest.mark.parametrize("injected,match", [
    ("\ufffd", r"U\+FFFD"),
    ("&#xFFFD;", r"U\+FFFD"),
    ('<img src="https://example.invalid/pixel">', "HTTP"),
    ('<img src="//example.invalid/pixel">', "HTTP"),
    ("<span>2002-</span><span>09-14</span>", "원문"),
    ("04&#58;30", "원문"),
    *[(word, "금지") for word in pdf.FORBIDDEN],
])
def test_html_qa_rejects_injected_content(bundle, injected, match):
    html = pdf.render_new_year_html(bundle)
    with pytest.raises(ValueError, match=match):
        pdf.validate_html_report(html.replace("</body>", injected + "</body>"), bundle["profile"])


def test_html_qa_requires_notices(bundle):
    html = pdf.render_new_year_html(bundle).replace("예측하지 않", "참고")
    with pytest.raises(ValueError, match="필수 고지"):
        pdf.validate_html_report(html, bundle["profile"])


@pytest.mark.parametrize("birth", [
    "1993년 6월 8일", "1993년 06월 08일", "1993.06.08", "1993.6.8",
    "<span>1993년</span> <span>6월 8일</span>",
])
def test_html_qa_rejects_localized_birth_date(bundle, birth):
    html = pdf.render_new_year_html(bundle).replace("</body>", f"<p>{birth}</p></body>")
    profile = pdf.SAMPLES[2][1]
    with pytest.raises(ValueError, match="원문"):
        pdf.validate_html_report(html, profile)
    assert pdf.validate_html_report(html, profile, raw_birth_allowed=True)["raw_birth_allowed"]


def test_birth_qa_respects_numeric_boundaries():
    profile = {"birth_date": "1993-06-08", "birth_time": "09:20"}
    pdf._check_text("2027년, 11993년 6월 8일, 11993.06.08, 1993.6.80, 109:20, 09:201",
                    profile, allow_birth=False)


LONG_SENTENCE = "기록을 시작하기 전에 이번 달에 관찰할 생활 장면을 하나 골라 보세요."


@pytest.mark.parametrize("sheets,match", [
    ([f"<p>{LONG_SENTENCE}</p>", "<table><tr><td>기록을 시작하기 전에\n"
      "<strong>이번 달에 관찰할 생활 장면을</strong> 하나 골라 보세요.</td></tr></table>"], "반복 블록 1개"),
    ([f"<p>{LONG_SENTENCE} 먼저 적어요.</p><ul><li>{LONG_SENTENCE} 다음에 확인해요.</li></ul>"],
     "반복 블록 0개, 반복 긴 문장 1개"),
    ([f"<div>{LONG_SENTENCE} {ending}</div>"
      for ending in ("먼저 적어요.", "다음에 확인해요.", "나중에 읽어요.")], "반복 블록 0개, 반복 긴 문장 1개"),
])
def test_html_qa_rejects_repeated_content(sheets, match):
    html = "<p>입춘 절기 교차 해석 예측하지 않음</p>" + "".join(
        f'<section class="sheet example">{body}</section>' for body in sheets
    )
    with pytest.raises(ValueError, match=match):
        pdf.validate_html_report(html, {})


def test_html_qa_allows_one_long_sentence_recurrence_on_another_sheet():
    html = ("<p>입춘 절기 교차 해석 예측하지 않음</p>"
            f'<section class="sheet"><p>{LONG_SENTENCE} 기록해요.</p></section>'
            f'<section class="sheet chapter"><p>{LONG_SENTENCE} 기록해요. 이어 가요.</p></section>')
    qa = pdf.validate_html_report(html, {})
    assert qa["repeated_blocks"] == qa["repeated_long_sentences"] == 0
    assert qa["repeated_short_sentences"] == 0


def test_html_qa_counts_only_repeated_short_prose_sentences():
    prose = "오늘 해 본 일을 한 줄로 적어 보세요."
    badges = '<span class="badge">사주</span><span class="badge extra">자미두수</span>'
    body = (f"<div>{badges}</div><table><tr><td>목</td></tr></table>"
            f"<p>기록해요. {prose}</p><p>{prose.removesuffix('.')}</p>")
    html = '<p>입춘 절기 교차 해석 예측하지 않음</p>' + f'<section class="sheet">{body}</section>' * 2
    parser = pdf._HTMLText()
    parser.feed(html)
    parser.close()
    assert all("사주 자미두수" in runs and "사주자미두수" not in runs for runs in parser.sheet_runs[1:])
    assert pdf.validate_html_report(html, {})["repeated_short_sentences"] == 1


def test_cli_requires_explicit_birth_time_choice(tmp_path, capsys):
    output = tmp_path / "report.pdf"
    with pytest.raises(SystemExit) as exc:
        pdf.main(["--birth-date", "1990-06-15", "--output", str(output)])
    assert exc.value.code == 2
    assert "--birth-time 또는 --unknown-time" in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize("clock_args,gender,notice", [
    (["--unknown-time"], "female", "출생시각 미상"),
    (["--birth-time", "13:37"], "unknown", "성별 미입력"),
    (["--birth-time", "13:37"], "female", "천체력 미연결"),
])
def test_api_and_cli_require_opt_in_for_partial_reports(tmp_path, capsys, monkeypatch, clock_args, gender, notice):
    output = tmp_path / "report.pdf"
    name, birth_date = "가상 독자", "1990-06-15"
    profile = dict(birth_date=birth_date, birth_time="13:37", display_name=name,
                   gender=gender, unknown_time=clock_args[0] == "--unknown-time")
    with pytest.raises(ValueError) as error:
        pdf.assemble_new_year_report(profile)
    assert str(error.value) == pdf.PARTIAL_REPORT_ERROR
    assert not any(value in str(error.value) for value in (name, birth_date, "13:37"))

    args = ["--birth-date", birth_date, *clock_args, "--gender", gender,
            "--display-name", name, "--output", str(output)]
    with pytest.raises(SystemExit) as exc:
        pdf.main(args)
    assert exc.value.code == 1
    captured = capsys.readouterr()
    assert captured.err.strip() == pdf.PARTIAL_REPORT_ERROR
    assert not any(value in captured.err + captured.out for value in (name, birth_date, "13:37"))
    assert not output.exists()

    def check_cover(bundle, path, **_):
        cover = sheet(pdf.render_new_year_html(bundle), "cover")
        assert "해석 제외:" in cover and notice in cover
        assert path == output
        return {"passed": True}

    monkeypatch.setattr(pdf, "_report_files", check_cover)
    assert pdf.main([*args, "--allow-partial"]) == 0
    assert '"passed": true' in capsys.readouterr().out


def test_strict_report_rejects_unavailable_ziwei_before_integrated_reading(monkeypatch):
    monkeypatch.setattr(pdf, "build_ziwei_report", lambda *_args, **_kwargs: {"status": "unavailable"})
    _, profile = pdf.SAMPLES[0]

    def never_called(_):
        pytest.fail("an unavailable Ziwei chart reached the integrated engine")

    with pytest.raises(ValueError) as error:
        pdf.assemble_new_year_report(profile, integrated_report_fn=never_called)
    assert str(error.value) == pdf.PARTIAL_REPORT_ERROR


def _flate(data):
    payload = zlib.compress(data)
    return f"<</Filter /FlateDecode /Length {len(payload)}>> stream\n".encode() + payload + b"\nendstream"


def _pdf_fixture(count=12, *, advertised=None, content=b"BT (2002-09-15 / 04:31) Tj ET", cmap=None):
    count_hint = count if advertised is None else advertised
    kids = " ".join(f"{n} 0 R" for n in range(6, 6 + count))
    objects = [b"<</Type /Catalog /Pages 2 0 R>>",
               f"<</Type /Pages /Count {count_hint} /Kids [{kids}]>>".encode(), _flate(content),
               b"<</Type /Font /Subtype /Type0 /ToUnicode 5 0 R>>" if cmap else
               b"<</Type /Font /Subtype /Type1 /BaseFont /Helvetica>>",
               _flate(cmap) if cmap else b"null"]
    for page in range(count):
        contents = "3 0 R" if page == 0 else "[]"
        objects.append(f"<</Type /Page /Parent 2 0 R /Resources <</Font <</F4 4 0 R>>>> /Contents {contents}>>".encode())
    data = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f"{number} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(data)
    data.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        data.extend(f"{offset:010} 00000 n \n".encode())
    data.extend(f"trailer\n<</Root 1 0 R /Size {len(objects) + 1}>>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(data)


def test_pdf_page_tree_and_range():
    _, profile = pdf.SAMPLES[0]
    assert pdf.validate_pdf_bytes(_pdf_fixture(), profile)["pages"] == 12
    with pytest.raises(ValueError, match="Count"):
        pdf.validate_pdf_bytes(_pdf_fixture(advertised=11), profile)
    for count in (9, 19):
        with pytest.raises(ValueError, match="허용 범위"):
            pdf.validate_pdf_bytes(_pdf_fixture(count), profile)
    for invalid in (b"", _pdf_fixture()[:-7]):
        with pytest.raises(ValueError, match="EOF"):
            pdf.validate_pdf_bytes(invalid, profile)


@pytest.mark.parametrize("content", [
    b"BT (2002-09-14) Tj ET",
    b"BT [(04) -12 (\\07230)] TJ ET",
])
def test_pdf_rejects_literal_leaks(content):
    _, profile = pdf.SAMPLES[0]
    document = _pdf_fixture(content=content)
    with pytest.raises(ValueError, match="원문"):
        pdf.validate_pdf_bytes(document, profile)
    assert pdf.validate_pdf_bytes(document, profile, raw_birth_allowed=True)["pages"] == 12


@pytest.mark.parametrize("term", ["UTC+8", "중국 표준시", "이 화면", "중국\n표준시"])
@pytest.mark.parametrize("encoded", [False, True], ids=["literal", "cid"])
def test_pdf_rejects_forbidden_terms(term, encoded):
    if encoded:
        target = term.encode("utf-16-be").hex().encode("ascii")
        cmap = b"1 beginbfchar\n<0001> <" + target + b">\nendbfchar"
        document = _pdf_fixture(content=b"BT /F4 10 Tf <0001> Tj ET", cmap=cmap)
    else:
        document = _pdf_fixture(content=b"BT (" + term.encode() + b") Tj ET")
    with pytest.raises(ValueError, match="금지 표현"):
        pdf.validate_pdf_bytes(document, {}, raw_birth_allowed=True)


@pytest.mark.parametrize("token,target,match", [(b"000B", b"0030", "원문"), (b"000C", b"FFFD", r"U\+FFFD")])
def test_pdf_decodes_chromium_cid_glyphs(token, target, match):
    cmap = (b"2 beginbfchar\n<0009> <003A>\n<" + token + b"> <" + target
            + b">\nendbfchar\n1 beginbfrange\n<0000> <0008> <0030>\nendbfrange")
    content = b"BT /F4 10 Tf [<00000004> 5 <00090003" + token + b">] TJ ET"
    with pytest.raises(ValueError, match=match):
        pdf.validate_pdf_bytes(_pdf_fixture(content=content, cmap=cmap), pdf.SAMPLES[0][1])


def test_pdf_checks_rendered_text_instead_of_glyph_code_or_metadata():
    cmap = b"1 beginbfrange\n<0430> <0431> [<C815> <BBF8>]\nendbfrange"
    content = b"% /Type /Page /Count 0\nBT /F4 10 Tf <04300431> Tj ET"
    assert pdf.validate_pdf_bytes(_pdf_fixture(content=content, cmap=cmap), pdf.SAMPLES[0][1])["pages"] == 12


def test_ziwei_true_solar_time_matches_web_chart():
    _, profile = pdf.SAMPLES[0]
    profile = dict(profile, birth_date="2020-07-01", birth_time="23:15")
    solar = dict(profile, use_true_solar_time=True, solar_longitude=128.5)
    civil = pdf.assemble_new_year_report(profile, allow_partial=True)
    corrected = pdf.assemble_new_year_report(solar, allow_partial=True)
    from harujido_web import service

    web = service.chart(solar)["ziwei"]
    assert corrected["ziwei"]["ming_branch"] == web["ming_branch"] != civil["ziwei"]["ming_branch"]
    assert corrected["ziwei"]["basis"] == web["basis"] != civil["ziwei"]["basis"]
    assert corrected["ziwei"]["limits"][:3] == web["limits"][:3]
    assert "true_solar_time" not in civil["ziwei"]["basis"]
    assert corrected["eight_char"]["time"] != civil["eight_char"]["time"]


@pytest.mark.parametrize("solar", [False, True])
@pytest.mark.parametrize("clock", ["23:00", "23:59"])
def test_late_zi_birth_time_passes_the_report_privacy_check(clock, solar):
    _, profile = pdf.SAMPLES[0]
    profile = dict(profile, birth_time=clock)
    if solar:
        profile.update(use_true_solar_time=True, solar_longitude=127)
    bundle = pdf.assemble_new_year_report(profile, allow_partial=True)
    output = pdf.render_new_year_html(bundle)
    pdf.validate_html_report(output, profile)
    assert "23:00" not in output and "23:59" not in output
