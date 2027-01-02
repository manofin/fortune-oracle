"""자미 심층 산문 검증기: 운영 facts(한자·한글 혼재) 기준 사화 배정 검사."""

import json
import time

import pytest

from hermes_ext.harujido import ziwei_deep_llm as ziwei
from hermes_ext.harujido.ziwei_deep_prompt import convert_facts_to_kr_prompt

# calculate_ziwei_chart 출력 형식: 생년은 한자, 대한은 한글 별 이름.
FACTS = {
    "ming_gong": {"branch": "丑", "main_stars": [{"star": "紫微"}, {"star": "破軍"}], "borrowed_stars": []},
    "sihua": {"lu": {"star": "貪狼"}, "quan": {"star": "太陰"}, "ke": {"star": "右弼"}, "ji": {"star": "天機"}},
    "daxian_sihua": {"lu": {"star": "파군"}, "quan": {"star": "거문"}, "ke": {"star": "태음"}, "ji": {"star": "탐랑"}},
}


def prose(body):
    return f"▸명궁과 주성\n가\n▸사화의 흐름\n{body}\n▸삼방사정의 회조\n나\n▸새겨둘 점\n다"


def issues(body, facts=FACTS):
    return ziwei.validate_ziwei_prose(prose(body), facts)


@pytest.mark.parametrize("body,expected", [
    ("파군에 화권이 닿아 있어요.", "파군 화권"),
    ("자미에 화록이 닿고 있어요.", "자미 화록"),          # 명궁 주성
    ("천량에 화권이 닿아 있어요.", "천량 화권"),          # 명궁 밖의 주성
    ("우필에 화기가 닿아 있어요.", "우필 화기"),          # 보좌성
    ("천기화록이 보여요.", "천기 화록"),
    ("천기가 화록에서 화과로 바뀌어요.", "천기 화과"),
    ("화록을 받은 천량이 돋보여요.", "천량 화록"),
    ("화록은 천량에 닿아요.", "천량 화록"),
    ("화록이 탐랑에 있고 화권이 천량에 있어요.", "천량 화권"),
    ("탐랑 곁에서 화록을 받은 자미가 빛나요.", "자미 화록"),
    ("화권을 받은 별은 파군이에요.", "파군 화권"),
    ("화권은 파군입니다.", "파군 화권"),
    ("천량이 화권을 받아 단단해져요.", "천량 화권"),
    ("화권이 파군에, 화록이 탐랑에 닿아요.", "파군 화권"),
    ("파군에 화권과 화기가 닿아요.", "파군 화권"),
    ("파군에 화권과 화기가 닿아요.", "파군 화기"),
    ("생년에 화록이었던 태음이 달라져요.", "태음 화록"),
    ("태음에 닿은 화록이 눈에 띄어요.", "태음 화록"),
    ("탐랑에 닿은 화권은 호기심을 키워요.", "탐랑 화권"),
    ("파군에 화권이 닿아 망설임 없이 결정을 내려요.", "파군 화권"),
    ("파군에 화권이 닿아 흔들리지 않아요.", "파군 화권"),
    ("지금 대한에선 탐랑이 화권으로 바뀌어 파군이 화록으로 자리 잡는 흐름이에요.", "탐랑 화권"),
    ("자미는 화록이에요.", "자미 화록"),
    ("자미는 화록이 닿아 빛나요.", "자미 화록"),
    ("자미가 화록으로 바뀌어요.", "자미 화록"),
    ("자미의 화록이 빛나요.", "자미 화록"),
    ("자미에도 화록이 닿아요.", "자미 화록"),
    ("파군은 화기로 읽히며 마찰을 보여줘요.", "파군 화기"),
    ("자미가 화기에 걸려 있어요.", "자미 화기"),
    ("탐랑에 화록이 닿고 거문에 화기가 닿아요.", "거문 화기"),
])
def test_wrong_pair_is_rejected_with_production_facts(body, expected):
    assert f"사화 불일치: {expected}" in issues(body)
    assert ziwei.safety_check(prose(body), FACTS)[0] is False


