"""Offline regression contracts for entry navigation and birth-time validation."""
from pathlib import Path
import subprocess

STATIC = Path(__file__).resolve().parents[1] / "web/fortune_web/static"


def test_form_jump_uses_card_and_preserves_input_focus():
    source = (STATIC / "app.js").read_text()
    start = source.index("document.querySelectorAll('a[href=\"#form-card\"]')")
    handler = source[start:source.index("function clearBirthTimeError", start)]
    assert "preventDefault" not in handler
    result = subprocess.run(["node", "-e", """
const calls = [], frames = [], listeners = [];
const $ = id => ({focus: options => calls.push([id, options])});
const requestAnimationFrame = callback => frames.push(callback);
const document = {querySelectorAll: selector => {
 if (selector !== 'a[href="#form-card"]') throw Error(selector);
 return [0, 1, 2].map(() => ({addEventListener: (type, callback) => {
  if (type !== "click") throw Error(type);
  listeners.push(callback);
 }}));
}};
""" + handler + """
for (const click of listeners) {
 for (let repeat = 0; repeat < 2; repeat++) {
  click({preventDefault() { throw Error("Native navigation blocked"); }});
  if (calls.length || frames.length !== 1) throw Error("Focus must wait for navigation");
  frames.shift()();
  if (JSON.stringify(calls.splice(0)) !== JSON.stringify([
   ["display-name", {preventScroll:true}]
  ])) throw Error("Unexpected focus");
 }
}
"""], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert (STATIC / "index.html").read_text().count('href="#form-card"') == 3
    assert 'id="form-card"' in (STATIC / "index.html").read_text()
    assert "#form-card { scroll-margin-top: 20px; }" in (STATIC / "style.css").read_text()


def test_missing_known_time_blocks_save_and_success_refills():
    source = (STATIC / "app.js").read_text()
    start = source.index('  event.preventDefault(); if (deleting || saving) return;', source.index('$("birth-form").addEventListener("submit"'))
    prefix = source[start:source.index("  const data =", start)]
    result = subprocess.run(["node", "-e", """
let deleting = false, saving = false, error = "", focused = false;
const event = {preventDefault() {}};
const $ = id => ({checked:false, value:"", setAttribute() {}, removeAttribute() {},
 focus() { focused = true; }});
const showError = (id, text) => { error = text; };
function submit() {
""" + prefix + """
throw Error("Invalid time reached save");
}
submit();
if (!error || !focused) throw Error("Missing field feedback");
"""], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert 'profile = result.profile;\n    fillForm(profile);' in source
    assert 'id="birth-time-error"' in (STATIC / "index.html").read_text()
