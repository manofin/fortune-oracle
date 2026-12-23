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
        assert 70 <= len(desc) <= 125, (entry["term"], len(desc), desc)
        sentences = [part for part in desc.split(".") if part.strip()]
        assert 2 <= len(sentences) <= 3, (entry["term"], len(sentences), desc)
        assert desc.endswith("요."), (entry["term"], desc)
        for pattern in FORBIDDEN_PATTERNS:
            assert not re.search(pattern, desc), (entry["term"], pattern, desc)
        assert "달의 흐름" not in desc and "달의 지지" not in desc or "그달의" in desc, (entry["term"], desc)
    yukhap = next(entry for entry in entries if entry["term"] == "육합")
    assert "그달의 흐름" in yukhap["description"]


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


def test_block_end_note_mounting_and_release_in_node():
    script = """
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

class FakeClassList {
  constructor(el) { this.el = el; this.set = new Set(); }
  contains(cls) { return this.set.has(cls); }
  add(cls) { this.set.add(cls); this.el._syncClass(); }
}
class FakeNode {
  constructor(type) { this.nodeType = type; this.parentNode = null; this.childNodes = []; }
  get parentElement() { return this.parentNode && this.parentNode.nodeType === 1 ? this.parentNode : null; }
  remove() {
    if (!this.parentNode) return;
    const i = this.parentNode.childNodes.indexOf(this);
    if (i >= 0) this.parentNode.childNodes.splice(i, 1);
    this.parentNode = null;
  }
  replaceWith(...nodes) {
    const p = this.parentNode;
    if (!p) return;
    const i = p.childNodes.indexOf(this);
    if (i < 0) return;
    for (const n of nodes) n.remove();
    p.childNodes.splice(i, 1, ...nodes);
    nodes.forEach(n => { n.parentNode = p; });
    this.parentNode = null;
  }
  after(...nodes) {
    const p = this.parentNode;
    if (!p) return;
    const i = p.childNodes.indexOf(this);
    if (i < 0) return;
    for (const n of nodes) n.remove();
    p.childNodes.splice(i + 1, 0, ...nodes);
    nodes.forEach(n => { n.parentNode = p; });
  }
}
class FakeText extends FakeNode {
  constructor(v) { super(3); this.nodeValue = String(v); }
}
class FakeEl extends FakeNode {
  constructor(tag) {
    super(1);
    this.tagName = tag.toUpperCase();
    this.attrs = new Map();
    this.dataset = {};
    this.listeners = new Map();
    this.hidden = false;
    this.classList = new FakeClassList(this);
    this._className = "";
  }
  get className() { return this._className; }
  set className(v) {
    this._className = String(v || "");
    this.classList.set = new Set(this._className.split(/\\s+/).filter(Boolean));
  }
  _syncClass() { this._className = [...this.classList.set].join(" "); }
  set textContent(v) { this.childNodes = v === "" ? [] : [new FakeText(v)]; this.childNodes.forEach(n => { n.parentNode = this; }); }
  get textContent() { return this.childNodes.map(n => n.nodeType === 3 ? n.nodeValue : n.textContent).join(""); }
  set id(v) { this.attrs.set("id", v); }
  get id() { return this.attrs.get("id") || ""; }
  setAttribute(k, v) { this.attrs.set(k, String(v)); }
  getAttribute(k) { return this.attrs.has(k) ? this.attrs.get(k) : null; }
  removeAttribute(k) { this.attrs.delete(k); }
  addEventListener(type, fn) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(fn);
  }
  click() { (this.listeners.get("click") || []).forEach(fn => fn({})); }
  append(...nodes) {
    for (const raw of nodes) {
      const n = typeof raw === "string" ? new FakeText(raw) : raw;
      n.remove();
      n.parentNode = this;
      this.childNodes.push(n);
    }
  }
  replaceChildren(...nodes) {
    this.childNodes.forEach(n => { n.parentNode = null; });
    this.childNodes = [];
    this.append(...nodes);
  }
  get nextElementSibling() {
    if (!this.parentNode) return null;
    const i = this.parentNode.childNodes.indexOf(this);
    for (let j = i + 1; j < this.parentNode.childNodes.length; j++) {
      if (this.parentNode.childNodes[j].nodeType === 1) return this.parentNode.childNodes[j];
    }
    return null;
  }
  matches(sel) {
    return sel.split(",").map(s => s.trim()).some(part =>
      part.startsWith(".") ? this.classList.contains(part.slice(1)) : this.tagName === part.toUpperCase());
  }
  closest(sel) {
    for (let cur = this; cur; cur = cur.parentElement) {
      if (cur.matches(sel)) return cur;
    }
    return null;
  }
}
const document = {
  createElement: tag => new FakeEl(tag),
  createTextNode: text => new FakeText(text),
};
const ctx = {window: {}, document};
vm.runInNewContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
vm.runInNewContext(fs.readFileSync(process.argv[2], "utf8"), ctx);
const scope = ctx.window.HarujidoGlossary.createScope();

// 1) Two terms inside <p> mount after <p>, stacked in click order, and clean up aria-controls.
const box = new FakeEl("div");
const p = new FakeEl("p");
box.append(p);
p.append(...scope.decorateText("일간과 육합이 되는 달", 10, {container: p}));
const wraps = p.childNodes.filter(n => n.nodeType === 1 && n.classList.contains("term-wrap"));
assert.equal(wraps.length, 2);
const [b1, b2] = wraps.map(w => w.childNodes[0]);
assert.equal(b1.getAttribute("aria-controls"), null);
assert.equal(b1.getAttribute("aria-expanded"), "false");
assert.equal(wraps[0].childNodes.length, 1);

b1.click();
assert.equal(b1.getAttribute("aria-expanded"), "true");
assert.ok(b1.getAttribute("aria-controls"));
assert.equal(box.childNodes.length, 2);
const n1 = box.childNodes[1];
assert.equal(n1.tagName, "DIV");
assert.equal(n1.id, b1.getAttribute("aria-controls"));
assert.equal(p.nextElementSibling, n1);

b2.click();
assert.equal(box.childNodes.length, 3);
const n2 = box.childNodes[2];
assert.equal(n1.nextElementSibling, n2);
assert.equal(n2.id, b2.getAttribute("aria-controls"));

// Closing b1 removes n1 and clears aria-controls while keeping n2 intact.
b1.click();
assert.equal(b1.getAttribute("aria-expanded"), "false");
assert.equal(b1.getAttribute("aria-controls"), null);
assert.equal(box.childNodes.length, 2);
assert.equal(box.childNodes[1], n2);

// releaseContainer closes still-open n2 even though n2 sits outside container p.
scope.releaseContainer(p);
assert.equal(box.childNodes.length, 1);
assert.equal(b2.getAttribute("aria-expanded"), "false");

// 2) .entry-line and .time-frame-heading place notes after the wrapper row; li/dd/td append inside.
for (const cls of ["time-frame-heading", "entry-line"]) {
  const outer = new FakeEl("section");
  const row = new FakeEl("div");
  row.className = cls;
  const label = new FakeEl("span");
  outer.append(row);
  row.append(label);
  label.append(...scope.decorateText("절기는 한국 시간 기준", 20, {container: label}));
  const btn = label.childNodes.find(n => n.nodeType === 1).childNodes[0];
  btn.click();
  assert.equal(outer.childNodes.length, 2, cls);
  assert.equal(row.nextElementSibling.id, btn.getAttribute("aria-controls"), cls);
  scope.releaseContainer(label);
  assert.equal(outer.childNodes.length, 1, cls);
}
for (const tag of ["li", "dd", "td"]) {
  const parent = new FakeEl(tag === "li" ? "ul" : tag === "dd" ? "dl" : "tr");
  const host = new FakeEl(tag);
  parent.append(host);
  host.append(...scope.decorateText("대운 흐름 안내", 30, {container: host}));
  const btn = host.childNodes.find(n => n.nodeType === 1).childNodes[0];
  btn.click();
  assert.equal(parent.childNodes.length, 1, tag);
  assert.equal(host.childNodes[host.childNodes.length - 1].id, btn.getAttribute("aria-controls"), tag);
  scope.releaseContainer(host);
  assert.ok(!host.childNodes.some(n => n.nodeType === 1 && n.classList.contains("term-note")), tag);
}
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
