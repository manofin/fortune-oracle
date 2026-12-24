"""The public yut lots: 64 sourced phrases, drawn in the browser and never stored."""
from itertools import product
from pathlib import Path
import re
import subprocess

from fontTools.ttLib import TTFont

from _harujido_paths import repo_path
from test_harujido_web import app, session  # noqa: F401  (pytest fixture; also adds web/ to the path)
from harujido_web import metrics, yut
from metrics_report import read_counts

STATIC = Path(repo_path("web/harujido_web/static"))
RECORD = Path(repo_path("docs/YUT_SOURCES.md")).read_text(encoding="utf-8")

def hexagram_names():
    """King Wen order."""
    pairs = {"小畜", "同人", "大有", "噬嗑", "无妄", "大畜", "大過", "大壯", "明夷", "家人", "歸妹", "中孚", "小過",
             "旣濟", "未濟"}
    text = ("乾坤屯蒙需訟師比 小畜 履泰否 同人 大有 謙豫隨蠱臨觀 噬嗑 賁剝復 无妄 大畜 頤 大過 坎離咸恒遯 大壯 晉 "
            "明夷 家人 睽蹇解損益夬姤萃升困井革鼎震艮漸 歸妹 豊旅巽兌渙節 中孚 小過 旣濟 未濟")
    return [name for part in text.split() for name in ([part] if part in pairs else part)]


# The same order, bottom line first.
LINES = ("111111 000000 100010 010001 111010 010111 010000 000010 111011 110111 111000 000111 101111 111101 001000 "
         "000100 100110 011001 110000 000011 100101 101001 000001 100000 100111 111001 100001 011110 010010 101101 "
         "001110 011100 001111 111100 000101 101000 101011 110101 001010 010100 110001 100011 111110 011111 000110 "
         "011000 010110 011010 101110 011101 100100 001001 001011 110100 101100 001101 011011 110110 010011 110010 "
         "110011 001100 101010 010101").split()


def test_lots_cover_every_throw_once_with_complete_sourced_text():
    assert [lot["throws"] for lot in yut.LOTS] == ["".join(throw) for throw in product("1234", repeat=3)]
    for lot in yut.LOTS:
        assert re.fullmatch(r"[\u3400-\u9fff]{4}", lot["text"]) and re.fullmatch(r"[가-힣]{4}", lot["reading"])
        assert lot["translation"].endswith("요.") and lot["suggestion"].endswith("요.")
        assert f"| {lot['throws']} | {lot['hexagram']} | {lot['text']} |" in RECORD
    for field in ("text", "translation", "suggestion", "hexagram"):
        assert len({lot[field] for lot in yut.LOTS}) == 64, field
    assert {lot["throws"]: lot["variant"] for lot in yut.LOTS if "variant" in lot} == {
        "131": "鶴失羽翼", "144": "貧者得寶", "324": "貓兒得鼠"}
    assert all(url.startswith("https://") and url in RECORD for url in yut.SOURCES.values())


def test_one_rule_derives_every_recorded_hexagram_from_its_throws():
    """The book's hexagram names check the order: a swapped or missing lot breaks the rule."""
    names = dict(zip(LINES, hexagram_names(), strict=True))
    pairs = {"1": "11", "2": "10", "3": "01", "4": "00"}
    for lot in yut.LOTS:
        first, second, third = (pairs[digit] for digit in lot["throws"])
        lines = second[1] + third + first + second[0]
        assert names[lines] == lot["hexagram"], lot["throws"]


def test_page_is_public_and_lists_sources_without_a_session(app):
    client = app.test_client()
    for path in ("/yut", "/yut/"):
        response = client.get(path)
        assert response.status_code == 200 and "Set-Cookie" not in response.headers
    page = response.text
    assert page.count("data-lot=") == 64 and page.count("data-variant=") == 3
    for lot in yut.LOTS:
        assert lot["text"] in page and lot["translation"] in page
    assert all(f'href="{url}"' in page for url in yut.SOURCES.values())
    # The page separates the book from the site's own words and states what is unchecked.
    assert "우리말 풀이는 하루지도가 옮겼고" in page and "아직 대조하지 못했어요" in page
    assert client.get("/assets/share/yut.png").status_code == 200
    assert {(r["view"], r["count"]) for r in read_counts(app.config["WEB_STORE"])} == {("yut_v1", 2)}


def test_share_measurements_need_no_profile_and_reject_a_draw(app):
    client = app.test_client()
    headers = {**session(client), "Origin": "http://localhost"}
    for event in ("shared_link_visit", "share_requested"):
        assert client.post("/api/events", headers=headers, json={"event": event, "view": metrics.YUT}).status_code == 202
        assert client.post("/api/events", headers=headers, json={"event": event, "view": "111"}).status_code == 400


def test_script_keeps_the_draw_in_the_page():
    script = (STATIC / "yut.js").read_text(encoding="utf-8")
    assert "crypto.getRandomValues" in script and "Math.random" not in script
    for storage in ("localStorage", "sessionStorage", "document.cookie", "innerHTML"):
        assert storage not in script
    assert set(re.findall(r'"(/api/[a-z/]+)"', script)) == {"/api/session", "/api/events"}
    subprocess.run(["node", "--check", str(STATIC / "yut.js")], check=True)


def test_page_font_and_home_core_cover_the_page_without_other_downloads():
    faces = [TTFont(STATIC / f"fonts/{name}.woff2").getBestCmap() for name in ("pretendard-core", "harujido-yut")]
    copy = "".join((STATIC / name).read_text(encoding="utf-8") for name in ("yut.html", "yut.js", "../yut_lots.json"))
    missing = {char for char in copy if ord(char) >= 32 and not any(ord(char) in face for face in faces)}
    assert not missing, sorted(missing)


def test_readings_are_consistent_and_no_lot_is_graded_by_us():
    readings = {}
    for lot in yut.LOTS:
        for char, sound in zip(lot["text"], lot["reading"], strict=True):
            readings.setdefault(char, set()).add(sound)
        assert not re.search("길하|길흉|불길|흉하|대길|운이", lot["suggestion"]), lot["throws"]
    # Only 龍 changes, by the initial-sound rule: 용입대해 but 어변성룡.
    assert {char: sounds for char, sounds in readings.items() if len(sounds) > 1} == {"龍": {"용", "룡"}}
    assert readings["復"] == {"부"} and readings["龜"] == {"귀"}
