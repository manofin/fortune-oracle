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
    ("파군이 생년에는 화권으로 읽혔던 흐름에서, 지금 대한에선 화록으로 바뀌어요.", "파군 화권"),
    ("파군은 생년에 화권이었어요.", "파군 화권"),
    ("파군이 화권으로 바뀌었던 흐름이 보여요.", "파군 화권"),
    ("파군이 생년에 화권으로 작용했어요.", "파군 화권"),
    ("파군은 화권이었고 태음은 화과였어요.", "파군 화권"),
    ("파군은 생년에 화권이었던 시절이 있어요.", "파군 화권"),
    ("파군은 생년에 화권이었던 시절을 지나왔어요.", "파군 화권"),
    ("파군은 생년에 화권으로 읽혔던 흐름을 보여요.", "파군 화권"),
    ("파군은 화권으로 바뀌어 태음을 도와요.", "파군 화권"),
    ("파군은 화권으로 바뀌어 탐랑과 호흡을 맞춰요.", "파군 화권"),
    ("자미는 화록으로 바뀌며 탐랑을 도와요.", "자미 화록"),
    ("파군은 화권으로 바뀌고 태음과 함께해요.", "파군 화권"),
    ("파군이 생년에는 화권으로 읽혔던 흐름에서 기운을 얻어요.", "파군 화권"),
    ("파군은 화권으로 바뀌고 태음은 화록을 받지 않아요.", "파군 화권"),
    ("파군은 화권으로 바뀌어 태음이 더는 흔들리지 않아요.", "파군 화권"),
    ("파군은 화권으로 바뀌며 태음은 화기가 아니에요.", "파군 화권"),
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
    "자미는 화록으로 읽혔던 파군을 지켜봐요.",
    "파군은 화권이 아니었어요.",
    "자미는 화록으로 작용하는 기운을 받아 중심을 잡아요.",
    "자미는 화록으로 작용하는 기운이 좋아요.",
    "자미는 화록으로 읽혔던 별과 함께 있어요.",
    "자미는 화록으로 나타나는 기회를 살려요.",
    "자미는 화록으로 나타나는 기회에 기대요.",
    "파군은 화권을 받고 있지 않아요.",
    "파군은 화권을 받고 있는 게 아니에요.",
    "파군에 화권이 닿고 있지 않아요.",
    "파군은 화권을 얻고 있지 않아요.",
    "자미는 화록을 받고 있는 파군을 지켜봐요.",
    "파군은 화권으로 바뀌어 있지 않아요.",
    "자미는 화록으로 작용하는 좋은 기회를 살려요.",
    "자미는 화록으로 읽혔던 그 별과 만나요.",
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


HARU_SAMBANG_FACTS = {
    "ming_gong": {"index": 10, "branch": "戌", "is_empty": False, "main_stars": [{"star": "七殺", "branch": "戌"}], "borrowed_stars": []},
    "stars": {
        "0": ["紫微"], "2": ["破軍"], "4": ["廉貞", "天府"], "5": ["太陰"],
        "6": ["貪狼"], "7": ["天同", "巨門"], "8": ["武曲", "天相"], "9": ["太陽", "天梁"],
        "10": ["七殺"], "11": ["天機"],
    },
    "aux_stars": {
        "천마": "寅", "천괴": "卯", "영성": "卯", "지겁": "辰",
        "좌보": "巳", "문창": "巳", "천월": "巳", "지공": "午",
        "화성": "未", "우필": "酉", "문곡": "酉", "타라": "戌",
        "녹존": "亥", "경양": "子",
    },
    "sihua": {"lu": {"star": "天梁"}, "quan": {"star": "紫微"}, "ke": {"star": "左輔"}, "ji": {"star": "武曲"}},
    "daxian_sihua": {"lu": {"star": "태음"}, "quan": {"star": "천동"}, "ke": {"star": "천기"}, "ji": {"star": "거문"}},
}

DOYOON_SAMBANG_FACTS = {
    "ming_gong": {"index": 3, "branch": "卯", "is_empty": False, "main_stars": [{"star": "太陽"}, {"star": "天梁"}], "borrowed_stars": []},
    "stars": {"3": ["太陽", "天梁"], "7": [], "9": [], "11": ["太陰"]},
    "aux_stars": {"좌보": "未", "우필": "未", "천월": "未", "타라": "未", "지공": "酉", "경양": "酉"},
    "sihua": {"lu": {"star": "太陽"}, "quan": {"star": "武曲"}, "ke": {"star": "太陰"}, "ji": {"star": "天同"}},
    "daxian_sihua": {"lu": {"star": "파군"}, "quan": {"star": "거문"}, "ke": {"star": "태음"}, "ji": {"star": "탐랑"}},
}

