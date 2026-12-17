"""Synthetic natal summaries must be traceable to the observed pillars."""
import itertools
import json
import re

import pytest

from _harujido_copy import check_narrative
from hermes_ext.harujido.natal_markers import evaluate_natal_markers
from hermes_ext.harujido.natal_profile import build_natal_profile
from hermes_ext.harujido import natal_summary as ns
from hermes_ext.harujido.natal_summary import build_natal_summary
from hermes_ext.harujido.yongshen import calculate_yongshen, count_elements_from_eight_char


STEMS = "甲乙丙丁戊己庚辛壬癸"
CYCLE = [STEMS[i % 10] + "子丑寅卯辰巳午未申酉戌亥"[i % 12] for i in range(60)]
BANNED = re.compile(
    r"반드시|무조건|틀림없|확실히|절대로|필연|장담|보장|보증|확정|운명|백분율|퍼센트|[0-9]\s*%|"
    r"불행|망한다|큰일|재앙|파멸|액운|흉운|사고|수술|귀신|파탄|이별|흉폭|사망|단명|요절|병마|이혼|질병|질환|수명|"
    r"의학|진단|처방|치료|발병|투자|주식|매수|매도|수익|대박|부자|횡재|로또|당첨|★|☆|별점|점수|"
    r"대운|세운|월운|대궁|명궁|궁위|기운|한 박자 늦|망설일 수"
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


def balance_prose(line):
    return " ".join(line[key] for key in ("text", "detail") if key in line)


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
            ("strength", "강점"), ("tension", "반복되는 양면성"), ("balance", "비어 있는 오행 · 보완 방향")]
        assert all(row["text"].strip() and row["basis"].strip() for row in result["lines"])
        master = profile["day_master"]
        assert result["headline"].startswith(f"{master['name']}({master['image']})")
        assert ("확인된 3주 기준" in result["headline"]) == (not known_time)
        groups = profile["group_counts"]
        top = {group for group in groups if groups[group] == max(groups.values())}
        assert {g for g in groups if g in result["headline"]} == top
        assert ("공동 최다" in result["headline"]) == (len(top) > 1)
        assert all(g in strength["basis"] and g in tension["basis"] for g in top)
        assert_no_echo(strength["text"], tension["text"], balance_prose(balance))
        for line in result["lines"]:
            check_narrative(line["text"])
            if "detail" in line:
                check_narrative(line["detail"])
        tensions.add(tension["text"])
        detected = {r.get("label") for r in markers["rules"] if r["status"] == "detected"} & MARKERS
        cited = {label for label in MARKERS if label in strength["text"]}
        assert cited <= detected and len(cited) == int(bool(detected))
        assert all(f"{label} 관찰" in strength["basis"] for label in cited)
        cited_markers.update(cited)
        counts = count_elements_from_eight_char(pillars)
        absent = "·".join(e for e in counts if not counts[e])
        assert not re.search("가중치|균형 구간|후보", balance["text"])
        assert len(re.findall(r"[.!?]", balance["text"])) == (2 if yongshen.favorable_elements else 1)
        if absent:
            assert f"{absent} 오행이 없어요" in balance["text"]
        else:
            scores = yongshen.strength_score
            lowest = "·".join(e for e in scores if scores[e] == min(scores.values()))
            assert f"{lowest} 오행이 가장 낮아요" in balance["text"]
            assert f"가중치 최저 {lowest}" in balance["basis"]
        zero_groups = "·".join(g for g in groups if not groups[g])
        if zero_groups:
            assert f"{zero_groups} 0자리" in balance["basis"]
        if favorable := yongshen.favorable_elements:
            assert f"용신 보완 {'·'.join(favorable)}" in balance["basis"]
            assert f"보완 오행은 {'·'.join(favorable)}" in balance["text"]
            for element, practice in ns._PRACTICES.items():
                assert (practice in balance["text"]) == (element in favorable)
            detail = balance["detail"]
            assert 2 <= detail.count(".") <= 3
            assert "용신 규칙은 천간·지지에 계절·지장간을 더한 가중치가 평균보다 낮은 오행" in detail
            assert "보완 오행으로 봐요" in detail
            assert all(re.search(rf"{e}[을를과와·]", detail) for e in favorable)
            # Only absent elements that fail the strict cutoff are outside the pool.
            scores = yongshen.strength_score
            mean = sum(scores.values()) / len(scores)
            excluded = any(not counts[e] and scores[e] >= mean for e in scores)
            assert ("보완 후보에서 뺐어요" in detail) == excluded
        else:
            assert "detail" not in balance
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


