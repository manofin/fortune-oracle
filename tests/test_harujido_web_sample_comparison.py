"""Issue #20: the /samples "같은 상황, 다른 사주" block is real engine output.

* the committed block equals a fresh run of the generator (``--check``),
* the sixteen compared items are calculated separately and all differ,
* the shared 세운/월운 pillar is explained by the different day masters,
* 계산값 / 전통 해석 / 성찰 제안 stay separate and attributed,
* no certainty, fear or hype wording, and no real-person data,
* the comparison chapter uses the existing free chart facts; the live preview
  comes from the PDF dayun summary.
"""
from html import unescape
import hashlib
import importlib.util
import re
from pathlib import Path

import pytest

from test_harujido_web import app  # noqa: F401  (pytest fixture)

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "web/harujido_web/static/samples.html"
SCRIPT = ROOT / "scripts/build_harujido_web_sample_comparison.py"

spec = importlib.util.spec_from_file_location("build_harujido_web_sample_comparison", SCRIPT)
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)

FORBIDDEN = ("반드시", "100%", "무조건", "확실히", "틀림없", "운명", "대박", "망한", "망할", "재앙", "불운",
             "큰일", "적중", "예언", "보장합니다", "성공합니다", "퇴사하세요", "이직하세요", "남으세요",
             "AI", "인공지능", "★", "별점", "카운트다운", "남은 시간", "마감까지", "곧 마감")
FICTIONAL_BIRTHS = {"1987-02-25", "1991-08-30", "1992-03-08"}