MINSEO_EMPTY_MING_FACTS = {
    "ming_gong": {
        "index": 8, "branch": "申", "is_empty": True, "main_stars": [],
        "borrowed_stars": [{"star": "天同", "branch": "寅"}, {"star": "天梁", "branch": "寅"}],
    },
    "stars": {"0": ["巨門"], "2": ["天同", "天梁"], "4": ["太陽"], "8": []},
    "aux_stars": {"천월": "申", "화성": "申", "천괴": "子", "지공": "子", "타라": "寅", "경양": "辰"},
    "sihua": {"lu": {"star": "天機"}, "quan": {"star": "天梁"}, "ke": {"star": "紫微"}, "ji": {"star": "太陰"}},
    "daxian_sihua": {"lu": {"star": "거문"}, "quan": {"star": "태양"}, "ke": {"star": "문곡"}, "ji": {"star": "문창"}},
}


def sambang_prose(sb_body):
    return f"▸명궁과 주성\n가\n▸사화의 흐름\n흐름을 살펴요.\n▸삼방사정의 회조\n{sb_body}\n▸새겨둘 점\n다"


def test_sambang_rejects_stars_outside_four_palaces():
    haru_issues = ziwei.validate_ziwei_prose(
        sambang_prose("칠살을 무곡과 천량, 거문이 받쳐줘요."), HARU_SAMBANG_FACTS
    )
    assert haru_issues == ["삼방 외 별 언급: 무곡", "삼방 외 별 언급: 천량", "삼방 외 별 언급: 거문"]

    doyoon_issues = ziwei.validate_ziwei_prose(
        sambang_prose("파군과 거문, 탐랑이 삼방에서 힘을 보태요."), DOYOON_SAMBANG_FACTS
    )
    assert doyoon_issues == ["삼방 외 별 언급: 파군", "삼방 외 별 언급: 거문", "삼방 외 별 언급: 탐랑"]


def test_sambang_allows_four_palace_main_aux_and_borrowed_ming_stars():
    haru_body = "명궁 칠살과 타라, 관록 파군과 천마, 천이 염정과 천부, 지겁, 재백 탐랑과 지공이 어우러져요."
    assert ziwei.validate_ziwei_prose(sambang_prose(haru_body), HARU_SAMBANG_FACTS) == []

    minseo_body = "공궁에 차용한 천동과 천량, 천월과 화성, 거문과 천괴, 지공, 태양과 경양, 타라가 모여요."
    assert ziwei.validate_ziwei_prose(sambang_prose(minseo_body), MINSEO_EMPTY_MING_FACTS) == []

    # 14보조성 전체(녹존·문창·문곡·좌보·우필·영성 포함) 허용 확인
    all_aux_facts = {
        "ming_gong": {"index": 0, "branch": "子", "is_empty": False, "main_stars": [{"star": "紫微"}], "borrowed_stars": []},
        "stars": {"0": ["紫微"], "4": [], "6": [], "8": []},
        "aux_stars": {
            "좌보": "子", "우필": "子", "문창": "子", "문곡": "子",
            "천괴": "辰", "천월": "辰", "녹존": "辰", "천마": "辰",
            "경양": "午", "타라": "午", "화성": "午",
            "영성": "申", "지공": "申", "지겁": "申",
        },
        "sihua": {},
    }
    aux_body = "좌보, 우필, 문창, 문곡, 천괴, 천월, 녹존, 천마, 경양, 타라, 화성, 영성, 지공, 지겁이 모두 삼방에 있어요."
    assert ziwei.validate_ziwei_prose(sambang_prose(aux_body), all_aux_facts) == []


def test_sambang_ignores_common_korean_words():
    common = (
        "자미두수 관점에서 진태양시와 태양력, 태양광, 태양열, 태양계, 태음력, 천동설, 거문고, "
        "화성학, 변화성, 조화성, 천부적인 재능, 흐름을 타라는 뜻이에요, 천마디, 불타라, 실천상, 경양식, 영성적 표현이에요."
    )
    assert ziwei.validate_ziwei_prose(sambang_prose(common), HARU_SAMBANG_FACTS) == []
    # 실제 별 사용("타라는 지속", "천부가", "거문이", "화성이")은 계속 검출되어야 한다.
    no_aux_facts = {
        **HARU_SAMBANG_FACTS,
        "aux_stars": {"좌보": "巳"},
    }
    star_use = ziwei.validate_ziwei_prose(sambang_prose("타라는 지속을, 천부가 아니라 거문이, 화성이 함께 있어요."), no_aux_facts)
    assert "삼방 외 별 언급: 타라" in star_use
    assert "삼방 외 별 언급: 거문" in star_use
    assert "삼방 외 별 언급: 화성" in star_use
    assert "삼방 외 별 언급: 천부" not in star_use


