"""Contract, copy, privacy, homograph, and progressive-enhancement checks for the inline glossary."""
import gzip
import json
from pathlib import Path
import re
import subprocess

from _harujido_paths import repo_path
from hermes_ext.harujido import reading_narrative
from test_harujido_web import app

STATIC = Path(repo_path("web/harujido_web/static"))
DATA_PATH = STATIC / "glossary-data.js"
ENGINE_PATH = STATIC / "glossary.js"

SYSTEM_LABELS = {
    "bazi": "사주 용어",
    "ziwei": "자미두수 용어",
    "western": "서양 점성술 용어",
    "vedic": "베딕 점성술 용어",
    "qimen": "기문둔갑 용어",
}

FORBIDDEN_PATTERNS = (
    r"좋다", r"나쁘다", r"좋아", r"나빠", r"길하다", r"흉하다", r"길흉",
    r"대길", r"대흉", r"길운", r"흉운", r"흉", r"액운", r"불길", r"행운", r"불운",
    r"최고", r"최악", r"위험", r"조심", r"경고", r"손해", r"복을", r"화\(禍\)",
    r"반드시", r"틀림없이", r"100%", r"예언", r"적중", r"일어난다", r"생긴다",
    r"부자", r"성공한다", r"실패한다", r"합격", r"불합격", r"결혼", r"이혼",
    r"이별", r"사고", r"재난", r"당첨",
    r"건강", r"질병", r"아프", r"병이", r"수명", r"단명", r"장수", r"죽음",
    r"사망", r"불행", r"파탄", r"고독", r"자식", r"부모", r"배우자", r"관재", r"구설",
)


def load_entries():
    raw = DATA_PATH.read_text(encoding="utf-8")
    match = re.search(r"Object\.freeze\((\[.*\])\);", raw, re.S)
    assert match, "glossary-data.js must contain a JSON array inside Object.freeze([...])"
    return json.loads(match.group(1))


def test_glossary_data_integrity_and_disjoint_terms():
    entries = load_entries()
    assert len(entries) == 87
    terms = [entry["term"] for entry in entries]
    assert len(terms) == len(set(terms))
    assert all(isinstance(term, str) and term.strip() == term for term in terms)
    overlaps = [(a, b) for a in terms for b in terms if a != b and a in b]
    assert not overlaps, overlaps
    for entry in entries:
        assert SYSTEM_LABELS.get(entry["system"]) == entry["system_label"], entry


def test_glossary_descriptions_length_tone_and_zero_forbidden_expressions():
    entries = load_entries()
    for entry in entries:
        desc = entry["description"]
        assert 80 <= len(desc) <= 125, (entry["term"], len(desc), desc)
        sentences = [part for part in desc.split(".") if part.strip()]
        assert 2 <= len(sentences) <= 3, (entry["term"], len(sentences), desc)
        assert desc.endswith("요."), (entry["term"], desc)
        for pattern in FORBIDDEN_PATTERNS:
            assert not re.search(pattern, desc), (entry["term"], pattern, desc)


def test_glossary_files_have_no_network_metrics_cookies_or_storage():
    forbidden = ("fetch(", "XMLHttpRequest", "sendBeacon", "localStorage", "sessionStorage", "document.cookie", "/api/")
    for path in (DATA_PATH, ENGINE_PATH):
        source = path.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in source, (path.name, token)


def test_homograph_exclusions_and_real_term_matching_in_node():
    script = """
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const ctx = {window: {}};
vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
vm.runInNewContext(fs.readFileSync(process.argv[2], "utf8"), ctx);
const G = ctx.window.HarujidoGlossary;
const matches = text => Array.from(G.splitText(text, () => true)).filter(p => typeof p !== "string").map(p => p.term);

const suppressed = [
  "90일간 이용하며",
  "30일간 보관해요",
  "일간 지수의 방향",
  "처음 세운 기준",
  "지난번에 세운 기준",
  "각자 내세운 이유",
  "점수와 상관없이",
  "초대한 분의 선택",
  "가격에 대한 의견",
  "어디에서 이어 붙일지 정해",
  "한 메시지",
  "빠지지 않은 품목",
  "망신살",
  "천을귀인",
];
for (const sample of suppressed) {
  assert.deepEqual(matches(sample), [], sample);
}

const expected = [
  ["일간 오행", ["일간", "오행"]],
  ["2027년 세운", ["세운"]],
  ["‘상관’에 해당해요", ["상관"]],
  ["대한 戊寅", ["대한"]],
  ["일지 亥 합", ["일지"]],
  ["시지 오 기준", ["시지"]],
  ["두 지지 비교", ["지지"]],
  ["신살·귀인의 자리", ["신살", "귀인"]],
  ["본명 기문국", ["기문국"]],
  ["진태양시로 계산", ["진태양시"]],
  ["현재 대운과 명궁과 사화", ["대운", "명궁", "사화"]],
  ["항성황도 라시", ["항성황도", "라시"]],
  ["열대황도 별자리", ["열대황도", "별자리"]],
  ["팔문과 직부성, 직사문", ["팔문", "직부성", "직사문"]],
];
for (const [sample, wanted] of expected) {
  assert.deepEqual(matches(sample), wanted, sample);
}
// Ensure later offset still enforces exclude_before ("에 대한").
assert.deepEqual(matches("사주와 가격에 대한 안내"), []);
assert.deepEqual(matches("기질에 대한 설명과 대한 戊寅"), ["대한"]);
"""
    subprocess.run(["node", "-e", script, str(DATA_PATH), str(ENGINE_PATH)], check=True)


def test_assets_served_and_progressive_enhancement(app):
    client = app.test_client()
    for asset in ("glossary-data.js", "glossary.js"):
        response = client.get(f"/assets/{asset}", headers={"Accept-Encoding": "gzip"})
        assert response.status_code == 200 and response.cache_control.public
        assert response.headers["Content-Encoding"] == "gzip"
        assert gzip.decompress(response.data) == (STATIC / asset).read_bytes()

    # Home keeps anonymous cold load free of glossary scripts.
    app.config["INTEGRATED_ENABLED"] = True
    home = client.get("/").get_data(as_text=True)
    assert "glossary-data.js" not in home
    assert "glossary.js" not in home
    assert "자주 나오는 말 14가지" in home

    # /2027 includes deferred glossary scripts and preserves raw plain-text terms without JS.
    year = client.get("/2027").get_data(as_text=True)
    assert '<script src="/assets/glossary-data.js" defer></script>' in year
    assert '<script src="/assets/glossary.js" defer></script>' in year
    for term in ("대운", "세운", "일간", "일지", "오행", "명궁", "기문국"):
        assert term in year, term

    # Existing 14-term backend glossary remains unchanged.
    assert len(reading_narrative.GLOSSARY) == 14
