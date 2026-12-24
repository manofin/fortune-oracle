"""Offline regression contracts for entry navigation and birth information."""
import json
from pathlib import Path
import subprocess
from zoneinfo import ZoneInfo

STATIC = Path(__file__).resolve().parents[1] / "web/harujido_web/static"


def test_birth_city_catalog_order_zones_and_coordinates():
    source = (STATIC / "birth-cities.js").read_text()
    catalog, _ = json.JSONDecoder().raw_decode(source.split("window.HarujidoBirthCities = ", 1)[1])
    # The home form and /sundial load the catalog before the script that reads it.
    for template, script in (("index.html", "app.js"), ("sundial.html", "sundial.js")):
        html = (STATIC / template).read_text()
        assert html.index("/assets/birth-cities.js") < html.index(f"/assets/{script}")
    major, domestic, overseas = (catalog[group] for group in ("major", "domestic", "overseas"))
    assert [row[0] for row in major] == "서울 부산 대구 인천 광주 대전 울산 세종 수원 창원 청주 제주".split()
    assert 55 <= len(domestic) <= 70
    for group in (domestic, overseas):
        names = [row[0] for row in group]
        # Precomposed Hangul syllables follow 가나다 order by Unicode code point.
        assert all(all("가" <= syllable <= "힣" for syllable in name) for name in names)
        assert all(a < b for a, b in zip(names, names[1:]))
    names = [row[0] for row in major + domestic + overseas]
    assert len(names) == len(set(names))
    for name, lat, lon in major + domestic:
        assert 33 <= lat <= 39 and 124 <= lon <= 132, name
    for name, lat, lon, zone in overseas:
        assert -90 <= lat <= 90 and -180 <= lon <= 180, name
        assert ZoneInfo(zone).key != "Asia/Seoul"
    # Same-name localities elsewhere have different coordinates from these municipalities.
    locations = {name: (lat, lon) for name, lat, lon in domestic}
    assert locations["아산"] == (36.79, 127.0)
    assert locations["사천"] == (35.0, 128.07)


def test_form_jump_uses_card_and_preserves_input_focus():
    source = (STATIC / "app.js").read_text()
    start = source.index("document.querySelectorAll('a[href=\"#form-card\"]')")
    handler = source[start:source.index("function clearBirthTimeError", start)]
    assert "if (!openProfileForm()) event.preventDefault()" in handler
    result = subprocess.run(["node", "-e", """
const calls = [], frames = [], listeners = [];
let viewBeforeForm, profileFormOrigin, scrollY = 0;
const profile = null, saving = false, copyEntry = () => true;
const location = {hash:""}, viewFromAddress = () => location.hash.startsWith("#chapter-") ? "integrated" : undefined;
const card = {hidden:true};
const $ = id => id === "profile-card" ? card : ({focus: options => calls.push([id, options])});
const requestAnimationFrame = callback => frames.push(callback);
const document = {body:{dataset:{}}, querySelectorAll: selector => {
 if (selector !== 'a[href="#form-card"]') throw Error(selector);
 return [0, 1, 2, 3, 4, 5].map(() => ({addEventListener: (type, callback) => {
  if (type !== "click") throw Error(type);
  listeners.push(callback);
 }}));
}};
""" + handler + """
for (const [index, click] of listeners.entries()) {
 const reading = index === 0;
 document.body.dataset.route = reading ? "integrated" : undefined;
 location.hash = reading ? "#reading-title" : "";
 scrollY = reading ? 480 : 0;
 for (let repeat = 0; repeat < 2; repeat++) {
  click({preventDefault() { throw Error("Native navigation blocked"); }});
  if (card.hidden) throw Error("Card must open before navigation");
  if (reading) {
   if (viewBeforeForm !== "integrated" || profileFormOrigin?.hash !== "#reading-title" ||
       profileFormOrigin.scroll !== 480 || profileFormOrigin.view !== "integrated") throw Error("Lost reading position");
  } else if (profileFormOrigin.view !== undefined) throw Error("Kept an unrelated reading position");
  location.hash = "#form-card";
  scrollY = 960;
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
    assert (STATIC / "index.html").read_text().count('href="#form-card"') == 6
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
    saved = source[start:source.index("  } catch (err)", start)]
    assert saved.index("profile = result.profile;") < saved.index("await showProfileReading(operation,")
    show = source[source.index("async function showProfileReading"):source.index("async function reconcileProfileSave")]
    assert show.index("fillForm(profile);") < show.index('$("profile-card").hidden = true')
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
const elements = {}, profile = null, saveOperation = null;
function syncSaveButton() {}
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