def test_duplicate_headers_are_rejected_and_all_sambang_sections_scanned():
    dup_sambang = (
        "▸명궁과 주성\n가\n▸사화의 흐름\n나\n▸삼방사정의 회조\n칠살\n"
        "▸새겨둘 점\n다\n▸삼방사정의 회조\n무곡이 힘을 보태요."
    )
    issues_dup = ziwei.validate_ziwei_prose(dup_sambang, HARU_SAMBANG_FACTS)
    assert "헤더 중복: ▸삼방사정의 회조" in issues_dup
    assert "삼방 외 별 언급: 무곡" in issues_dup

    dup_ming_inside = (
        "▸명궁과 주성\n가\n▸사화의 흐름\n나\n▸삼방사정의 회조\n칠살\n"
        "▸명궁과 주성\n무곡\n▸새겨둘 점\n다"
    )
    issues_ming = ziwei.validate_ziwei_prose(dup_ming_inside, HARU_SAMBANG_FACTS)
    assert "헤더 중복: ▸명궁과 주성" in issues_ming


def test_sambang_detects_copula_forms_and_ellipsis_across_all_28_stars():
    empty_facts = {
        "ming_gong": {"index": 0, "branch": "子", "is_empty": False, "main_stars": [], "borrowed_stars": []},
        "stars": {"0": [], "4": [], "6": [], "8": []},
        "aux_stars": {},
        "sihua": {},
    }
    all_28 = tuple(ziwei.STAR_KR_MAP) + tuple(ziwei.AUX_STAR_KEYWORDS_KR)
    assert len(all_28) == 28
    for star in all_28:
        for template in (f"주성이 {star}인 만큼", f"{star}일 때", f"별은 {star}입니다", f"{star}…"):
            res = ziwei.validate_ziwei_prose(sambang_prose(template), empty_facts)
            assert f"삼방 외 별 언급: {star}" in res, (star, template, res)

    # 화성인 vs 주성이 화성인 / 타라가(목적어 뒤) vs 흐름을 타라는 뜻
    assert "삼방 외 별 언급: 화성" in ziwei.validate_ziwei_prose(
        sambang_prose("주성이 화성인 관록궁에서는 속도가 빨라요."), empty_facts
    )
    assert "삼방 외 별 언급: 화성" not in ziwei.validate_ziwei_prose(
        sambang_prose("화성인이 나타났다는 표현이에요."), empty_facts
    )
    assert "삼방 외 별 언급: 타라" in ziwei.validate_ziwei_prose(
        sambang_prose("칠살의 곁을 타라가 지켜요."), empty_facts
    )
    assert "삼방 외 별 언급: 타라" not in ziwei.validate_ziwei_prose(
        sambang_prose("흐름을 타라는 뜻이에요."), empty_facts
    )


def test_non_standalone_malformed_and_empty_headers_rejected():
    inline_hdr = (
        "▸명궁과 주성\n가\n▸사화의 흐름\n흐름을 살펴요.\n"
        "▸삼방사정의 회조\n칠살\n여기서 ▸새겨둘 점은 무곡이 돕는다는 거예요.\n다"
    )
    res_inline = ziwei.validate_ziwei_prose(inline_hdr, HARU_SAMBANG_FACTS)
    assert "헤더 누락: ▸새겨둘 점" in res_inline
    assert "삼방 외 별 언급: 무곡" in res_inline

    suffix_hdr = (
        "▸명궁과 주성\n가\n▸사화의 흐름\n나\n▸삼방사정의 회조록\n무곡\n▸새겨둘 점\n다"
    )
    res_suffix = ziwei.validate_ziwei_prose(suffix_hdr, HARU_SAMBANG_FACTS)
    assert "허용되지 않은 헤더: ▸삼방사정의 회조록" in res_suffix
    assert "헤더 누락: ▸삼방사정의 회조" in res_suffix
    assert "삼방 외 별 언급: 무곡" in res_suffix

    spaced_hdr = (
        "▸명궁과 주성\n가\n▸사화의 흐름\n나\n▸삼방사정의 회조\n칠살\n▸새겨둘 점\n다\n▸ 삼방사정의 회조\n무곡"
    )
    res_spaced = ziwei.validate_ziwei_prose(spaced_hdr, HARU_SAMBANG_FACTS)
    assert "허용되지 않은 헤더: ▸ 삼방사정의 회조" in res_spaced
    assert "삼방 외 별 언급: 무곡" in res_spaced

    one_line = "▸명궁과 주성▸사화의 흐름▸삼방사정의 회조▸새겨둘 점"
    res_one = ziwei.validate_ziwei_prose(one_line, HARU_SAMBANG_FACTS)
    assert any(i.startswith("허용되지 않은 헤더:") for i in res_one)
    assert sum(1 for i in res_one if i.startswith("헤더 누락:")) == 4

    empty_sec = "▸명궁과 주성\n▸사화의 흐름\n나\n▸삼방사정의 회조\n칠살\n▸새겨둘 점\n다"
    assert "빈 섹션: ▸명궁과 주성" in ziwei.validate_ziwei_prose(empty_sec, HARU_SAMBANG_FACTS)

    for decorated in ("**▸삼방사정의 회조**", "## ▸삼방사정의 회조"):
        md_dup = (
            "▸명궁과 주성\n가\n▸사화의 흐름\n나\n▸삼방사정의 회조\n칠살\n▸새겨둘 점\n다\n"
            f"{decorated}\n무곡이 있어요."
        )
        res_md = ziwei.validate_ziwei_prose(md_dup, HARU_SAMBANG_FACTS)
        assert f"허용되지 않은 헤더: {decorated}" in res_md
        assert "삼방 외 별 언급: 무곡" in res_md


