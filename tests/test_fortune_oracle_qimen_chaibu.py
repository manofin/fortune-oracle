"""Verify the question-time Chai Bu board against the three native engine records."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
from statistics import median
import sys
from threading import Barrier
from time import perf_counter_ns

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins"))
from hermes_ext.fortune_oracle import ephemeris
from hermes_ext.fortune_oracle.qimen_chaibu import (
    calculate_qimen_at, calculate_qimen_board, detect_qimen_formations,
)
from hermes_ext.fortune_oracle.solar_terms import find_solar_term_instant

FIXTURE = json.loads((Path(__file__).parent / "fixtures/qimen_golden_v1.json").read_text())
ADOPTED = [case for case in FIXTURE["cases"] if case["status"] == "adopted"]
SCALARS = ("dun", "ju", "yuan", "zhi_fu_star", "zhi_shi_door")
LAYERS = ("earth_stem", "heaven_stem", "door", "star", "deity")
DEITIES = {"值符", "騰蛇", "太陰", "六合", "白虎", "玄武", "九地", "九天"}


def _reference(case):
    return case["source_outputs"][case["expected_source"]]


def _calculate(expected):
    return calculate_qimen_board(jie_qi=expected["jie_qi"], **{
        name + "_pillar": pillar for name, pillar in expected["four_pillars"].items()
    })


def _board_for_case(case_id):
    return _calculate(_reference(next(c for c in ADOPTED if c["id"] == case_id)))


def _core_fields(board):
    """The 50 fields on which an independent native run can vote."""
    return {
        **{field: board[field] for field in SCALARS},
        "palaces": {
            number: {layer: cell[layer] for layer in LAYERS}
            for number, cell in board["palaces"].items()
        },
    }


def test_fixture_consensus_and_coverage():
    cases = FIXTURE["cases"]
    assert FIXTURE["rule_version"] == "qimen-chaibu-v1" and FIXTURE["schema_version"] == 1
    assert len({case["id"] for case in cases}) == len({case["timestamp"] for case in cases}) == 30
    assert len(ADOPTED) == 27
    assert set(FIXTURE["sources"]) == {"kinqimen", "bigfish", "taobi"}
    for case in cases:
        outputs = case["source_outputs"]
        assert outputs.keys() == FIXTURE["sources"].keys()
        expected = outputs["bigfish"]
        votes = {name for name, result in outputs.items()
                 if _core_fields(result) == _core_fields(expected)}
        assert sorted(votes) == sorted(case["agreeing_sources"]), case["id"]
        if case["status"] == "disputed":
            assert case["reason"] and case["expected_source"] is None
            assert {"late_zi_day_rollover", "outer_heaven_stems"}.intersection(case["observations"])
            continue
        assert case["status"] == "adopted"
        assert case["expected_source"] in votes and len(votes) >= 2
        assert set(expected["palaces"]) == set("123456789")
        assert expected["palaces"]["5"]["heaven_stem"] is None
        assert {p["deity"] for p in expected["palaces"].values()} == DEITIES | {None}
        # Taobi's horse and void fields are adapter projections. Only the other
        # two engines report these markers independently.
        for field in ("horse_branch", "horse_palace", "void_branches", "void_palaces"):
            assert expected[field] == outputs["kinqimen"][field]
        for result in outputs.values():
            assert result["jie_qi"] == expected["jie_qi"]
            for name in ("day", "hour"):
                assert result["four_pillars"][name] == expected["four_pillars"][name]
            for field in SCALARS:
                assert result[field] == expected[field]
            for number, cell in expected["palaces"].items():
                for layer in LAYERS:
                    actual = result["palaces"][number][layer]
                    if layer == "heaven_stem" and number == "5":
                        assert actual in (None, cell["earth_stem"])
                    elif layer == "deity" and actual in ("朱雀", "勾陳"):
                        assert expected["dun"] == "阳遁"
                        assert cell[layer] == {"朱雀": "玄武", "勾陳": "白虎"}[actual]
                    else:
                        assert actual == cell[layer], (case["id"], number, layer)
    assert {(_reference(case)["dun"], _reference(case)["yuan"]) for case in ADOPTED} == {
        (dun, yuan) for dun in ("阳遁", "阴遁") for yuan in ("上元", "中元", "下元")
    }
    assert {target for case in ADOPTED for target in case["formation_targets"]} == {
        "fuyin", "fanyin", "qinglong_fanshou", "feiniao_diexue", "sanqi_deshi", "wubuyushi", "menpo",
    }


def _assert_reference(board, expected):
    assert _core_fields(board) == _core_fields(expected)
    for field in ("jie_qi", "four_pillars", "xun_shou", "zhi_fu_palace", "zhi_shi_palace",
                  "horse_branch", "horse_palace", "void_branches", "void_palaces"):
        assert board[field] == expected[field], field
    lodging = expected["lodging"]
    for plate in ("earth", "heaven"):
        attached = {p["palace_num"]: p[f"attached_{plate}_stem"] for p in board["palaces"].values()
                    if p[f"attached_{plate}_stem"] is not None}
        assert attached == {lodging[f"{plate}_host_palace"]: lodging["attached_stem"]}


@pytest.mark.parametrize("case", ADOPTED, ids=[c["id"] for c in ADOPTED])
def test_offline_golden_board(case):
    expected = _reference(case)
    board = _calculate(expected)
    _assert_reference(board, expected)
    assert board["solar_term_source"] == board["four_pillars_source"] == "provided"
    formations = detect_qimen_formations(board)
    for target in case["formation_targets"]:
        assert formations[target]["present"], target


def test_board_metadata_and_returned_state_are_per_call():
    board = _board_for_case("QMV1-01")
    assert (board["schema_version"], board["rule_version"]) == (1, "qimen-chaibu-v1")
    assert board["conventions"]["method"] == "拆補"
    assert board["conventions"]["plate"] == "轉盤"
    assert board["conventions"]["center"] == "寄坤"
    assert (board["method"], board["pai_ju"], board["ju_day"]) == ("拆補", "陽遁三局上元", "戊癸日")
    assert (board["xun_shou"], board["xun_yin"], board["tian_yi"]) == ("甲寅", "癸", "天禽")
    for number, trigram in enumerate("坎坤震巽中乾兌艮離", 1):
        cell = board["palaces"][str(number)]
        assert (cell["palace_num"], cell["trigram"]) == (number, trigram)
    board["conventions"]["deities"].clear()
    board["palaces"]["2"].clear()
    board["void_branches"].clear()
    fresh = _board_for_case("QMV1-01")
    assert set(fresh["conventions"]["deities"]) == DEITIES
    assert fresh["palaces"]["2"]["attached_earth_stem"] == "庚"
    assert fresh["void_branches"] == ["子", "丑"]


def test_chai_bu_ju_for_all_24_terms_and_three_yuan():
    # Traditional upper/middle/lower ju groupings. 甲子, 己巳 and 甲戌
    # start the three successive five-day yuan of the sexagenary cycle.
    groups = (
        ("冬至 驚蟄", "174"), ("小寒", "285"), ("大寒 春分", "396"), ("立春", "852"),
        ("雨水", "963"), ("清明 立夏", "417"), ("穀雨 小滿", "528"), ("芒種", "639"),
        ("夏至 白露", "936"), ("小暑", "825"), ("大暑 秋分", "714"), ("立秋", "258"),
        ("處暑", "147"), ("寒露 立冬", "693"), ("霜降 小雪", "582"), ("大雪", "471"),
    )
    for terms, sequence in groups:
        for term in terms.split():
            for day, ju in zip(("甲子", "己巳", "甲戌"), sequence, strict=True):
                board = calculate_qimen_board(jie_qi=term, year_pillar="甲辰", month_pillar="丙寅",
                                              day_pillar=day, hour_pillar="甲子")
                assert board["ju"] == int(ju), (term, day)


def test_invalid_board_inputs():
    valid = dict(jie_qi="立春", year_pillar="甲辰", month_pillar="丙寅",
                 day_pillar="戊戌", hour_pillar="庚申")
    for key in valid:
        with pytest.raises(ValueError):
            calculate_qimen_board(**(valid | {key: "甲丑"}))  # invalid sexagenary pair
    with pytest.raises(ValueError, match="four_pillars"):
        calculate_qimen_at(datetime(2024, 2, 4), four_pillars={})
    with pytest.raises(ValueError, match="gap"):
        calculate_qimen_at(datetime(2024, 3, 10, 2, 30), tz="America/New_York")


def _assert_warm_board_timings(calculate, label):
    expected_boards = {case["id"]: calculate(case) for case in ADOPTED}
    start = Barrier(16)

    def worker(offset):
        runs = []
        start.wait(timeout=10)
        for i in range(20):
            case = ADOPTED[(offset + i) % len(ADOPTED)]
            then = perf_counter_ns()
            board = calculate(case)
            runs.append((perf_counter_ns() - then, case, board))
        return runs

    with ThreadPoolExecutor(max_workers=16) as pool:
        samples = [sample for runs in pool.map(worker, range(16)) for sample in runs]
    assert len(samples) == 320
    # Verify after the burst so a subsequent call mutating earlier results is caught.
    for _, case, board in samples:
        assert board == expected_boards[case["id"]], case["id"]
        _assert_reference(board, _reference(case))
    concurrent_us = median(duration for duration, _, _ in samples) / 1000
    print(f"{label} median across 320 concurrent calls: {concurrent_us:.1f} µs")
    # Concurrent wall time includes the wait to resume on a busy CI runner.
    assert concurrent_us < 50_000

    durations = []
    for i in range(50):
        case = ADOPTED[i % len(ADOPTED)]
        then = perf_counter_ns()
        board = calculate(case)
        durations.append(perf_counter_ns() - then)
        assert board == expected_boards[case["id"]], case["id"]
    sequential_us = median(durations) / 1000
    print(f"{label} median across 50 warm single-thread calls: {sequential_us:.1f} µs")
    assert sequential_us < 1_000


def test_mixed_boards_in_16_threads():
    _assert_warm_board_timings(lambda case: _calculate(_reference(case)), "Offline")


@pytest.mark.astronomy
def test_timestamp_boards_with_de440s():
    zone = "Asia/Shanghai"
    for case in ADOPTED:
        dt = datetime.fromisoformat(case["timestamp"])
        board = calculate_qimen_at(dt, tz=zone)
        _assert_reference(board, _reference(case))
        assert board["solar_term_source"] == "skyfield-de440s"
        assert board["four_pillars_source"] == "local-civil"

    _assert_warm_board_timings(
        lambda case: calculate_qimen_at(datetime.fromisoformat(case["timestamp"]), tz=zone),
        "DE440s",
    )

    # The exact boundary, presented in three different clocks. Supplied pillars
    # remain authoritative even when the local wall clock implies other pillars.
    entry = find_solar_term_instant(2026, 315)
    pillars = {"year": "甲辰", "month": "己巳", "day": "乙亥", "hour": "丁丑"}
    for dt, term in ((entry - timedelta(microseconds=1), "大寒"), (entry, "立春")):
        board = calculate_qimen_at(dt.astimezone(timezone.utc), four_pillars=pillars)
        expected = _calculate({"jie_qi": term, "four_pillars": pillars})
        assert board == expected | {"solar_term_source": "skyfield-de440s"}
        assert calculate_qimen_at(dt.replace(tzinfo=None), four_pillars=pillars) == board

    # This only checks our documented fallback clock against Bazi's convention.
    # The two late-Zi records remain excluded from native golden assertions.
    late = calculate_qimen_at(datetime(2024, 8, 4, 23), tz=zone)
    midnight = calculate_qimen_at(datetime(2024, 8, 5), tz=zone)
    assert late["four_pillars"]["day"] == "庚子"
    assert midnight["four_pillars"]["day"] == "辛丑"
    assert late["four_pillars"]["hour"] == midnight["four_pillars"]["hour"] == "戊子"


@pytest.mark.astronomy
def test_timestamp_revalidates_retargeted_kernel(tmp_path, monkeypatch):
    target = ephemeris.kernel_path().resolve(strict=True)
    alias = tmp_path / "ephemeris.bsp"
    alias.symlink_to(target)
    monkeypatch.setenv("FORTUNE_EPHEMERIS_PATH", str(alias))
    dt = datetime(2026, 2, 6)
    assert calculate_qimen_at(dt)["jie_qi"] == "立春"

    # Same path, size and modification time. Following the alias must still
    # identify the new file and verify its digest before using the cached year.
    replacement = tmp_path / "different.bsp"
    stat = target.stat()
    with replacement.open("wb") as f:
        f.truncate(stat.st_size)
    os.utime(replacement, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    alias.unlink()
    alias.symlink_to(replacement)
    with pytest.raises(ephemeris.EphemerisUnavailable, match="integrity check failed"):
        calculate_qimen_at(dt)


@pytest.mark.parametrize(("case_id", "name", "palaces"), [
    ("QMV1-17", "fuyin", [1, 2, 3, 4, 6, 7, 8, 9]),
    ("QMV1-20", "fanyin", [1, 2, 3, 4, 6, 7, 8, 9]),
    ("QMV1-15", "qinglong_fanshou", [1]),
    ("QMV1-22", "feiniao_diexue", [6]),
    ("QMV1-16", "sanqi_deshi", [3]),
    ("QMV1-24", "wubuyushi", []),
    ("QMV1-16", "menpo", [1, 8]),  # 生門(土) over 坎(水), 傷門(木) over 艮(土)
])
def test_golden_formation_witnesses(case_id, name, palaces):
    row = detect_qimen_formations(_board_for_case(case_id))[name]
    assert row["present"]
    assert row["palaces"] == palaces


def test_star_and_door_wheels_can_align_separately():
    # Stars and stems are opposite their homes, while every door is at home.
    rules = detect_qimen_formations(_board_for_case("QMV1-24"))
    for key, expected in (("fuyin", (False, False, True)), ("fanyin", (True, True, False))):
        row = rules[key]
        assert (row["stems"], row["stars"], row["doors"]) == expected
        assert not row["present"]


@pytest.mark.parametrize(("num", "stem"), [("9", "heaven_stem"), ("2", "attached_heaven_stem")])
def test_full_alignment_checks_every_moving_stem(num, stem):
    board = _board_for_case("QMV1-17")
    board["palaces"][num][stem] = None
    fuyin = detect_qimen_formations(board)["fuyin"]
    assert not fuyin["present"] and not fuyin["stems"]
    assert fuyin["stars"] and fuyin["doors"]


def test_dragon_and_bird_respect_stem_order_and_menpo_has_direction():
    dragon = detect_qimen_formations(_board_for_case("QMV1-15"))
    bird = detect_qimen_formations(_board_for_case("QMV1-22"))
    assert not dragon["feiniao_diexue"]["present"] and not bird["qinglong_fanshou"]["present"]
    assert dragon["menpo"]["palaces"] == [8]  # 杜門(木) over 艮(土)
    assert not bird["menpo"]["present"]  # All doors occupy their home palaces.
    assert not detect_qimen_formations(_board_for_case("QMV1-24"))["sanqi_deshi"]["present"]


def test_sanqi_includes_a_hosted_heaven_stem_at_the_duty_door():
    board = calculate_qimen_board(jie_qi="大寒", year_pillar="癸卯", month_pillar="乙丑",
                                  day_pillar="甲戌", hour_pillar="丙寅")
    duty = board["palaces"][str(board["zhi_shi_palace"])]
    assert (duty["palace_num"], duty["heaven_stem"], duty["attached_heaven_stem"]) == (8, "癸", "乙")
    row = detect_qimen_formations(board)["sanqi_deshi"]
    assert row["present"] and row["palaces"] == [8]


def test_wubuyushi_across_all_ten_day_stems_and_twelve_hours():
    # Read the complete hour from the traditional table. In particular, on 己
    # and 庚 days a second hour shares the controlling stem near the day's end.
    days = ("甲子", "乙丑", "丙寅", "丁卯", "戊辰", "己巳", "庚午", "辛未", "壬申", "癸酉")
    expected_hours = ("庚午", "辛巳", "壬辰", "癸卯", "甲寅", "乙丑", "丙子", "丁酉", "戊申", "己未")
    stems = "甲乙丙丁戊己庚辛壬癸"
    for day_offset, (day, expected) in enumerate(zip(days, expected_hours)):
        for hour_index, branch in enumerate("子丑寅卯辰巳午未申酉戌亥"):
            hour = stems[(2 * day_offset + hour_index) % 10] + branch
            board = calculate_qimen_board(jie_qi="大暑", year_pillar="甲辰", month_pillar="辛未",
                                          day_pillar=day, hour_pillar=hour)
            row = detect_qimen_formations(board)["wubuyushi"]
            assert row["present"] == (hour == expected), (day, hour)


def test_all_seven_formation_descriptions_are_reflective_korean():
    rules = detect_qimen_formations(_board_for_case("QMV1-20"))
    assert set(rules) == {"fuyin", "fanyin", "qinglong_fanshou", "feiniao_diexue",
                          "sanqi_deshi", "wubuyushi", "menpo"}
    forbidden = ("필연", "반드시", "무조건", "운명", "재앙", "흉", "두려", "죽음", "사망",
                 "파산", "재난", "질병", "사고", "파국", "불행", "저주", "위험")
    for row in rules.values():
        copy = row["description"]
        assert any("가" <= char <= "힣" for char in copy)
        assert all(word not in copy for word in forbidden)