@pytest.mark.parametrize("body", [
    "탐랑에 화록이, 태음에 화권이, 우필에 화과가, 천기에 화기가 닿아요.",
    "파군에 화록이 닿고, 거문에 화권이 닿고, 태음에 화과가 닿아요.",
    "파군에 화록이 닿고 거문에 화권이 닿고 태음에 화과가 닿아요.",
    "생년의 화록 기운 위에, 지금 대한에선 화권이 더해져요. 파군의 추진력이 살아나요.",
    "생년의 화권 기운 위에 파군의 흐름이 얹혀요.",
    "지금 대한에선 탐랑이 화기로 바뀌어 파군이 화록을 받아요.",
    "태음이 화권에서 화과로, 탐랑이 화록에서 대한의 화기로 바뀌어요.",
    "탐랑의 화록에서 파군의 화록으로 중심이 옮겨가요.",
    "자미와 화록을 받은 파군이 함께 있어요.",
    "파군에는 화권이 닿지 않아요.",
    "파군의 변화과정과 자미의 문화권이 화기애애해요.",
    "화록이 탐랑에 있고 화권이 태음에 있으며 화과가 우필에 있고 화기는 천기에 자리해요.",
    "탐랑과 태음이 화록과 화권의 자리에서 힘을 보태요.",
    "자미 곁에서 화록을 받은 파군이 빛나요.",
    "자미가 화록을 받은 파군과 만나요.",
    "자미가 화록을 반겨요.",
    "화록이 탐랑에 닿는데 화권은 태음에 닿아요.",
    "화록이 탐랑에 화권이 태음에 화과가 우필에 닿아요.",
    "화권은 파군에 닿지 않아요.",
    "파군이 화권을 받은 건 아니에요.",
    "파군에 화권이 아니라 화록이 닿아요.",
    "탐랑과 태음은 각각 화록·화권을 받아요.",
    "탐랑과 태음에 화록과 화권이 닿아요.",
    "탐랑에 닿은 화록은 태음에 닿은 화권과 어우러져, 도전하고 싶은 마음에 책임감을 더해요.",
    "탐랑에 닿은 화록은 태음에 닿아 있는 화권과 어우러져요.",
    "자미는 화록이 닿은 파군의 속도를 조절해 줘요.",
    "자미는 화록이 더해진 파군의 속도를 조절해 줘요.",
    "자미가 화록을 받았던 파군의 속도를 조절해 줘요.",
    "자미는 화록이 탐랑에 닿는 동안 중심을 잡아요.",
    "파군에 화권이 닿아 있지 않아요.",
    "탐랑과 태음이 화록의 자리와 화권의 자리에서 안정감을 더해요.",
    "탐랑과 태음에 화록 기운과 화권 기운이 더해지니, 기획 감각이 자연스럽게 얹혀요.",
    "탐랑과 태음은 화록 및 화권을 각각 받아요.",
    "파군에는 화권 대신 화록이 닿아요.",
    "화록과 화권을 받은 탐랑과 태음이 안정감을 더해요.",
    "화록과 화권이 닿은 탐랑과 태음이 안정감을 더해요.",
    "파군에는 화권 말고 화록이 닿아요.",
    "자미는 화록의 기운을 받아 부드러워져요.",
    "자미는 대한 화록의 흐름을 만나요.",
    "자미는 화록 기운을 받아 빛나요.",
    "자미는 화록과 어우러져요.",
    "자미는 화록 덕분에 편해요.",
    "자미는 화록이 들어오는 시기에 힘을 얻어요.",
    "자미는 화록이 더해지는 시기에 힘을 얻어요.",
    "명궁에 함께 앉은 자미에도 화록의 기운이 부드럽게 번져요.",
    "자미에 화록의 기운이 스며들어요.",
    "자미는 화록에서 오는 여유를 나눠 받아요.",
    "자미두수 화기는 살펴볼 자리예요.",
])
def test_correct_or_unattributed_sentence_passes(body):
    assert issues(body) == []


def test_comma_neighbour_is_not_attributed_to_ming_star():
    facts = {**FACTS, "daxian_sihua": {
        "lu": {"star": "천량"}, "quan": {"star": "자미"}, "ke": {"star": "좌보"}, "ji": {"star": "무곡"}}}
    assert issues("천량에 화록이 닿고, 자미에 화권이 닿고, 좌보에 화과가 닿아요.", facts) == []


@pytest.mark.parametrize("body", ["파군에 화권이 닿아요.", "파군에 화록이 닿아요."])
def test_hanja_and_hangul_facts_agree(body):
    assert issues(body) == issues(body, convert_facts_to_kr_prompt(FACTS))


def test_missing_or_bare_sihua_facts():
    assert issues("파군에 화권이 닿아요.", {"sihua": None}) == []
    assert issues("파군에 화록이 닿아요.", {"daxian_sihua": {"lu": "破軍"}}) == []


def test_partial_or_malformed_sihua_layer_is_not_judged():
    assert issues("태음에 화권이 닿아요.", {"sihua": {"lu": "破軍"}}) == []
    assert issues("파군에 화권이 닿아요.", {"sihua": "破軍", "daxian_sihua": "파군"}) == []
    assert issues("파군에 화권이 닿아요.", {"sihua": {"lu": {"star": ["破軍"]}}}) == []
    assert issues("파군에 화록이 닿아요.", {"sihua": {"lu": ["破軍"]}}) == []


def test_repeated_input_stays_fast():
    body = "파군 화록에서 " + "대한" * 2000 + " 뒤 " + "화록 " * 2000
    started = time.perf_counter()
    issues(body)
    assert time.perf_counter() - started < 2


def test_retry_receives_sihua_mismatch(monkeypatch):
    replies = iter([prose("파군에 화권이 닿아요."), prose("파군에 화록이 닿아요.")])
    prompts = []

    def fake_call(system, user, **kwargs):
        prompts.append(user)
        return next(replies)

    monkeypatch.setattr(ziwei, "call_llm_with_backoff", fake_call)
    facts = json.loads(json.dumps(FACTS))
    result = ziwei.generate_deep_narrative(facts, max_retries=1)
    assert result["ok"] is True and result["retries"] == 1
    assert "사화 불일치: 파군 화권" in prompts[1]


def test_every_branch_hanja_converts_to_hangul():
    assert ziwei._convert_ganzhi_to_hangul("子丑寅卯辰巳午未申酉戌亥") == "자축인묘진사오미신유술해"
    assert ziwei._convert_ganzhi_to_hangul("甲申") == "갑신"
