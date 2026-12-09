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
let viewBeforeForm;
const location = {hash:""}, viewFromAddress = () => undefined;
const card = {hidden:true};
const $ = id => id === "profile-card" ? card : ({focus: options => calls.push([id, options])});
const requestAnimationFrame = callback => frames.push(callback);
const document = {querySelectorAll: selector => {
 if (selector !== 'a[href="#form-card"]') throw Error(selector);
 return [0, 1].map(() => ({addEventListener: (type, callback) => {
  if (type !== "click") throw Error(type);
  listeners.push(callback);
 }}));
}};
""" + handler + """
for (const click of listeners) {
 for (let repeat = 0; repeat < 2; repeat++) {
  click({preventDefault() { throw Error("Native navigation blocked"); }});
  if (card.hidden) throw Error("Card must open before navigation");
  card.hidden = true;
  if (calls.length || frames.length !== 1) throw Error("Focus must wait for navigation");
  frames.shift()();
  if (JSON.stringify(calls.splice(0)) !== JSON.stringify([
   ["birth-date", {preventScroll:true}]
  ])) throw Error("Unexpected focus");
 }
}
"""], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert (STATIC / "index.html").read_text().count('href="#form-card"') == 2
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


def test_timezone_select_and_saved_custom_zone():
    source = (STATIC / "app.js").read_text()
    html = (STATIC / "index.html").read_text()
    assert '<select aria-describedby="birth-zone-note birth-zone-error" id="birth-zone"' in html
    assert '<option value="한국 시간" selected>' in html
    assert '기타(직접 입력)' in html
    start = source.index("function setBirthZone")
    end = source.index("function fillForm", start)
    result = subprocess.run(["node", "-e", """
const elements = {};
const $ = id => elements[id] ||= {value:"", hidden:false, disabled:false, required:false, setAttribute(k,v) {this[k]=v;}, focus() {this.focused=true;}};
const showError = (id, message) => { $(id).message = message; };
const TZ_LABEL = {"Asia/Seoul":"한국 시간"};
$("birth-zone").options = [{value:"한국 시간"}, {value:"Asia/Taipei"}, {value:"custom"}];
""" + source[start:end] + """
setBirthZone("Asia/Seoul");
if ($("birth-zone").value !== "한국 시간" || !$("birth-zone-custom").disabled) throw Error("default");
setBirthZone("Asia/Taipei");
if ($("birth-zone").value !== "Asia/Taipei" || !$("birth-zone-custom").disabled) throw Error("preset");
setBirthZone("Europe/Paris");
if ($("birth-zone").value !== "custom" || $("birth-zone-custom").value !== "Europe/Paris" || $("birth-zone-custom").disabled) throw Error("custom refill");
showProfileError({field:"timezone", message:"invalid"});
if ($("birth-zone-custom")["aria-invalid"] !== "true" || !$("birth-zone-custom").focused || $("birth-zone-error").message !== "invalid") throw Error("field feedback");
for (const field of ["birth_date", "birth_time"]) {
 showProfileError({field, message:"invalid"});
 if ($(field.replace("_", "-"))["aria-invalid"] !== "true") throw Error(field);
}
"""], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
