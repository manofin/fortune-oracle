"""Synthetic natal summaries must be traceable to the observed pillars."""
import itertools
import json
import re

import pytest

from hermes_ext.fortune_oracle.natal_markers import evaluate_natal_markers
from hermes_ext.fortune_oracle.natal_profile import build_natal_profile
from hermes_ext.fortune_oracle import natal_summary as ns
from hermes_ext.fortune_oracle.natal_summary import build_natal_summary
from hermes_ext.fortune_oracle.yongshen import calculate_yongshen, count_elements_from_eight_char


STEMS = "甲乙丙丁戊己庚辛壬癸"
CYCLE = [STEMS[i % 10] + "子丑寅卯辰巳午未申酉戌亥"[i % 12] for i in range(60)]
BANNED = re.compile(
    r"반드시|무조건|틀림없|확실히|절대로|필연|장담|보장|보증|확정|운명|백분율|퍼센트|[0-9]\s*%|"
    r"불행|망한다|큰일|재앙|파멸|액운|흉운|사고|수술|귀신|파탄|이별|흉폭|사망|단명|요절|병마|이혼|질병|질환|수명|"
    r"의학|진단|처방|치료|발병|투자|주식|매수|매도|수익|대박|부자|횡재|로또|당첨|★|☆|별점|점수|"
    r"대운|세운|월운|대궁|명궁|궁위"
)
NEW_MARKERS = {"삼기귀인", "괴강살", "백호대살", "월덕귀인", "천덕귀인", "문창귀인",
               "학당귀인", "암록", "금여", "양인살", "홍염살", "귀문관살"}
MARKERS = {"태극귀인", "천을귀인", "문곡귀인", "천주귀인", "정록", "현침살"} | NEW_MARKERS


GROUPS = ("비겁", "식상", "재성", "관성", "인성")
ELEMENTS = "목화토금수"
# Endings every line may share; anything else repeated across lines reads as an echo.
SHARED_ROOTS = {"있어", "읽어", "모습", "어울"}


def words(text):
    return [w for w in (raw.strip(".,‘’") for raw in text.split()) if w]


def trigrams(text):
    w = words(text)
    return {tuple(w[i:i + 3]) for i in range(len(w) - 2)}


def roots(text):
    """First two syllables of each word, so 설명하기/설명이 count as the same word."""
    return {w[:2] for w in words(text) if len(w) >= 2} - SHARED_ROOTS


def assert_no_echo(strength, tension, balance):
    assert words(strength)[:2] != words(tension)[:2], (strength, tension)
    assert not trigrams(strength) & trigrams(tension), (strength, tension)
    assert not roots(strength) & roots(tension), (roots(strength) & roots(tension), strength, tension)
    assert not trigrams(balance) & (trigrams(strength) | trigrams(tension)), balance
    assert not roots(balance) & (roots(strength) | roots(tension)), balance


def summary(pillars):
    return build_natal_summary(pillars, build_natal_profile(pillars),
                               evaluate_natal_markers(pillars), calculate_yongshen(pillars))


