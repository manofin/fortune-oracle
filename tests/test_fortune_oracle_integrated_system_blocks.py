"""COLOR-02: every integrated body paragraph carries the system that wrote it.

The web page tints paragraphs from these server tags only; it never guesses a
system from the sentence. The legacy string fields stay byte-identical.
"""
from test_fortune_oracle_integrated_boundary import PROFILE, build, complete_cards


LABEL = {"saju": "사주", "ziwei": "자미두수", "western": "서양 점성술", "vedic": "베딕 점성술", "qimen": "기문둔갑"}
SYSTEMS = set(LABEL)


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
    assert block["system"] == "cross" and block["systems"] == list(LABEL)
    assert all(label in block["text"] for label in LABEL.values())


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


def test_basis_and_limit_chapters_tag_each_method_and_its_limits(monkeypatch):
    result = build(monkeypatch, complete_cards())
    chapters = {chapter["id"]: chapter for chapter in result["chapters"]}
    basis = chapters["basis"]["paragraph_blocks"]
    assert [block["system"] for block in basis] == list(LABEL)
    for block in basis:
        assert block["text"].startswith(LABEL[block["system"]] + ":")
    limits = chapters["limits"]["paragraph_blocks"]
    assert all(block["systems"] == [] for block in limits[:-2])
    assert limits[-2]["system"] == "ziwei" and limits[-2]["text"].startswith("자미두수는")
    assert limits[-1]["system"] == "qimen" and limits[-1]["text"].startswith("기문둔갑은")


def test_unknown_time_only_badges_bazi_in_the_reading(monkeypatch):
    profile = {key: value for key, value in PROFILE.items() if key != "birth_time"}
    result = build(monkeypatch, complete_cards(), profile)
    assert result["cross_summary_block"]["systems"] == ["saju"]
    for chapter in result["chapters"]:
        if chapter["id"] == "basis":
            continue  # the basis chapter gives each excluded method its own explanation
        for block in chapter["paragraph_blocks"] + [chapter["basis_block"]]:
            assert set(block["systems"]) <= {"saju"}, (chapter["id"], block)