def test_present_wood_is_a_priority_and_absent_metal_is_a_fallback():
    pillars = dict(year="乙丑", month="己丑", day="丁卯", time="丙午")
    counts = count_elements_from_eight_char(pillars)
    assert counts["목"] == 2 and counts["금"] == counts["수"] == 0
    result = calculate_yongshen(pillars)
    assert (result.day_master_element, result.strength, result.favorable_elements) == ("화", "balanced", ["목", "금"])
    assert result.strength_score == {"목": 2.5, "화": 3.5, "토": 4.5, "금": 1.0, "수": 2.5}
    balance = summary(pillars)["lines"][-1]
    assert balance["basis"] == "천간·지지 금·수 0개 · 천간·본기 십성 재성·관성 0자리 · 용신 보완 목·금"
    assert balance["text"] == ("확인된 글자에는 금·수 오행이 없어요. 보완 오행은 목·금으로 보니, "
                               "‘첫 문장부터 써 보기’, ‘할 일 목록에서 하나만 남기기’를 시도해 보세요.")
    assert balance["detail"] == (
        "용신 규칙은 천간·지지에 계절·지장간을 더한 가중치가 평균보다 낮은 오행을 후보로 삼아요. "
        "일간(화)이 균형 구간이라 일간을 돕는 목을 우선하고, 남은 후보 중 가중치가 가장 낮은 금을 함께 보완 오행으로 봐요. "
        "태어난 계절과 지장간을 반영한 수보다 가중치가 낮은 금을 먼저 골랐어요.")


def test_skipped_elements_explain_each_weight_source_and_rank():
    # One hidden-only and one season + hidden. Only the former passes the mean filter.
    chart = dict(year="乙丑", month="戊戌", day="甲戌", time="癸丑")
    detail = summary(chart)["lines"][-1]["detail"]
    assert detail.count(".") == 3
    assert "지장간을 반영한 화는 후보지만, 일간과의 관계를 따져 수·목을 먼저 골랐어요." in detail
    assert "태어난 계절과 지장간을 반영한 금은 가중치가 평균 이상이라 보완 후보에서 뺐어요." in detail
    unweighted = summary(dict(year="庚戌", month="甲寅", day="乙未", time="戊寅"))["lines"][-1]["detail"]
    assert "가중치가 0인 수는 후보지만, 일간과의 관계를 따져 화·금을 먼저 골랐어요." in unweighted
    hidden = summary(dict(year="乙丑", month="丁丑", day="乙亥", time="己丑"))["lines"][-1]["detail"]
    assert "지장간을 반영한 금보다 가중치가 낮은 화를 먼저 골랐어요." in hidden
    # Isolate a season without hidden stems, then the strict mean boundary.
    weights = {"목": 1.5, "화": 0.5, "토": 4, "금": 3, "수": 1.0}
    reasons = ns._priority_reasons("weak", "금")
    assert ns._skipped_reasons(["목"], "봄", weights, ["화", "수"], reasons) == [
        "태어난 계절을 반영한 목보다 가중치가 낮은 수를 먼저 골랐어요."]
    weights = {"목": 1.5, "화": 0.5, "토": 2, "금": 2, "수": 1.5}
    assert ns._skipped_reasons(["목"], "봄", weights, ["화"], reasons) == [
        "태어난 계절을 반영한 목은 가중치가 평균 이상이라 보완 후보에서 뺐어요."]


@pytest.mark.parametrize("pillars,reason", [
    ("乙丑 戊寅 戊申 辛未", "지장간을 반영한 수는 화와 가중치가 같아, 목·화·토·금·수 순으로 화를 먼저 골랐어요."),
    ("壬子 癸酉 庚子 戊子", "가중치가 0인 화는 목과 동률이라, 목·화·토·금·수 순으로 목을 먼저 골랐어요."),
])
def test_tied_fallback_uses_element_order_instead_of_priority(pillars, reason):
    chart = dict(zip(("year", "month", "day", "time"), pillars.split()))
    detail = summary(chart)["lines"][-1]["detail"]
    assert reason in detail
    assert "관계를 따져" not in detail and "보다 가중치가 낮은" not in detail


@pytest.mark.parametrize("pillars, comparison", [
    ("戊戌 戊辰 丁未 己丑", "지장간을 반영한 금·수는 후보지만, 일간과의 관계를 따져 목·화를 먼저 골랐어요."),
    ("戊戌 戊辰 庚戌", "태어난 계절과 지장간을 반영한 목과 지장간을 반영한 화보다 가중치가 낮은 수를 먼저 골랐어요."),
])
def test_same_reason_is_told_once_without_losing_either_weight_source(pillars, comparison):
    chart = dict(zip(("year", "month", "day", "time"), pillars.split()))
    detail = summary(chart)["lines"][-1]["detail"]
    assert comparison in detail
    assert detail.count("먼저 골랐어요.") == 1