def test_sambang_detects_markdown_quotes_and_extended_copulas_all_28():
    empty_facts = {
        "ming_gong": {"index": 0, "branch": "子", "is_empty": False, "main_stars": [], "borrowed_stars": []},
        "stars": {"0": [], "4": [], "6": [], "8": []},
        "aux_stars": {},
        "sihua": {},
    }
    all_28 = tuple(ziwei.STAR_KR_MAP) + tuple(ziwei.AUX_STAR_KEYWORDS_KR)
    templates = (
        "**{star}**이 있어요",
        "「{star}」이 있어요",
        "《{star}》이 있어요",
        "{star}인지 살펴봐요",
        "{star}일까요?",
        "{star}일지 몰라요",
    )
    for star in all_28:
        for tpl in templates:
            res = ziwei.validate_ziwei_prose(sambang_prose(tpl.format(star=star)), empty_facts)
            assert f"삼방 외 별 언급: {star}" in res, (star, tpl, res)

    for benign in (
        "흐름을 타라는 말이에요.",
        "흐름을 타라는 의미예요.",
        "흐름을 타라는 뜻이에요.",
        "이 흐름을 잘 타라는 조언이에요.",
        "흐름에 맞춰 타라는 뜻이에요.",
        "자연스럽게 타라고 할 수 있어요.",
        "흐름을 타라, 기회를 잡아라.",
    ):
        assert "삼방 외 별 언급: 타라" not in ziwei.validate_ziwei_prose(sambang_prose(benign), empty_facts), benign

    for star_use in (
        "칠살의 곁을 타라가 지켜요.",
        "타라는 지속성과 집요함을 더해요.",
        "타라, 경양이 있어요.",
        "타라는 말보다 행동에 무게를 더해요.",
        "타라는 말없이 끈기를 보태요.",
        "타라는 말 한마디에도 신중해요.",
        "타라는 말과 행동이 천천히 쌓여요.",
        "타라는 의미 있는 지연을 가져와요.",
    ):
        assert "삼방 외 별 언급: 타라" in ziwei.validate_ziwei_prose(sambang_prose(star_use), empty_facts), star_use


def test_sambang_skipped_when_stars_or_aux_missing():
    text = sambang_prose("무곡과 천량, 파군이 보여요.")
    assert ziwei.validate_ziwei_prose(text, HARU_SAMBANG_FACTS) != []
    assert ziwei.validate_ziwei_prose(text, {k: v for k, v in HARU_SAMBANG_FACTS.items() if k != "stars"}) == []
    assert ziwei.validate_ziwei_prose(text, {k: v for k, v in HARU_SAMBANG_FACTS.items() if k != "aux_stars"}) == []
    assert ziwei.validate_ziwei_prose(text, {**HARU_SAMBANG_FACTS, "stars": {}}) == []


def test_sambang_hanja_and_hangul_facts_agree_and_stay_fast():
    body = "파군과 무곡 " * 1500
    started = time.perf_counter()
    raw_issues = ziwei.validate_ziwei_prose(sambang_prose(body), HARU_SAMBANG_FACTS)
    kr_issues = ziwei.validate_ziwei_prose(sambang_prose(body), convert_facts_to_kr_prompt(HARU_SAMBANG_FACTS))
    assert time.perf_counter() - started < 2
    assert raw_issues == kr_issues == ["삼방 외 별 언급: 무곡"]


def test_sambang_retry_receives_out_of_sambang_issue(monkeypatch):
    replies = iter([
        sambang_prose("칠살과 거문이 함께 있어요."),
        sambang_prose("칠살과 파군, 탐랑이 함께 있어요."),
    ])
    prompts = []

    def fake_call(system, user, **kwargs):
        prompts.append(user)
        return next(replies)

    monkeypatch.setattr(ziwei, "call_llm_with_backoff", fake_call)
    result = ziwei.generate_deep_narrative(json.loads(json.dumps(HARU_SAMBANG_FACTS)), max_retries=1)
    assert result["ok"] is True and result["retries"] == 1
    assert "삼방 외 별 언급: 거문" in prompts[1]