def check_day_stem_summaries(day_index, known_time):
    tensions = set()
    cited_markers = set()
    for i in range(60):
        # Vary the month stem independently of the year across decades of
        # the cycle so the sample also contains consecutive 삼기 sequences.
        pillars = dict(year=CYCLE[i], month=CYCLE[(7 * i + 3 + i // 10) % 60],
                       day=CYCLE[(day_index + 10 * (i % 6)) % 60])
        if known_time:
            pillars["time"] = CYCLE[(11 * i + 8 + day_index) % 60]
        profile = build_natal_profile(pillars)
        markers = evaluate_natal_markers(pillars)
        yongshen = calculate_yongshen(pillars)
        result = build_natal_summary(pillars, profile, markers, yongshen)
        assert result == summary(pillars)
        assert result["schema_version"] == 1 and result["rule_version"] == "natal-summary-v1"
        assert result["disclaimer"] == "원국 배치에 붙인 전통적 성향 해석이며, 성격·미래를 단정하지 않습니다."
        assert not BANNED.search(json.dumps(result, ensure_ascii=False))
        strength, tension, balance = result["lines"]
        assert [(row["id"], row["label"]) for row in result["lines"]] == [
            ("strength", "강점"), ("tension", "반복되는 양면성"), ("balance", "비어 있는 기운 · 보완 방향")]
        assert all(row["text"].strip() and row["basis"].strip() for row in result["lines"])
        master = profile["day_master"]
        assert result["headline"].startswith(f"{master['name']}({master['image']})")
        assert ("확인된 3주 기준" in result["headline"]) == (not known_time)
        groups = profile["group_counts"]
        top = {group for group in groups if groups[group] == max(groups.values())}
        assert {g for g in groups if g in result["headline"]} == top
        assert ("공동 최다" in result["headline"]) == (len(top) > 1)
        assert all(g in strength["basis"] and g in tension["basis"] for g in top)
        assert_no_echo(strength["text"], tension["text"], balance["text"])
        tensions.add(tension["text"])
        detected = {r.get("label") for r in markers["rules"] if r["status"] == "detected"} & MARKERS
        cited = {label for label in MARKERS if label in strength["text"]}
        assert cited <= detected and len(cited) == int(bool(detected))
        assert all(f"{label} 관찰" in strength["basis"] for label in cited)
        cited_markers.update(cited)
        counts = count_elements_from_eight_char(pillars)
        absent = "·".join(e for e in counts if not counts[e])
        if absent:
            assert f"{absent} 기운이 없어요" in balance["text"]
        else:
            scores = yongshen.strength_score
            lowest = "·".join(e for e in scores if scores[e] == min(scores.values()))
            assert f"{lowest} 기운이 가장 낮아요" in balance["text"]
        zero_groups = "·".join(g for g in groups if not groups[g])
        if zero_groups:
            assert f"{zero_groups} 0자리" in balance["basis"]
        if yongshen.favorable_elements:
            assert f"보완 방향인 {'·'.join(yongshen.favorable_elements)}" in balance["text"]
    assert len(tensions) >= 5
    return cited_markers


@pytest.mark.parametrize("known_time", [True, False])
def test_calculated_basis_and_language_across_pillars(known_time):
    cited = set()
    for day_index in range(10):
        cited.update(check_day_stem_summaries(day_index, known_time))
    assert NEW_MARKERS <= cited, NEW_MARKERS - cited


def test_master_changes_the_scene_at_fixed_dominant_group():
    texts = []
    for stem, branch in zip(STEMS, "寅卯午巳辰未申酉子亥"):
        # Repeat a single stem/branch with the same element to hold 비겁 dominant.
        repeated = stem + branch
        result = summary(dict.fromkeys(("year", "month", "day", "time"), repeated))
        assert "비겁 중심 배치" in result["headline"]
        texts.append(result["lines"][1]["text"])
    assert len(set(texts)) == 10


def test_unconfirmed_day_has_no_reading():
    assert summary({"year": "甲子"}) is None


def test_reported_echo_is_gone():
    # Fictional 丁 + 식상 + 귀문관살 combination from device feedback: both
    # lines used to open with 한 사람에게 초점을 맞춰 and both described 예시/설명.
    strength = ns._strength_text("丁", ["식상"], "귀문관살")
    tension = ns._tension_text("丁", ["식상"])
    assert strength.startswith("한 사람에게 초점을 맞춰")
    assert not re.search("초점|한 사람|예시|예를|설명", tension)
    assert_no_echo(strength, tension, "")


def test_no_echo_for_every_master_group_tie_and_marker():
    tops = [list(c) for r in range(1, 6) for c in itertools.combinations(GROUPS, r)]
    subsets = [list(c) for r in range(6) for c in itertools.combinations(ELEMENTS, r)]
    # Every reachable line 3: some elements absent, or none absent with a lowest set,
    # each paired with every favorable set. Their union must stay clear of lines 1–2.
    balances = [ns._balance_text(absent, None, fav) for absent in subsets[1:-1] for fav in subsets]
    balances += [ns._balance_text([], "·".join(low), fav) for low in subsets[1:] for fav in subsets]
    balance_trigrams = set().union(*map(trigrams, balances))
    balance_roots = set().union(*map(roots, balances))
    assert not BANNED.search(" ".join(balances))
    singles = set()
    for stem in STEMS:
        for top in tops:
            tension = ns._tension_text(stem, top)
            assert not BANNED.search(tension)
            if len(top) == 1:
                singles.add(tension)
            for marker in (None, *ns._MARKER_SCENES):
                strength = ns._strength_text(stem, top, marker)
                assert not BANNED.search(strength)
                assert_no_echo(strength, tension, "")
                assert not balance_trigrams & (trigrams(strength) | trigrams(tension))
                assert not balance_roots & (roots(strength) | roots(tension)), (
                    balance_roots & (roots(strength) | roots(tension)), strength, tension)
    assert len(singles) == 50
