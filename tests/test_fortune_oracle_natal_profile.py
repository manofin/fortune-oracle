"""Independent lookup checks using only synthetic pillar dictionaries."""
import pytest

from hermes_ext.fortune_oracle.natal_profile import build_natal_profile

STEMS = "甲乙丙丁戊己庚辛壬癸"
BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
EXAMPLE = dict(year="乙丑", month="己丑", day="丁卯", time="丙午")


def test_synthetic_profile_and_incomplete_pillars():
    facts = build_natal_profile(EXAMPLE)
    assert facts["day_master"] == dict(stem="丁", element="화", name="정화", image="촛불·등화")
    assert facts["day_pillar_nayin"] == dict(hanja="爐中火", element="화", name="노중화", image="화로 안의 불")
    assert facts["pillars"]["day"] == dict(stem_ten_god="일간", branch_main_qi="乙",
                                          branch_ten_god="편인", stage=dict(name="병", hanja="病"))
    assert facts["group_counts"] == {"비겁": 2, "식상": 3, "재성": 0, "관성": 0, "인성": 2}
    assert facts["ten_god_counts"] == {"비견": 1, "겁재": 1, "식신": 3, "상관": 0, "편재": 0,
                                      "정재": 0, "편관": 0, "정관": 0, "편인": 2, "정인": 0}
    for missing in (None, "", "甲丑"):
        partial = build_natal_profile({**EXAMPLE, "time": missing})
        assert set(partial["pillars"]) == {"year", "month", "day"}
        assert sum(partial["group_counts"].values()) == 5
        assert build_natal_profile({**EXAMPLE, "day": missing}) is None
    assert build_natal_profile({**EXAMPLE, "time": "丁巳"})["pillars"]["time"]["stem_ten_god"] == "비견"


NAYIN = """해중금 노중화 대림목 노방토 검봉금 산두화 간하수 성두토 백랍금 양류목 천중수 옥상토
벽력화 송백목 장류수 사중금 산하화 평지목 벽상토 금박금 복등화 천하수 대역토 차천금 상자목
대계수 사중토 천상화 석류목 대해수""".split()


@pytest.mark.parametrize("index", range(60))
def test_each_sexagenary_day(index):
    day = STEMS[index % 10] + BRANCHES[index % 12]
    nayin = build_natal_profile({"day": day})["day_pillar_nayin"]
    assert nayin["name"] == NAYIN[index // 2]
    assert nayin["element"] == NAYIN[index // 2][-1]
    assert nayin["image"] and len(nayin["hanja"]) == 3


@pytest.mark.parametrize("stem,branches_in_stage_order", list(zip(STEMS, (
    "亥子丑寅卯辰巳午未申酉戌", "午巳辰卯寅丑子亥戌酉申未", "寅卯辰巳午未申酉戌亥子丑",
    "酉申未午巳辰卯寅丑子亥戌", "寅卯辰巳午未申酉戌亥子丑", "酉申未午巳辰卯寅丑子亥戌",
    "巳午未申酉戌亥子丑寅卯辰", "子亥戌酉申未午巳辰卯寅丑", "申酉戌亥子丑寅卯辰巳午未",
    "卯寅丑子亥戌酉申未午巳辰",
))))
def test_stages_for_every_day_master(stem, branches_in_stage_order):
    stages = []
    for branch in branches_in_stage_order:
        pillar = "甲乙"[BRANCHES.index(branch) % 2] + branch
        facts = build_natal_profile({"day": stem + "子丑"[STEMS.index(stem) % 2], "month": pillar})
        stages.append(facts["pillars"]["month"]["stage"]["name"])
    assert stages == "장생 목욕 관대 건록 제왕 쇠 병 사 묘 절 태 양".split()


def test_ten_god_polarity_for_all_ten_targets_and_every_branch_main_qi():
    gods = "비견 겁재 식신 상관 편재 정재 편관 정관 편인 정인".split()
    for i, target in enumerate(STEMS):
        source = {"day": "甲子", "year": target + "子丑"[i % 2]}
        assert build_natal_profile(source)["pillars"]["year"]["stem_ten_god"] == gods[i]
    for i, (branch, main_qi) in enumerate(zip(BRANCHES, "癸己甲乙戊丙丁己庚辛戊壬")):
        source = {"day": "甲子", "year": "甲乙"[i % 2] + branch}
        year = build_natal_profile(source)["pillars"]["year"]
        assert (year["branch_main_qi"], year["branch_ten_god"]) == (main_qi, gods[STEMS.index(main_qi)])