@pytest.mark.parametrize("decorated_h1", [
    "**▸명궁과 주성**",
    "## ▸명궁과 주성",
    "### **▸명궁과 주성:**",
    "▸명궁과 주성:",
    "**▸명궁과 주성**:",
    "▸ **명궁과 주성**",
    "▸ 명궁과 주성",
])
def test_normalize_ziwei_headers_accepts_decorated_official_headers(decorated_h1):
    raw = (
        f"{decorated_h1}\r\n"
        "칠살의 기운이에요.\r\n"
        "▸사화의 흐름\r\n"
        "흐름을 살펴요.\r\n"
        "▸삼방사정의 회조\r\n"
        "칠살과 파군이 보여요.\r\n"
        "▸새겨둘 점\r\n"
        "차분히 살펴요."
    )
    normalized = ziwei.normalize_ziwei_prose(raw)
    assert normalized.startswith("▸명궁과 주성\r\n")
    assert "\r\n" in normalized
    assert "**" not in normalized and "##" not in normalized and ":" not in normalized
    assert ziwei.safety_check(normalized, HARU_SAMBANG_FACTS) == (True, [])


@pytest.mark.parametrize("bad_h1", [
    "**▸명궁과 주성",
    "**▸명궁과 주성** 본문",
    "▸삼방사정의 회조록",
    "**▸다른 제목**",
    "▸명궁과 주성::",
])
def test_normalize_ziwei_headers_keeps_invalid_or_unmatched_headers_rejected(bad_h1):
    raw = f"{bad_h1}\n칠살이에요.\n▸사화의 흐름\n나\n▸삼방사정의 회조\n칠살\n▸새겨둘 점\n다"
    normalized = ziwei.normalize_ziwei_prose(raw)
    assert normalized.splitlines()[0] == bad_h1
    ok, res = ziwei.safety_check(normalized, HARU_SAMBANG_FACTS)
    assert ok is False and res


def test_generate_deep_narrative_normalizes_and_appends_disclaimer(monkeypatch):
    raw = (
        "**▸명궁과 주성**\n칠살의 흐름이에요.\n\n"
        "## ▸사화의 흐름\n흐름을 살펴요.\n\n"
        "▸삼방사정의 회조:\n칠살과 파군이 함께해요.\n\n"
        "### **▸새겨둘 점:**\n이 글은 참고용 흐름이에요."
    )
    monkeypatch.setattr(ziwei, "call_llm_with_backoff", lambda *a, **kw: raw)
    result = ziwei.generate_deep_narrative(json.loads(json.dumps(HARU_SAMBANG_FACTS)), max_retries=0)
    assert result["ok"] is True
    text = result["text"]
    assert "**" not in text and "##" not in text and ":" not in text
    for hdr in ziwei.ZIWEI_HEADERS:
        assert hdr in text
    # 모델이 자체 고지를 써도 자동 삭제하거나 거부하지 않고, 고정 고지를 마지막에 1회 붙인다.
    assert "이 글은 참고용 흐름이에요." in text
    assert text.count(ziwei.ZIWEI_SAFETY_DISCLAIMER) == 1
    assert text.endswith(ziwei.ZIWEI_SAFETY_DISCLAIMER)
    assert ziwei.safety_check(text, HARU_SAMBANG_FACTS) == (True, [])


@pytest.mark.parametrize("dup_hdr", [
    "**▸삼방사정의 회조**",
    "## ▸삼방사정의 회조",
    "▸삼방사정의 회조:",
])
def test_generate_deep_narrative_rejects_decorated_duplicate_headers(monkeypatch, dup_hdr):
    raw = (
        "▸명궁과 주성\n칠살이에요.\n"
        "▸사화의 흐름\n흐름을 살펴요.\n"
        "▸삼방사정의 회조\n칠살이에요.\n"
        "▸새겨둘 점\n다듬어요.\n"
        f"{dup_hdr}\n무곡이 있어요."
    )
    monkeypatch.setattr(ziwei, "call_llm_with_backoff", lambda *a, **kw: raw)
    result = ziwei.generate_deep_narrative(json.loads(json.dumps(HARU_SAMBANG_FACTS)), max_retries=0)
    assert result["ok"] is False
    assert "헤더 중복: ▸삼방사정의 회조" in result["issues"]
    assert "삼방 외 별 언급: 무곡" in result["issues"]


def test_direct_validate_scans_colon_sambang_header_and_stays_strict():
    raw = (
        "▸명궁과 주성\n칠살이에요.\n"
        "▸사화의 흐름\n흐름을 살펴요.\n"
        "▸삼방사정의 회조:\n무곡이 있어요.\n"
        "▸새겨둘 점\n다듬어요."
    )
    issues_list = ziwei.validate_ziwei_prose(raw, HARU_SAMBANG_FACTS)
    assert "허용되지 않은 헤더: ▸삼방사정의 회조:" in issues_list
    assert "삼방 외 별 언급: 무곡" in issues_list


