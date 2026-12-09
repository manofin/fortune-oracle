"""Issue #20: the /samples "같은 상황, 다른 사주" block is real engine output.

* the committed block equals a fresh run of the generator (``--check``),
* the sixteen compared items are calculated separately and all differ,
* the shared 세운/월운 pillar is explained by the different day masters,
* 계산값 / 전통 해석 / 성찰 제안 stay separate and attributed,
* no certainty, fear or hype wording, and no real-person data,
* the free /api/chart projection is unchanged and is all chapter 01 uses.
"""
from html import unescape
import hashlib
import importlib.util
import re
from pathlib import Path

import pytest

from test_fortune_oracle_web import app  # noqa: F401  (pytest fixture)

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "web/fortune_web/static/samples.html"
SCRIPT = ROOT / "scripts/build_fortune_web_sample_comparison.py"

spec = importlib.util.spec_from_file_location("build_fortune_web_sample_comparison", SCRIPT)
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)

FORBIDDEN = ("반드시", "100%", "무조건", "확실히", "틀림없", "운명", "대박", "망한", "망할", "재앙", "불운",
             "큰일", "적중", "예언", "보장합니다", "성공합니다", "퇴사하세요", "이직하세요", "남으세요",
             "AI", "인공지능", "★", "별점", "카운트다운", "남은 시간", "마감까지", "곧 마감")
FICTIONAL_BIRTHS = {"1987-02-25", "1991-08-30", "1992-03-08"}


@pytest.fixture(scope="module", autouse=True)
def offline_sample_environment(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("FORTUNE_EPHEMERIS_PATH", str(tmp_path_factory.mktemp("no-kernel") / "de440s.bsp"))
        yield


@pytest.fixture(scope="module")
def built():
    data, fragment = gen.build()
    return {"data": data, "fragment": fragment, "rows": gen.comparison_rows(data["A"], data["B"])}


def committed():
    _, block, _ = gen.split_committed(SAMPLES.read_text(encoding="utf-8"))
    assert block is not None, "comparison markers are missing from samples.html"
    return block


def text(html):
    return unescape(re.sub(r"<[^>]+>", " ", html))


def column(block, key):
    pair = block[block.index('<div class="cmp-pair">'):block.index('<p class="cmp-source')]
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


def test_committed_block_is_the_fresh_engine_output(built):
    assert committed() == built["fragment"]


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
    lead = text(committed()[:committed().index('<ul class="cmp-legend"')])
    assert "십성은 일간을 기준으로 정하기 때문에" in lead
    assert f"같은 {ya['pillar']} 해라도" in lead and ya["ten_god"] in lead and yb["ten_god"] in lead


def test_calculated_reading_and_prompt_blocks_stay_separate(built):
    block = committed()
    for key in "AB":
        col = column(block, key)
        assert re.findall(r'data-block="(\w+)"', col) == ["calc", "trad", "refl"], key
        calc, trad, refl = re.split(r'<div class="cmp-block is-(?:trad|refl)"', col)
        d = built["data"][key]
        month = gen.current_month(d)
        # Engine reading lines carry the value they read.
        for label in (f"대운 {gen.current_cycle(d)['pillar']}", f"2026 세운 {d['seun']['seun']['pillar']}", "관록궁 "):
            assert f"<strong>{label}" in trad, (key, label)
        # A practice sentence is a prompt, never a traditional reading.
        assert month["practice"] not in text(trad)
        assert f"[월운 {month['ten_god']}]" in text(refl) and month["practice"] in text(refl)
        assert "이 고민에 연결하면" in refl and "이 고민에 연결하면" not in calc + trad
        assert gen.PERIOD_LENS[gen.current_cycle(d)["ten_god"]] in text(refl)
    note = text(block[block.index('<p class="cmp-source'):])
    assert "[대운]·[월운] 문장은 엔진의 실천 문장입니다" in note and "엔진 출력 아님" in note
    for key in "AB":
        for number in ("02", "03", "04"):
            assert re.findall(r'data-block="(\w+)"', chapter(block, key, number)) == ["calc", "trad", "refl"]


def test_rule_table_lines_are_marked_and_engine_lines_are_not():
    spans = re.findall(r'<span class="cmp-basis" data-source="(\w+)">([\[(])([^\])]+)', committed())
    assert spans
    for source, opener, label in spans:
        rule = opener == "(" or label.split()[0] in ("보완", "주의")
        assert source == ("rule" if rule else "engine"), (source, label)


def test_no_certainty_fear_or_hype_wording():
    whole = SAMPLES.read_text(encoding="utf-8")
    block = text(committed())
    for word in FORBIDDEN:
        assert word not in block, word
    for word in ("반드시", "100%", "★", "☆", "별점", "카운트다운", "남은 시간", "마감까지", "곧 마감"):
        assert word not in whole, word
    assert not re.search(r"(?i)(countdown|timer|rating|star-score)", whole)
    assert "사건이나 결과를 예측하지 않고, 퇴사나 잔류를 권하지 않습니다" in block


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


def test_free_chart_projection_is_unchanged_and_is_all_chapter_one_uses(built):
    block = committed()
    for key in "AB":
        free = built["data"][key]["free"]
        assert len(free["dayun"]["cycles"]) == 1 and len(free["seun"]["months"]) == 1
        assert [p["id"] for p in free["ziwei"]["palaces"]] == ["ming"]
        assert "reflection" not in free["ziwei"]["palaces"][0]
        assert free["premium_intro"]["rule_version"] == "premium-intro-v1"
        one = text(chapter(block, key, "01"))
        cyc, ming = free["dayun"]["cycles"][0], free["ziwei"]["palaces"][0]
        assert f"대운 {cyc['pillar']}" in one and ming["reading"] in one and ming["ganzhi"] in one
        # Paid-only values never appear in the free chapter.
        nxt = gen.next_cycle(built["data"][key])
        assert nxt["pillar"] + "(" not in one and "관록궁" not in one


def test_samples_route_stays_static_and_the_block_adds_no_behaviour(app, monkeypatch):
    from fortune_web import service
    store = app.extensions["fortune_store"]

    def forbidden(*_args, **_kwargs):
        pytest.fail("/samples must only read the static document")

    monkeypatch.setattr(store, "connect", forbidden)
    for name in ("daily", "chart", "kline", "dated_reading", "compatibility", "reading_window"):
        monkeypatch.setattr(service, name, forbidden)
    client = app.test_client()
    response = client.get("/samples")
    assert response.status_code == 200 and "Set-Cookie" not in response.headers
    body = response.get_data(as_text=True)
    assert 'id="sample-compare"' in body and committed() in body
    block = committed()
    for marker in ("<script", "data-sample-", "<form", "<input", "<img", "http://", "https://"):
        assert marker not in block, marker
    assert not re.search(r"<[^>]+\son\w+=", block)
    # The generated comparison is separate from the two measured product cards.
    assert re.findall(r'<article class="sample-card" data-product="([^"]+)"', body) == [
        "precise_topic_v1", "single_question_v1"]
    assert body.count('class="free-boundary"') == 1


def test_sample_summary_is_first_paragraph_before_any_rows_or_chapters(built):
    block = committed()
    first = re.search(r"<p\b([^>]*)>(.*?)</p>", block, re.S)
    assert "cross-summary" in first[1]
    assert first.end() < block.index("<table") < block.index("<details")
    assert built["data"]["A"]["seun"]["seun"]["ten_god"] in first[2]
    assert "사주" in first[2] and "자미두수" in first[2] and "관록궁" in first[2]
    assert "서양 점성술은 천체력 미설치(DE440s)" in first[2]
    assert "수성" not in block
