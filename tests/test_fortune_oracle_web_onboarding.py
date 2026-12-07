"""Offline contracts for the first-visit step-by-step input dialog (#onboarding).

The browser behaviour is exercised by scripts/check_fortune_web_onboarding_browser.py;
these tests pin the rules that must not drift without a deliberate change:
the 시진 representative times, the 자시 split, the shared save contract and privacy.
"""
from pathlib import Path
import json
import re
import subprocess

import pytest

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "web/fortune_web/static"
APP = (STATIC / "app.js").read_text(encoding="utf-8")
HTML = (STATIC / "index.html").read_text(encoding="utf-8")


def wizard_source():
    start = APP.index("const SIJIN = [")
    end = APP.index("})();", APP.index("const onboarding = (() => {")) + len("})();")
    return APP[start:end]


def sijin_table():
    start = APP.index("const SIJIN = [")
    end = APP.index("];", start) + 2
    result = subprocess.run(["node", "-e", APP[start:end] + "\nprocess.stdout.write(JSON.stringify(SIJIN));"],
                            capture_output=True, text=True, check=True)
    return json.loads(result.stdout)


def minutes(clock):
    hours, mins = map(int, clock.split(":"))
    return hours * 60 + mins


def test_sijin_representative_time_is_the_midpoint_inside_each_range():
    table = sijin_table()
    assert len(table) == 13
    covered = []
    for key, label, clock_range, time in table:
        start, end = (int(x) for x in re.fullmatch(r"(\d+)~(\d+)시", clock_range).groups())
        assert re.fullmatch(r"\d{2}:\d{2}", time), time
        assert start * 60 <= minutes(time) < end * 60, (label, clock_range, time)
        assert minutes(time) == (start + end) * 30, (label, time)      # midpoint of the clock range
        covered.append((start, end))
    # Together the ranges tile one civil day 0~24시 without gaps or overlaps.
    covered.sort()
    assert covered[0][0] == 0 and covered[-1][1] == 24
    assert all(a[1] == b[0] for a, b in zip(covered, covered[1:]))
    by_key = {row[0]: row for row in table}
    assert by_key["o"][1:] == ["오시", "11~13시", "12:00"]


def test_jasi_is_split_so_the_entered_civil_date_never_moves():
    by_key = {row[0]: row for row in sijin_table()}
    assert by_key["ja-dawn"][1:] == ["새벽 자시", "0~1시", "00:30"]
    assert by_key["ja-night"][1:] == ["밤 자시", "23~24시", "23:30"]
    # No 자시 entry may represent the night half with a time after midnight.
    assert all(row[3] != "00:00" for row in by_key.values())
    source = wizard_source()
    assert "입력한 날 새벽" in source and "입력한 날 밤" in source
    assert "대표 시각 ${time} 기준" in source


def test_dialog_markup_is_an_accessible_five_step_modal():
    start = HTML.index('<dialog id="onboarding"')
    dialog = HTML[start:HTML.index("</dialog>", start)]
    assert 'aria-modal="true"' in dialog and 'aria-labelledby="ob-title-gender"' in dialog
    steps = re.findall(r'<section class="ob-step" data-step="(\w+)" aria-labelledby="ob-title-\1"', dialog)
    assert steps == ["gender", "date", "time", "name", "confirm"]
    for step in steps:
        assert f'<h2 id="ob-title-{step}" tabindex="-1">' in dialog
    assert 'id="ob-progress" class="sr-only" aria-live="polite"' in dialog
    for field, length in (("ob-year", 4), ("ob-month", 2), ("ob-day", 2)):
        tag = re.search(rf'<input id="{field}"[^>]*>', dialog).group(0)
        assert 'inputmode="numeric"' in tag and f'maxlength="{length}"' in tag, tag
    assert re.search(r'<label id="ob-leap-label" class="check" hidden>', dialog)
    assert 'id="ob-exact-toggle"' in dialog and "정확한 시각 입력" in dialog
    assert "몰라요 · 시간 없이 볼게요" in dialog and 'id="ob-name-skip"' in dialog
    assert "해외에서 태어났어요" in dialog
    assert dialog.count('aria-label="') >= 2      # icon-only back/close buttons are named


def test_dialog_reuses_the_full_form_save_path_and_never_persists_values():
    source = wizard_source()
    assert '$("birth-form").dispatchEvent(new Event("submit", {cancelable:true}))' in source
    assert "fetch(" not in source and "api(" not in source          # no new request path
    for banned in ("localStorage", "sessionStorage", "document.cookie", "location.hash =", "location.search", "indexedDB"):
        assert banned not in source, banned
    # History carries only a marker so the back button can close the dialog.
    pushes = re.findall(r"history\.pushState\(([^;]*)\);", source)
    assert pushes == ['{...(history.state || {}), fortuneOnboarding:true}, ""']
    # The shared submit handler routes field errors back into the dialog.
    assert "onboarding.saved();" in APP and "!onboarding.takeError(err)) showProfileError(err);" in APP
    assert "onboarding.settled();" in APP
    # The full form stays in the page as the fallback and for 정보 수정.
    assert '<form id="birth-form">' in HTML and '<a href="#form-card">정보 수정</a>' in HTML


def test_auto_open_only_without_profile_and_untouched_form():
    source = wizard_source()
    assert "if (!profile && !formTouched && !onboardingDismissed && !saving && !deleting) open({auto:true});" in source
    assert "} else { empty(); onboarding.autoOpen(); }" in APP
    assert '$("birth-form").addEventListener("input", () => { formTouched = true; noteFormStarted(); });' in APP


def test_readme_documents_the_representative_time_rule():
    readme = (REPO / "web/README.md").read_text(encoding="utf-8")
    assert "### 시진 대표 시각 규칙" in readme
    for row in sijin_table():
        assert f"| {row[1]} |" in readme and f"| {row[3]} |" in readme, row
    assert "밤 자시 23~24시" in readme and "새벽 자시 0~1시" in readme


def test_every_dialog_character_is_in_the_bundled_fonts():
    font_tools = pytest.importorskip("fontTools.ttLib")
    covered = set()
    for name in ("pretendard-variable.woff2", "fortune-korean.woff2"):
        covered |= set(font_tools.TTFont(str(STATIC / "fonts" / name)).getBestCmap())
    start = HTML.index('<dialog id="onboarding"')
    text = HTML[start:HTML.index("</dialog>", start)] + wizard_source()
    missing = sorted({char for char in text if ord(char) > 127 and ord(char) not in covered})
    assert not missing, "".join(missing)