def test_rewrite_path_normalizes_and_keeps_disclaimer_idempotent(monkeypatch):
    draft = (
        "▸명궁과 주성\n칠살이에요.\n"
        "▸사화의 흐름\n흐름을 살펴요.\n"
        "▸삼방사정의 회조\n칠살이에요.\n"
        "▸새겨둘 점\n다듬어요."
    )
    rewrite = (
        "**▸명궁과 주성**\n칠살이에요.\n"
        "## ▸사화의 흐름\n흐름을 살펴요.\n"
        "▸삼방사정의 회조:\n칠살과 파군이에요.\n"
        "▸새겨둘 점\n다듬어요.\n\n"
        f"{ziwei.ZIWEI_SAFETY_DISCLAIMER}"
    )
    calls = iter([draft, rewrite])
    monkeypatch.setattr(ziwei, "call_llm_with_backoff", lambda *a, **kw: next(calls))
    monkeypatch.setattr(ziwei, "critique_draft", lambda *a, **kw: {"ok": True, "critique": "좋아요."})
    result = ziwei.generate_deep_narrative_with_critique(
        json.loads(json.dumps(HARU_SAMBANG_FACTS)), max_retries=0, use_critic=True
    )
    assert result["ok"] is True and result["used_critique"] is True
    assert "**" not in result["text"] and "##" not in result["text"] and ":" not in result["text"]
    assert result["text"].count(ziwei.ZIWEI_SAFETY_DISCLAIMER) == 1
    assert ziwei.append_safety_disclaimer(result["text"]) == result["text"]


@pytest.mark.parametrize("simile_body", [
    "태양처럼 밝은 마음으로 나아가요.",
    "태양 같은 따뜻함이 전해져요.",
    "태양같이 빛나요.",
    "태양 같아요.",
    "따뜻한 태양처럼 기운을 건네요.",
    "관록궁의 흐름이 태양처럼 밝아져요.",
])
def test_sambang_allows_direct_simile_without_palace_modifier(simile_body):
    assert ziwei.validate_ziwei_prose(sambang_prose(simile_body), HARU_SAMBANG_FACTS) == []


@pytest.mark.parametrize("star_body", [
    "천이궁의 태양처럼 빛나요.",
    "천이궁 태양처럼 빛나요.",
    "천이궁의 태양 같은 기운이에요.",
    "천이궁의 태양같이 밝아요.",
    "관록궁에 있는 태양처럼 빛나요.",
    "재백궁에 자리한 태양 같은 흐름이에요.",
    "대궁의 태양처럼 환해요.",
    "삼방의 태양처럼 밝아요.",
    "천이궁의 밝은 태양처럼 비춰요.",
    "천이궁에는 태양처럼 자리해요.",
    "주성 태양처럼 강렬해요.",
    "화록을 받은 태양처럼 빛나요.",
    "칠살과 태양처럼 함께 움직여요.",
    "태양 같은 별이 있어요.",
    "**태양**처럼 밝아요.",
    "「태양」처럼 밝아요.",
    "태양과 같은 방향을 바라봐요.",
])
def test_sambang_rejects_palace_or_astro_modified_simile(star_body):
    res = ziwei.validate_ziwei_prose(sambang_prose(star_body), HARU_SAMBANG_FACTS)
    assert "삼방 외 별 언급: 태양" in res, (star_body, res)


def test_sambang_simile_repeated_input_stays_fast():
    body = "태양처럼 천이궁의 태양처럼 " * 1500
    started = time.perf_counter()
    res = ziwei.validate_ziwei_prose(sambang_prose(body), HARU_SAMBANG_FACTS)
    assert time.perf_counter() - started < 2
    assert res == ["삼방 외 별 언급: 태양"]


def test_sambang_simile_rejects_comma_star_list_across_all_28_stars():
    empty_facts = {
        "ming_gong": {"index": 0, "branch": "子", "is_empty": False, "main_stars": [], "borrowed_stars": []},
        "stars": {"0": [], "4": [], "6": [], "8": []},
        "aux_stars": {},
        "sihua": {},
    }
    assert "삼방 외 별 언급: 태양" in ziwei.validate_ziwei_prose(
        sambang_prose("칠살, 태양처럼 두 별이 함께 작용해요."), HARU_SAMBANG_FACTS
    )
    all_28 = tuple(ziwei.STAR_KR_MAP) + tuple(ziwei.AUX_STAR_KEYWORDS_KR)
    assert len(all_28) == 28
    for idx, star in enumerate(all_28):
        other = all_28[(idx + 1) % len(all_28)]
        res = ziwei.validate_ziwei_prose(sambang_prose(f"{other}, {star}처럼 함께 움직여요."), empty_facts)
        assert f"삼방 외 별 언급: {star}" in res, (other, star, res)


@pytest.mark.parametrize("star_body", [
    "천이궁에 든 태양처럼 빛나요.",
    "명궁에 뜬 태양처럼 빛나요.",
    "천이궁에 자리 잡은 태양처럼 빛나요.",
    "천이궁의\n태양처럼 빛나요.",
    "태양 같은 별들이 있어요.",
    "태양 같은 주성으로 보여요.",
])
def test_sambang_simile_rejects_extended_palace_and_plural_modifiers(star_body):
    res = ziwei.validate_ziwei_prose(sambang_prose(star_body), HARU_SAMBANG_FACTS)
    assert "삼방 외 별 언급: 태양" in res, (star_body, res)


