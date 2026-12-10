"""COLOR-02: every integrated body paragraph carries the system that wrote it.

The web page tints paragraphs from these server tags only; it never guesses a
system from the sentence. The legacy string fields stay byte-identical.
"""
from hermes_ext.fortune_oracle import integrated_report as report
from hermes_ext.fortune_oracle.oracle_method_card import OracleMethodCard


PROFILE = {"birth_date": "1996-04-18", "birth_time": "09:30", "timezone": "Asia/Seoul", "gender": "female"}
BACKENDS = {"bazi": "lunar-javascript", "ziwei": "ziwei-iztro-adapter",
            "western": "skyfield-jpl-de440s", "vedic": "skyfield-jpl-de440s-lahiri"}
SYSTEMS = {"saju", "ziwei", "western", "vedic"}
LABEL = {"saju": "사주", "ziwei": "자미두수", "western": "서양 점성술", "vedic": "베딕 점성술"}


def card(method, facts):
    return OracleMethodCard(method=method, status="runnable", calculation_mode="computed",
                            backend=BACKENDS[method], facts=facts, interpretation="")


def complete_cards():
    return [card("bazi", {"eight_char": {"year": "甲子", "month": "甲寅", "day": "甲寅", "time": "己巳"},
                          "elements": {"목": 5, "화": 1, "토": 1, "금": 0, "수": 1}}),
            card("ziwei", {"ming_gong": {"index": 0}, "stars": {"0": ["天機"]}, "sihua": {"權": {"star": "文昌"}}}),
            card("western", {"planet_positions": [{"name": "Sun", "longitude": 65.0}]}),
            card("vedic", {"graha_positions": [{"name": "Moon", "rashi": "Mithuna", "degree": 5.0}]})]


def build(monkeypatch, cards, profile=None):
    monkeypatch.setattr(report, "adapt_all", lambda *_args, **_kwargs: cards)
    return report.build_integrated_report(PROFILE if profile is None else profile)


def assert_block(block, text):
    assert block["text"] == text
    assert block["system"] in SYSTEMS | {"cross"}
    assert set(block["systems"]) <= SYSTEMS and len(set(block["systems"])) == len(block["systems"])
    if block["system"] != "cross":
        assert block["systems"] == [block["system"]]


def test_every_body_paragraph_has_a_structured_system_tag(monkeypatch):
    result = build(monkeypatch, complete_cards())
    assert_block(result["cross_summary_block"], result["cross_summary"])
    for chapter in result["chapters"]:
        assert [block["text"] for block in chapter["paragraph_blocks"]] == chapter["paragraphs"]
        for block, text in zip(chapter["paragraph_blocks"], chapter["paragraphs"]):
            assert_block(block, text)
        assert_block(chapter["basis_block"], chapter["basis"])


def test_cross_summary_is_neutral_and_badges_only_the_systems_it_compares(monkeypatch):
    result = build(monkeypatch, complete_cards())
    block = result["cross_summary_block"]
    # The summary compares saju, ziwei and western; vedic is not part of it.
    assert block["system"] == "cross" and block["systems"] == ["saju", "ziwei", "western"]


def test_single_system_theme_paragraphs_are_written_by_that_system(monkeypatch):
    result = build(monkeypatch, complete_cards())
    singles = [block for chapter in result["chapters"] if chapter["group"] == "themes"
               for block in chapter["paragraph_blocks"] if block["system"] != "cross"]
    assert singles, "the fixture should produce at least one single-system theme paragraph"
    for block in singles:
        # The sentence names its own system first; a mis-tag would name another one.
        assert block["text"].startswith(LABEL[block["system"]]), block
    for chapter in result["chapters"]:
        for block in chapter["paragraph_blocks"]:
            if block["system"] == "cross" and block["systems"] and chapter["group"] == "themes":
                named = [s for s in block["systems"] if LABEL[s] in block["text"]]
                assert named == block["systems"] or "방향" in block["text"], block


def test_basis_and_limit_chapters_tag_each_method_and_the_ziwei_limit(monkeypatch):
    result = build(monkeypatch, complete_cards())
    chapters = {chapter["id"]: chapter for chapter in result["chapters"]}
    basis = chapters["basis"]["paragraph_blocks"]
    assert [block["system"] for block in basis] == ["saju", "ziwei", "western", "vedic"]
    for block in basis:
        assert block["text"].startswith(LABEL[block["system"]] + ":")
    limits = chapters["limits"]["paragraph_blocks"]
    assert [block["systems"] for block in limits[:-1]] == [[]] * (len(limits) - 1)
    assert limits[-1]["system"] == "ziwei" and limits[-1]["text"].startswith("자미두수는")


def test_unknown_time_never_badges_ziwei_where_it_was_excluded(monkeypatch):
    profile = {key: value for key, value in PROFILE.items() if key != "birth_time"}
    result = build(monkeypatch, complete_cards(), profile)
    assert "ziwei" not in result["cross_summary_block"]["systems"]
    for chapter in result["chapters"]:
        if chapter["id"] == "basis":
            continue  # the basis chapter's ziwei line explains the exclusion itself
        for block in chapter["paragraph_blocks"] + [chapter["basis_block"]]:
            assert "ziwei" not in block["systems"], (chapter["id"], block)