@pytest.mark.parametrize("pillars,choice,reason", [
    # One priority and one fallback, including a case where the priority itself is the global minimum.
    ("己丑 乙丑 甲午 丁丑", "목·금", "일간(목)이 약해 일간과 같은 목을 우선하고, 남은 후보 중 가중치가 가장 낮은 금을"),
    ("甲午 丁丑 戊寅 丙子", "금·목", "일간(토)이 균형 구간이라 일간이 생하는 금을 우선하고, 남은 후보 중 가중치가 가장 낮은 목을"),
    ("壬寅 己酉 戊戌 戊辰", "목·화", "일간(토)이 강해 일간을 제어하는 목을 우선하고, 남은 후보 중 가중치가 가장 낮은 화를"),
    # Each priority must be explained in its own direction.
    ("庚午 丁巳 乙卯 己酉", "수·목", "일간(목)이 약해 일간을 돕는 수와 일간과 같은 목을"),
    ("丙子 庚申 丁巳 乙巳", "목·토", "일간(화)이 균형 구간이라 일간을 돕는 목과 일간이 생하는 토를"),
    ("乙酉 甲申 辛未 己巳", "수·화", "일간(금)이 강해 일간이 생하는 수와 일간을 제어하는 화를"),
    ("己未 戊辰 癸亥 丙午", "금", "일간(수)이 약해 일간을 돕는 금을"),
    # No priority survived the below-mean filter. Distinguish ranked from tied minima.
    ("己未 戊寅 丙午 丙申", "수·금", "가중치가 낮은 순으로 수·금을"),
    ("己丑 庚辰 戊午 甲申", "화·수", "가중치가 가장 낮은 화·수를"),
    ("辛丑 丁丑 辛卯 甲辰", "화", "가중치가 가장 낮은 화를"),
])
def test_explain_each_selected_element(pillars, choice, reason):
    chart = dict(zip(("year", "month", "day", "time"), pillars.split()))
    yongshen = calculate_yongshen(chart)
    assert "·".join(yongshen.favorable_elements) == choice
    scores = yongshen.strength_score
    assert all(scores[e] < sum(scores.values()) / len(scores) for e in yongshen.favorable_elements)
    detail = summary(chart)["lines"][-1]["detail"]
    assert reason in detail and "보완 오행으로 봐요" in detail


def test_complete_and_matching_sets_still_explain_selection():
    complete = summary(dict(year="丙子", month="壬辰", day="甲子", time="甲申"))["lines"][-1]
    assert complete["text"].startswith("오행이 모두 있고, 계절과 지장간까지 따지면 화 오행이 가장 낮아요.")
    assert "일간이 생하는 화를 우선하고, 남은 후보 중 가중치가 가장 낮은 금을" in complete["detail"]
    matched = summary(dict(year="戊辰", month="乙未", day="丙午", time="戊午"))["lines"][-1]
    assert "보완 오행은 수·금으로" in matched["text"]
    assert "일간을 제어하는 수를 우선하고" in matched["detail"]


def test_no_favorable_omits_practices_and_detail():
    assert ns._balance_copy(["금", "수"], None, [], "unknown", "", {}) == {
        "text": "확인된 글자에는 금·수 오행이 없어요."}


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
    # A single selection means every other element was at or above the mean.
    choices = [list(pair) for n in range(3) for pair in itertools.permutations(ELEMENTS, n)]
    scores = {tuple(fav): {e: 0.5 * fav.index(e) if e in fav else 1.5 for e in ELEMENTS}
              for fav in choices}
    balances = [ns._balance_copy(absent, None, fav, strength, dm, scores[tuple(fav)])
                for strength in ("weak", "balanced", "strong") for dm in ELEMENTS
                for absent in subsets[1:-1] if dm not in absent for fav in choices]
    balances += [ns._balance_copy([], "·".join(low), fav, "balanced", "목", scores[tuple(fav)])
                 for low in subsets[1:] for fav in choices]
    # Also cover eligible but lower-ranked elements and ties at the cutoff.
    for example in ("乙丑 己丑 丁卯 丙午", "乙丑 戊戌 甲戌 癸丑", "庚戌 甲寅 乙未 戊寅", "乙丑 戊寅 戊申 辛未", "壬子 癸酉 庚子 戊子"):
        chart = dict(zip(("year", "month", "day", "time"), example.split()))
        balances.append(summary(chart)["lines"][-1])
    balances = list(map(balance_prose, balances))
    balance_trigrams = set().union(*map(trigrams, balances))
    balance_roots = set().union(*map(roots, balances))
    assert not BANNED.search(" ".join(balances))
    singles = set()
    for stem in STEMS:
        for top in tops:
            tension = ns._tension_text(stem, top)
            assert not BANNED.search(tension)
            assert tension.endswith("요.") and "?" not in tension, tension
            check_narrative(tension)
            if len(top) == 1:
                singles.add(tension)
            for marker in (None, *ns._MARKER_SCENES):
                strength = ns._strength_text(stem, top, marker)
                assert not BANNED.search(strength)
                assert strength.count("맞춰") <= 1, strength
                assert_no_echo(strength, tension, "")
                assert not balance_trigrams & (trigrams(strength) | trigrams(tension))
                assert not balance_roots & (roots(strength) | roots(tension)), (
                    balance_roots & (roots(strength) | roots(tension)), strength, tension)
    assert len(singles) == 50