@pytest.mark.parametrize("simile_body", [
    "관록궁의 흐름이 태양처럼 밝아져요.",
    "관록궁의 흐름이 밝은 태양처럼 다가와요.",
    "관록궁에 흐름이 있어요.\n태양처럼 밝아요.",
])
def test_sambang_simile_keeps_non_modifying_palace_sentences_allowed(simile_body):
    assert ziwei.validate_ziwei_prose(sambang_prose(simile_body), HARU_SAMBANG_FACTS) == []


def test_normalize_ziwei_headers_stays_linear_on_long_whitespace():
    for sample in (
        "## ▸명궁과" + " " * 16000 + "주성",
        "## ▸" + " " * 16000 + "명궁과 주성",
    ):
        started = time.perf_counter()
        out = ziwei.normalize_ziwei_headers(sample)
        elapsed = time.perf_counter() - started
        assert elapsed < 0.5, (len(sample), elapsed)
        if "명궁과 주성" in sample:
            assert out == "▸명궁과 주성"
        else:
            assert out == sample


@pytest.mark.parametrize("extra_hdr,expect_sambang", [
    ("+ **▸다른 제목**", False),
    ("+ ▸삼방사정의 회조::", True),
    ("+ **▸삼방사정의 회조** 본문", True),
    ("1. **▸삼방사정의 회조**", True),
    ("본문 **▸삼방사정의 회조**", True),
])
def test_extra_unofficial_list_and_inline_headers_rejected_after_valid_four(extra_hdr, expect_sambang):
    raw = (
        "▸명궁과 주성\n칠살이에요.\n"
        "▸사화의 흐름\n흐름을 살펴요.\n"
        "▸삼방사정의 회조\n칠살이에요.\n"
        "▸새겨둘 점\n다듬어요.\n"
        f"{extra_hdr}\n무곡이 있어요."
    )
    normalized = ziwei.normalize_ziwei_prose(raw)
    res = ziwei.validate_ziwei_prose(normalized, HARU_SAMBANG_FACTS)
    assert f"허용되지 않은 헤더: {extra_hdr}" in res, res
    if expect_sambang:
        assert "삼방 외 별 언급: 무곡" in res, res


def test_sambang_simile_rejects_newline_and_decorated_star_lists_all_28():
    empty_facts = {
        "ming_gong": {"index": 0, "branch": "子", "is_empty": False, "main_stars": [], "borrowed_stars": []},
        "stars": {"0": [], "4": [], "6": [], "8": []},
        "aux_stars": {},
        "sihua": {},
    }
    all_28 = tuple(ziwei.STAR_KR_MAP) + tuple(ziwei.AUX_STAR_KEYWORDS_KR)
    templates = (
        "{other},\n  {star}처럼 함께 작용해요.",
        "{other},\r\n{star}처럼 함께 작용해요.",
        "{other}과\r\n{star}처럼 함께 작용해요.",
        "{other}·\r\n{star}처럼 함께 작용해요.",
        "**{other}**, {star}처럼 함께 작용해요.",
        "「{other}」, {star}처럼 함께 작용해요.",
    )
    for idx, star in enumerate(all_28):
        other = all_28[(idx + 1) % len(all_28)]
        for tpl in templates:
            res = ziwei.validate_ziwei_prose(sambang_prose(tpl.format(other=other, star=star)), empty_facts)
            assert f"삼방 외 별 언급: {star}" in res, (tpl, other, star, res)


@pytest.mark.parametrize("star_body", [
    "“천이궁의 태양처럼 밝아요.”",
    "**천이궁의 태양처럼 밝아요.**",
    "명궁·천이궁의 태양처럼 밝아요.",
    "**화록**을 받은 태양처럼 빛나요.",
    "태양 같은\n별들이 있어요.",
    "태양 같은\r\n주성으로 보여요.",
    "태양 같은 **별**이 있어요.",
    "**태양**처럼 밝아요.",
    "「태양」처럼 밝아요.",
])
def test_sambang_simile_rejects_decorated_and_newline_modifiers(star_body):
    res = ziwei.validate_ziwei_prose(sambang_prose(star_body), HARU_SAMBANG_FACTS)
    assert "삼방 외 별 언급: 태양" in res, (star_body, res)


@pytest.mark.parametrize("simile_body", [
    "관록궁의 흐름은 태양처럼 밝아져요.",
    "명궁의 칠살은 태양처럼 밝아요.",
    "관록궁의 흐름은 밝은 태양처럼 다가와요.",
    "관록궁의 파군은 따뜻한 태양처럼 주변을 비춰요.",
    "태양 같은 별빛이 느껴져요.",
])
def test_sambang_simile_allows_topic_subject_and_non_star_compounds(simile_body):
    assert ziwei.validate_ziwei_prose(sambang_prose(simile_body), HARU_SAMBANG_FACTS) == []


