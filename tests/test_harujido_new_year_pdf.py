"""Offline annual report coverage using local chart bridges and Python PDF fixtures."""
import importlib.util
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
    return pdf.assemble_new_year_report(profile, integrated_report_fn=pdf.build_integrated_report)


@pytest.mark.parametrize("name,profile", pdf.SAMPLES, ids=[name for name, _ in pdf.SAMPLES])
def test_synthetic_adult_samples(name, profile):
    bundle = pdf.assemble_new_year_report(profile, integrated_report_fn=pdf.build_integrated_report)
    output = pdf.render_new_year_html(bundle)
    assert profile["display_name"] in output
    assert set(bundle["eight_char"]) == {"year", "month", "day", "time"}
    assert len(bundle["dayun"]["cycles"]) == 12
    assert sum(c["is_current"] for c in bundle["dayun"]["cycles"]) == 1
    assert bundle["ziwei"]["status"] == "ready"
    assert len(bundle["ziwei"]["palaces"]) == 12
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
    for month in report["months"]:
        assert month["practice"] in html


def test_cover_cross_summary_privacy_and_notices(bundle):
    html = pdf.render_new_year_html(bundle)
    profile = bundle["profile"]
    assert profile["birth_date"] not in html and profile["birth_time"] not in html
    assert all(word in html for word in pdf.REQUIRED)
    assert all(word not in html for word in pdf.FORBIDDEN)
    assert "http://" not in html and "https://" not in html
    assert "file://" in html and ".woff2" in html
    mark = re.search(r"<svg\b.*?</svg>", html, re.S)[0]
    assert re.findall(r'stroke="(#[a-f0-9]{6})"', mark) == [
        "#2e4b7c", "#3f9a6c", "#d6513c", "#b4841f", "#7d8794",
    ]
    assert re.search(r'<span class="cross-pole" data-method="bazi">‘[^’]+’</span>', html)
    raw = pdf.render_new_year_html(bundle, include_raw_birth=True)
    assert profile["birth_date"] in raw and profile["birth_time"] in raw
    assert pdf.validate_html_report(raw, profile, raw_birth_allowed=True)["raw_birth_allowed"]
    with pytest.raises(ValueError, match="원문"):
        pdf.validate_html_report(raw, profile)


def test_unknown_clock_keeps_honest_limits():
    profile = {"birth_date": "1990-06-15", "birth_time": "13:37", "unknown_time": True, "gender": "male"}
    bundle = pdf.assemble_new_year_report(profile, integrated_report_fn=pdf.build_integrated_report)
    assert bundle["profile"]["birth_time"] == ""
    assert set(bundle["eight_char"]) == {"year", "month", "day"}
    assert bundle["dayun"]["status"] == bundle["ziwei"]["status"] == "insufficient_input"
    html = pdf.render_new_year_html(bundle)
    assert "<th scope=\"col\">시주</th>" not in html
    assert bundle["ziwei"]["reason"] in html
    assert "13:37" not in html
    assert len(bundle["seun"]["months"]) == 12


def test_korean_lunar_leap_month_with_shichen():
    profile = dict(birth_date="2001-04-02", birth_time="14:00", birth_time_precision="shichen",
                   gender="female", birth_calendar="lunar", birth_leap_month=True, timezone="한국 시간")
    bundle = pdf.assemble_new_year_report(profile, integrated_report_fn=pdf.build_integrated_report)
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
        pdf.assemble_new_year_report(profile, ephemeris=target, integrated_report_fn=integrated)
    assert os.environ["HARUJIDO_EPHEMERIS_PATH"] == previous
    monkeypatch.delenv("HARUJIDO_EPHEMERIS_PATH")
    with pytest.raises(RuntimeError):
        pdf.assemble_new_year_report(profile, ephemeris=target, integrated_report_fn=integrated)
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
