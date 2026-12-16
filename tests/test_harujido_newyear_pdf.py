"""MONEY-02: 2027 신년 리포트 builder (scripts/build_harujido_newyear_pdf.py).

Synthetic adult profiles only. Core tests use the real 사주·자미두수·대운·세운
engines and stub only the five-system eligibility where noted; the astronomy
test builds the full five-system document with a local DE440s kernel.
"""
import importlib.util
from pathlib import Path
import re

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/build_harujido_newyear_pdf.py"
spec = importlib.util.spec_from_file_location("harujido_newyear_pdf", SCRIPT)
newyear = importlib.util.module_from_spec(spec)
spec.loader.exec_module(newyear)

PROFILE = {"name": "하루", "birth_date": "1992-03-08", "birth_time": "09:15", "gender": "female",
           "timezone": "Asia/Seoul", "latitude": 37.57, "longitude": 126.98}


def partial_data(profile=None):
    return newyear.collect(dict(profile or PROFILE), year=2027, require_all_systems=False)


@pytest.mark.parametrize("change", [{"birth_time": ""}, {"unknown_time": True}, {"birth_time": None}])
def test_refuses_without_birth_time_and_never_echoes_input(change):
    profile = {**PROFILE, **change}
    if change.get("birth_time") is None and "birth_time" in change:
        profile.pop("birth_time")
    with pytest.raises(newyear.Refused) as caught:
        newyear.collect(profile)
    message = str(caught.value)
    assert "출생 시각" in message
    assert PROFILE["birth_date"] not in message and PROFILE["birth_time"] not in message


@pytest.mark.parametrize("gender", ["", "unknown", None])
def test_refuses_without_supported_gender(gender):
    with pytest.raises(newyear.Refused, match="성별"):
        newyear.collect({**PROFILE, "gender": gender})


def test_refuses_when_any_of_the_five_systems_was_not_computed(monkeypatch):
    real = newyear.build_integrated_report

    def without_vedic(profile):
        report = real(profile)
        for row in report["methods"]:
            if row["method"] == "vedic":
                row["used_in_reading"] = False
        return report

    monkeypatch.setattr(newyear, "build_integrated_report", without_vedic)
    with pytest.raises(newyear.Refused, match="베딕 점성술"):
        newyear.collect(PROFILE)


def test_period_part_is_the_2027_seun_and_its_twelve_solar_term_months():
    data = partial_data()
    seun = data["seun"]
    assert seun["seun"]["year"] == 2027 and seun["seun"]["pillar"] == "丁未"
    assert seun["seun"]["start_date"].startswith("2027-02-0")
    assert [m["label"] for m in seun["months"]][:2] == ["인월", "묘월"]
    markup = newyear.render_html(data)
    table = markup.split('class="grid rows months"', 1)[1].split("</table>", 1)[0]
    assert table.count("<tr>") == 13          # header + 12 months
    for term in newyear.MONTH_TERMS:
        assert f"<td>{term}<br>" in table
    current = next(c for c in data["dayun"]["cycles"] if c["is_current"])
    assert f'{current["start_year"]}–{current["end_year"]}' in markup


def test_document_keeps_nature_and_timing_apart_and_says_cross_reading():
    markup = newyear.render_html(partial_data())
    assert "1부 성향" in markup and "2부 시기" in markup
    assert "교차 해석" in markup and "교차 검증" not in markup.replace("검증이 아니에요", "")
    # Timing pages are 사주-only and carry its badge, never another system's.
    period = markup.split("<h2>지금의 대운</h2>", 1)[1].split("<h2>실천 기록장</h2>", 1)[0]
    assert "sys-bazi" in period
    assert not re.search(r"badge sys-(ziwei|western|vedic|qimen)", period)


def test_birth_date_and_time_never_appear_and_the_check_catches_a_leak():
    data = partial_data()
    markup = newyear.render_html(data)
    assert PROFILE["birth_date"] not in markup and PROFILE["birth_time"] not in markup
    assert newyear.check_document(markup, data) == []
    leaked = markup.replace("</body>", f"<p>{PROFILE['birth_date']}</p></body>")
    assert any("원문" in problem for problem in newyear.check_document(leaked, data))


def test_no_long_sentence_is_printed_twice_and_repeated_months_refer_back():
    data = partial_data()
    markup = newyear.render_html(data)
    _, repeated = newyear.repetition(markup)
    assert repeated == []
    gods = [m["ten_god"] for m in data["seun"]["months"]]
    assert len(set(gods)) < 12            # ten stems over twelve months always repeat
    for god in set(gods):
        assert markup.count(newyear.MONTH_PRACTICE[god]) == 1
    assert "의 실천을 이어서 해 보고" in markup
    planted = markup.replace("</body>", "<p>" + newyear.MONTH_PRACTICE[gods[0]] + "</p></body>")
    assert any("같은 문장" in problem for problem in newyear.check_document(planted, data))


def test_natal_table_prints_the_eight_characters_and_element_counts_summing_to_eight():
    data = partial_data()
    markup = newyear.render_html(data)
    for key in ("year", "month", "day", "time"):
        assert f'<td class="han">{data["pillars"][key]}</td>' in markup
    counts = [int(n) for n in re.findall(r"<td>[목화토금수] (\d+)</td>", markup)]
    assert len(counts) == 5 and sum(counts) == 8
    # The bridge omits an element with no count; the table prints 0 instead of failing.
    assert newyear.element_count({"목(木)": 3}, "금") == 0
    assert newyear.element_count({"목(木)": 3}, "목") == 3


def test_reader_name_is_escaped_and_length_limited():
    markup = newyear.render_html(partial_data({**PROFILE, "name": "<b>가상</b>"}))
    assert "&lt;b&gt;가상&lt;/b&gt; 님" in markup and "<b>가상</b>" not in markup
    with pytest.raises(newyear.Refused, match="이름"):
        newyear.collect({**PROFILE, "name": "가" * 21})


@pytest.mark.astronomy
def test_full_five_system_document_with_de440s():
    data = newyear.collect(dict(PROFILE), year=2027)
    assert data["missing"] == []
    markup = newyear.render_html(data)
    assert newyear.check_document(markup, data) == []
    for method in newyear.SYSTEMS:
        assert f"badge sys-{method}" in markup
    themes = markup.split("1부 성향 · 교차 해석")
    assert len(themes) == 5                # four theme chapters