@pytest.fixture(scope="module", autouse=True)
def offline_sample_environment(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("HARUJIDO_EPHEMERIS_PATH", str(tmp_path_factory.mktemp("no-kernel") / "de440s.bsp"))
        yield


@pytest.fixture(scope="module")
def built():
    data, fragments = gen.build()
    return {"data": data, "fragments": fragments, "rows": gen.comparison_rows(data["A"], data["B"])}


def committed(name=None):
    """One generated block, or both in page order."""
    html = SAMPLES.read_text(encoding="utf-8")
    blocks = []
    for key in [name] if name else gen.BLOCKS:
        _, block, _ = gen.split_committed(html, key)
        assert block is not None, f"sample-comparison-{key} markers are missing from samples.html"
        blocks.append(block)
    return "".join(blocks)


def text(html):
    return unescape(re.sub(r"<[^>]+>", " ", html))


def column(block, key, wrapper="cmp-pair"):
    pair = block[block.index(f'<div class="{wrapper}">'):]
    pair = pair[:pair.index('<p class="cmp-source')]
    start = pair.index(f'<div class="cmp-col" data-character="{key}">')
    end = pair.find('<div class="cmp-col"', start + 1)
    return pair[start:end if end > 0 else len(pair)]


def chapter(block, key, number):
    details = block[block.index(f'id="cmp-chapters-{key}"'):]
    details = details[:details.index("</details>")]
    return re.search(rf'<section class="cmp-chapter" data-chapter="{number}".*?</section>', details, re.S).group(0)


def test_check_mode_matches_the_committed_block_and_writes_nothing(capsys):
    before = hashlib.sha256(SAMPLES.read_bytes()).hexdigest()
    assert gen.main(["--check"]) == 0
    assert "16/16 calculated items differ" in capsys.readouterr().out
    assert hashlib.sha256(SAMPLES.read_bytes()).hexdigest() == before


def test_check_mode_fails_on_a_stale_block(tmp_path, capsys):
    stale = tmp_path / "samples.html"
    stale.write_text(SAMPLES.read_text(encoding="utf-8").replace("丙午 → 편재", "丙午 → 정재", 1), encoding="utf-8")
    assert gen.main(["--check", "--samples", str(stale)]) == 1
    assert "stale" in capsys.readouterr().err


def test_committed_blocks_are_the_fresh_engine_output(built):
    for name in gen.BLOCKS:
        assert committed(name) == built["fragments"][name], name


@pytest.mark.parametrize("name", ["lead", "proof"])
def test_check_mode_names_the_stale_block(tmp_path, capsys, name):
    stale = tmp_path / "samples.html"
    block = committed(name)
    stale.write_text(SAMPLES.read_text(encoding="utf-8").replace(block, block.replace("가상 인물", "인물", 1)),
                     encoding="utf-8")
    assert gen.main(["--check", "--samples", str(stale)]) == 1
    assert f"stale or missing ({name})" in capsys.readouterr().err


def test_write_mode_refuses_a_page_without_markers(tmp_path, capsys):
    bare = tmp_path / "samples.html"
    bare.write_text("<main></main>\n", encoding="utf-8")
    assert gen.main(["--write", "--samples", str(bare)]) == 1
    assert bare.read_text(encoding="utf-8") == "<main></main>\n"


def test_page_shows_the_takeaway_then_examples_then_the_calculated_proof():
    html = SAMPLES.read_text(encoding="utf-8")
    lead, proof = committed("lead"), committed("proof")
    assert html.index(lead) < html.index('id="sample-list"') < html.index(proof)
    body = html[html.index("<body>"):]
    assert body.index('id="sample-price-strip"') < body.index("그래서 같은 고민이 이렇게 다르게 읽혀요") < body.index('id="sample-list"') < body.index('data-compare="calculated"')
    list_start = body.index('id="sample-list"')
    assert body.index('data-sample-open="single_question_v1"', list_start) < body.index('data-compare="calculated"')
    assert body.index('data-sample-open="precise_topic_v1"', list_start) < body.index('data-compare="calculated"')
    assert "3,900" not in body and "9,900" not in body
    assert "<table" not in lead and "<details" not in lead
    for heading in ("<h4>해석</h4>", "<h4>먼저 실천할 점</h4>", "<h4>멈출 지점</h4>"):
        assert lead.count(heading) == 2, heading
    assert 'data-compare="calculated"' in proof and proof.count('class="cmp-chapters"') == 2


def test_example_chapters_use_the_comprehensive_outline_titles():
    html = SAMPLES.read_text(encoding="utf-8")
    card = html[html.index('data-product="precise_topic_v1"'):]
    card = card[:card.index("</article>")]
    outline = re.findall(r'class="toc-item-title">([^<]+)</span>', card)
    assert outline == [f"{number} · {title}" for number, title in gen.CHAPTERS]
    for key in "AB":
        for number, title in gen.CHAPTERS:
            assert f"{number} · {title} <span" in chapter(committed("proof"), key, number)


def test_each_chapter_reads_the_palaces_its_title_names():
    block = committed("proof")
    for key in "AB":
        assert "재백궁" in text(chapter(block, key, "02"))
        assert "관록궁" in text(chapter(block, key, "03"))
        assert "부처궁" in text(chapter(block, key, "04"))
        five = text(chapter(block, key, "05"))
        assert "다음 대운" in five and "남은 월운에 맞춘 실천" in five


def test_sixteen_items_are_calculated_separately_and_all_differ(built):
    rows = built["rows"]
    assert len(rows) == 16 and all(r["differs"] for r in rows)
    assert all(r["a"] and r["b"] for r in rows)
    block = committed()
    assert block.count('<tr data-differs="true">') == 16 and 'data-differs="false"' not in block
    assert 'data-diff-count="16"' in block and "16개 항목은 <strong" in block
    # Each cell is the row value for that person, not a copy of the other one.
    for r in rows:
        assert f'data-label="A ‘누리’">{gen.E(r["a"])}</td>' in block, r["label"]
        assert f'data-label="B ‘다온’">{gen.E(r["b"])}</td>' in block, r["label"]


def test_values_come_from_the_engine_not_a_template(built):
    a, b = built["data"]["A"], built["data"]["B"]
    assert a["eight_char"]["day"][0] == "乙" and b["eight_char"]["day"][0] == "壬"
    for d in (a, b):
        cyc = gen.current_cycle(d)
        assert cyc["start_year"] <= 2026 <= cyc["end_year"]
        assert d["seun"]["as_of"] == gen.REFERENCE_DATE and d["ziwei"]["reference_date"] == gen.REFERENCE_DATE
        assert sum(d["natal"]["group_counts"].values()) == 7
        assert len(d["ziwei"]["palaces"]) == 12


def test_shared_pillars_get_different_ten_gods_and_the_reason_is_stated(built):
    a, b = built["data"]["A"], built["data"]["B"]
    ya, yb = a["seun"]["seun"], b["seun"]["seun"]
    ma, mb = gen.current_month(a), gen.current_month(b)
    assert (ya["pillar"], ma["pillar"]) == (yb["pillar"], mb["pillar"])
    assert ya["ten_god"] != yb["ten_god"] and ma["ten_god"] != mb["ten_god"]
    proof = committed("proof")
    lead = text(proof[:proof.index('<ul class="cmp-legend"')])
    assert "십성은 일간을 기준으로 정하기 때문에" in lead
    assert f"같은 {ya['pillar']} 해라도" in lead and ya["ten_god"] in lead and yb["ten_god"] in lead


def test_lead_has_one_plain_sentence_and_one_basis_caption_per_heading():
    for key in "AB":
        lead = column(committed("lead"), key)
        sections = re.split(r"<h4>([^<]+)</h4>", lead)
        assert sections[1::2] == ["해석", "먼저 실천할 점", "멈출 지점"]
        for body in sections[2::2]:
            match = re.fullmatch(
                r'<p>([^<]+)</p><p class="cmp-src" data-source="rule">근거 · [^<]+</p>(?:</div>)*\s*',
                body,
            )
            assert match, (key, body)
            sentence = unescape(match[1])
            assert re.fullmatch(r"[^.?!]{1,120}요\.", sentence), (key, sentence)
            assert not any(tag in sentence for tag in ("[보완", "[주의", "(대운", "(세운")), (key, sentence)


def test_lead_interpretations_have_distinct_endings():
    lead = committed("lead")
    endings = []
    for key in "AB":
        match = re.search(r"<h4>해석</h4><p>([^<]+)</p>", column(lead, key))
        assert match, key
        endings.append(unescape(match[1]).rstrip(".").split()[-2:])
    assert endings[0] != endings[1]


def test_calculated_reading_and_prompt_blocks_stay_separate(built):
    block = committed()
    for key in "AB":
        refl = column(committed("lead"), key)
        assert re.findall(r'data-block="(\w+)"', refl) == ["refl"], key
        evidence = column(committed("proof"), key, "cmp-evidence")
        assert re.findall(r'data-block="(\w+)"', evidence) == ["calc", "trad"], key
        calc, trad = evidence.split('<div class="cmp-block is-trad"')
        d = built["data"][key]
        month = gen.current_month(d)
        # Show the calculated cycle without the PDF's dayun reading.
        cycle = gen.current_cycle(d)
        assert f"현재 대운 {cycle['pillar']}({cycle['pillar_korean']}) · {cycle['ten_god']}" in calc
        for label in (f"2026 세운 {d['seun']['seun']['pillar']}", "관록궁 "):
            assert f"<strong>{label}" in trad, (key, label)
        # A practice sentence is a prompt, never a traditional reading.
        assert month["practice"] not in text(trad)
        detail = text(chapter(block, key, "05"))
        assert f"[월운 {month['ten_god']}]" in detail and month["practice"] in detail
        assert f"[대운 {cycle['ten_god']}]" in detail
        assert gen.PERIOD_TAKEAWAY[cycle["ten_god"]][1] in detail
        assert "<h4>해석</h4>" in refl and "<h4>해석</h4>" not in evidence
        for period, god in gen.period_gods(d).items():
            assert f"({period} {god})" in detail and gen.PERIOD_LENS[god] in detail
        for kind, label in (("favorable", "보완"), ("caution", "주의")):
            for element, group in d["yongshen"][kind]:
                assert f"[{label} {group}·{element}]" in detail
        assert gen.RULE_VERSION in detail and "엔진의 실천 문장" in detail
    for key in "AB":
        for number in ("02", "03", "04"):
            assert re.findall(r'data-block="(\w+)"', chapter(block, key, number)) == ["calc", "trad", "refl"]
        assert re.findall(r'data-block="(\w+)"', chapter(block, key, "05")) == ["calc", "trad", "refl", "scope"]


def test_rule_table_speaks_plainly(built):
    assert "읽습니다" not in committed()
    for lens in (gen.PERIOD_LENS.values(), *(pair for table in (gen.FAVORABLE_LENS, gen.CAUTION_LENS) for pair in table.values())):
        for sentence in lens:
            assert not re.search(r"(합니다|습니다|입니다)\.", sentence), sentence


def test_rule_table_lines_are_marked_and_engine_lines_are_not():
    spans = re.findall(r'<span class="cmp-basis" data-source="(\w+)">([\[(])([^\])]+)', committed())
    assert spans
    for source, opener, label in spans:
        rule = opener == "(" or label.split()[0] in ("보완", "주의", "대운")
        assert source == ("rule" if rule else "engine"), (source, label)


def test_no_certainty_fear_or_hype_wording():
    whole = SAMPLES.read_text(encoding="utf-8")
    block = text(committed())
    for word in FORBIDDEN:
        assert word not in block, word
    for word in ("반드시", "100%", "★", "☆", "별점", "카운트다운", "남은 시간", "마감까지", "곧 마감"):
        assert word not in whole, word
    assert not re.search(r"(?i)(countdown|timer|rating|star-score)", whole)
    assert "사건이나 결과를 예측하지 않고, 퇴사나 잔류를 권하지 않아요" in text(committed("lead"))
    assert "사건이나 결과를 예측하지 않고, 퇴사나 잔류를 권하지 않습니다" in text(committed("proof"))


def test_no_real_person_data_and_western_vedic_are_excluded_not_invented():
    whole = SAMPLES.read_text(encoding="utf-8")
    block = committed()
    assert set(re.findall(r"(\d{4}-\d\d-\d\d) \d\d:\d\d 양력", whole)) == FICTIONAL_BIRTHS
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", whole)
    assert not re.search(r"\b01[016789]-?\d{3,4}-?\d{4}\b", whole)
    assert "실존 인물의 정보가 아닙니다" in block and "지어낸 값" in block
    assert "가상 인물 A ‘누리’" in block and "가상 인물 B ‘다온’" in block
    assert "서양 점성술은 천체력 미설치(DE440s) 때문에 제외했습니다." in block
    for word in ("별자리", "상승궁", "라그나", "낙샤트라", "어센던트", "하우스"):
        assert word not in text(block), word


def test_comparison_proof_uses_free_chart_facts_and_keeps_the_pdf_preview_separate(built):
    block = committed()
    for key in "AB":
        free = built["data"][key]["free"]
        assert len(free["dayun"]["cycles"]) == 1 and len(free["seun"]["months"]) == 1
        assert [p["id"] for p in free["ziwei"]["palaces"]] == ["ming"]
        assert "reflection" not in free["ziwei"]["palaces"][0]
        intro = free["premium_intro"]
        assert intro["rule_version"] == "premium-intro-v2" and intro["basis"] == ""
        assert intro["paragraphs"] == built["data"][key]["dayun"]["summary"][:1]
        one = text(chapter(block, key, "01"))
        cyc, ming = free["dayun"]["cycles"][0], free["ziwei"]["palaces"][0]
        assert f"대운 {cyc['pillar']}" in one and ming["reading"] in one and ming["ganzhi"] in one
        # Paid-only values never appear in the free chapter.
        nxt = gen.next_cycle(built["data"][key])
        assert nxt["pillar"] + "(" not in one and "관록궁" not in one


def test_no_locked_dayun_text_in_public_html_including_fictional_examples(app, built):
    from hermes_ext.harujido.dayun_report import TEN_GOD_PRACTICE, TEN_GOD_REFLECTION

    locked = [*TEN_GOD_PRACTICE.values(), *TEN_GOD_REFLECTION.values()]
    for example in built["data"].values():
        dayun = example["dayun"]
        locked.extend([*dayun["summary"][1:], dayun["interpretation"], dayun["reflection"]])
    client = app.test_client()
    for url in ("/", "/samples"):
        response = client.get(url)
        assert response.status_code == 200
        html = unescape(response.text)
        visible = " ".join(text(response.text).split())
        for paragraph in locked:
            assert paragraph and paragraph not in html and paragraph not in visible, (url, paragraph)


def test_samples_route_stays_static_and_the_block_adds_no_behaviour(app, monkeypatch):
    from harujido_web import service
    store = app.extensions["harujido_store"]

    def forbidden(*_args, **_kwargs):
        pytest.fail("/samples must only read the static document")

    monkeypatch.setattr(store, "connect", forbidden)
    for name in ("daily", "chart", "kline", "dated_reading", "compatibility", "reading_window"):
        monkeypatch.setattr(service, name, forbidden)
    client = app.test_client()
    response = client.get("/samples")
    assert response.status_code == 200 and "Set-Cookie" not in response.headers
    body = response.get_data(as_text=True)
    assert 'id="sample-compare"' in body and 'id="sample-proof"' in body
    assert all(committed(name) in body for name in gen.BLOCKS)
    block = committed()
    for marker in ("<script", "data-sample-", "<form", "<input", "<img", "http://", "https://"):
        assert marker not in block, marker
    assert not re.search(r"<[^>]+\son\w+=", block)
    # The generated comparison is separate from the two measured product cards.
    assert re.findall(r'<article class="sample-card" data-product="([^"]+)"', body) == [
        "single_question_v1", "precise_topic_v1"]
    assert body.count('class="free-boundary"') == 1


def test_proof_summary_is_first_paragraph_before_any_rows_or_chapters(built):
    block = committed("proof")
    first = re.search(r"<p\b([^>]*)>(.*?)</p>", block, re.S)
    assert "cross-summary" in first[1]
    assert first.end() < block.index("<table") < block.index("<details")
    assert built["data"]["A"]["seun"]["seun"]["ten_god"] in first[2]
    assert "사주" in first[2] and "자미두수" in first[2] and "관록궁" in first[2]
    assert "서양 점성술은 천체력 미설치(DE440s)" in first[2]
    assert "수성" not in committed()