def test_inline_sambang_headers_merge_linearly_on_800_repeats():
    extra = "본문 ▸삼방사정의 회조\n태양처럼 밝아요.\n" * 800
    raw = (
        "▸명궁과 주성\n칠살이에요.\n"
        "▸사화의 흐름\n흐름을 살펴요.\n"
        "▸삼방사정의 회조\n칠살이에요.\n"
        "▸새겨둘 점\n다듬어요.\n"
        f"{extra}"
    )
    started = time.perf_counter()
    res = ziwei.validate_ziwei_prose(raw, HARU_SAMBANG_FACTS)
    elapsed = time.perf_counter() - started
    assert elapsed < 0.5, elapsed
    assert "허용되지 않은 헤더: 본문 ▸삼방사정의 회조" in res
    assert not any(i.startswith("삼방 외 별 언급:") for i in res)


def test_normalize_ziwei_headers_stays_linear_on_nested_backticks():
    sample = ("`" * 32000) + "▸명궁과 주성" + ("`" * 32000)
    started = time.perf_counter()
    out = ziwei.normalize_ziwei_headers(sample)
    elapsed = time.perf_counter() - started
    assert elapsed < 0.2, elapsed
    assert out == "▸명궁과 주성"


def test_sambang_simile_rejects_spaced_and_bold_star_list_separators_all_28():
    all_28 = tuple(ziwei.STAR_KR_MAP) + tuple(ziwei.AUX_STAR_KEYWORDS_KR)
    cn_map = {**ziwei.STAR_KR_MAP, **{kr: kr for kr in ziwei.AUX_STAR_KEYWORDS_KR}}
    for idx, first in enumerate(all_28):
        second = all_28[(idx + 1) % len(all_28)]
        code = ord(first[-1])
        has_jong = 0xAC00 <= code <= 0xD7A3 and (code - 0xAC00) % 28 != 0
        conj = "과" if has_jong else "와"
        if first in ziwei.STAR_KR_MAP:
            facts = {
                "ming_gong": {"index": 0, "branch": "子", "is_empty": False, "main_stars": [{"star": cn_map[first]}], "borrowed_stars": []},
                "stars": {"0": [cn_map[first]], "4": [], "6": [], "8": []},
                "aux_stars": {},
                "sihua": {},
            }
        else:
            facts = {
                "ming_gong": {"index": 0, "branch": "子", "is_empty": False, "main_stars": [], "borrowed_stars": []},
                "stars": {"0": [], "4": [], "6": [], "8": []},
                "aux_stars": {first: "子"},
                "sihua": {},
            }
        for sentence in (
            f"{first} · {second}처럼 두 별이 함께 작용해요.",
            f"{first} / {second}처럼 두 별이 함께 작용해요.",
            f"**{first}{conj}** {second}처럼 두 별이 함께 작용해요.",
            f"{first}, **{second}처럼 두 별이 함께 작용해요.**",
            f"명궁의 주성({first}){conj} {second}처럼 두 별이 함께 작용해요.",
            f"명궁의「{first}」{conj} {second}처럼 두 별이 함께 작용해요.",
            f"명궁의 주성({first}), {second}처럼 두 별이 함께 작용해요.",
        ):
            res = ziwei.validate_ziwei_prose(sambang_prose(sentence), facts)
            assert f"삼방 외 별 언급: {second}" in res, (sentence, res)
            assert f"삼방 외 별 언급: {first}" not in res, (sentence, res)

    for benign in (
        "칠살이 태양처럼 밝아요.",
        "칠살은 태양처럼 밝아요.",
        "변화성과 태양처럼 밝아요.",
        "**변화성**과 태양처럼 밝아요.",
        "자미두수와 태양처럼 밝아요.",
        "명궁의「칠살」은 태양처럼 밝아요.",
    ):
        assert ziwei.validate_ziwei_prose(sambang_prose(benign), HARU_SAMBANG_FACTS) == [], benign


def test_distinct_inline_headers_dedup_stays_linear_on_8000_entries():
    extra = "".join(f"본문{i} ▸임시헤더{i}\n" for i in range(8000))
    raw = (
        "▸명궁과 주성\n칠살이에요.\n"
        "▸사화의 흐름\n흐름을 살펴요.\n"
        "▸삼방사정의 회조\n칠살이에요.\n"
        "▸새겨둘 점\n다듬어요.\n"
        f"{extra}"
    )
    started = time.perf_counter()
    res = ziwei.validate_ziwei_prose(raw, HARU_SAMBANG_FACTS)
    elapsed = time.perf_counter() - started
    assert elapsed < 0.5, elapsed
    assert sum(1 for item in res if item.startswith("허용되지 않은 헤더:")) == 8000
