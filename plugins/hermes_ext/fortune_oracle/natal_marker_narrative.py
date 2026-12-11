"""Personal readings of detected v4 marker evidence. No chart calculation here."""

from collections import Counter

from .reading_narrative import _subject_particle

AREAS = {
    "year": ("초년·집안 자리(년주)", "가족이나 오래된 인연 사이에서는"),
    "month": ("일터·사회 자리(월주)", "일터나 함께하는 자리에서는"),
    "day": ("나 자신·가까운 관계 자리(일주)", "가까운 관계나 내 일상에서는"),
    "time": ("개인 시간·후반부 자리(시주)", "혼자만의 시간이나 하루를 마무리할 때는"),
}
TITLES = {
    "nobles": "도움이 되는 귀인",
    "expression": "감각·표현과 움직임",
    "caution": "관계와 리듬에서 챙길 점",
}
# Each rule has its own reading, even when it is the only source for a 도화 card.
# {scene} opens the first sentence with the confirmed life area.
READINGS = {
    "nobles": {
        "noble_cheoneul": "{scene} 막힌 일을 누군가와 나누면 실마리가 보일 수 있어요. 도움받고 싶은 부분 하나를 짚어 부탁해 보세요.",
        "noble_taegeuk": "{scene} 같은 질문을 다시 꺼내 보면 답이 새롭게 느껴져요. 처음 생각과 지금 생각을 한 줄씩 적어 보세요.",
        "noble_mungok": "{scene} 말로 다 담기 어려운 느낌을 글로 옮기기 쉬워요. 기억하고 싶은 표현을 내 말로 적어 보세요.",
        "noble_cheonju": "{scene} 작은 환대만으로도 분위기가 한결 부드러워져요. 잠깐 짬을 내어 따뜻한 차 한 잔을 준비해 보세요.",
        "noble_jeongrok": "{scene} 익숙한 순서가 있으면 마음 놓고 시작하기 쉬워요. 매번 되풀이하는 일 하나를 달력에 넣어 보세요.",
        "noble_munchang": "{scene} 복잡한 생각도 차례대로 정리해 보면 한결 또렷해져요. 설명하고 싶은 내용을 세 줄로 정리해 보세요.",
        "noble_hakdang": "{scene} 새로 알게 된 것을 직접 써 보면 오래 기억하기 쉬워요. 오늘 배운 방법 하나를 작은 일에 적용해 보세요.",
        "noble_amrok": "{scene} 미리 챙겨 둔 것이 뜻밖에 수고를 덜어 줘요. 전에 저장해 둔 메모나 연락처를 찾아보세요.",
        "noble_geumyeo": "{scene} 손에 잘 맞는 도구 하나가 일상을 한결 편하게 해 줘요. 자주 쓰는 물건을 손이 닿는 곳에 놓아 보세요.",
        "noble_woldeok": "{scene} 의견이 갈려도 서로 바라는 점을 찾기 쉬워요. 함께 지키고 싶은 기준 하나를 물어보세요.",
        "noble_cheondeok": "{scene} 누군가 건넸던 작은 배려가 문득 떠오르기도 해요. 무엇이 고마웠는지 한 가지를 골라 전해 보세요.",
        "noble_samgi": "{scene} 서로 다른 경험이 하나의 아이디어로 이어지기도 해요. 전에 배운 두 가지 방법을 한 작업에 써 보세요.",
    },
    "expression": {
        "dohwa_year_triad": "{scene} 익숙한 이야기를 꺼내면 대화의 문을 열기 쉬워요. 함께 웃었던 장면을 하나 들려주세요.",
        "dohwa_day_triad": "{scene} 내 취향이 자연스러운 대화 주제가 되기도 해요. 요즘 눈길이 가는 것을 사진 한 장으로 보여 주세요.",
        "dohwa_broad_branches": "{scene} 색이나 말투의 작은 차이가 눈에 잘 들어와요. 마음에 든 이유를 짧은 말로 남겨 보세요.",
        "spirit_yeonsal": "{scene} 좋아하는 것을 나누면 서로의 취향을 알기 쉬워요. 즐겨 듣는 노래 한 곡을 소개해 보세요.",
        "spirit_hwagae": "{scene} 잠시 생각에 잠기면 흩어졌던 느낌을 모으기 쉬워요. 떠오른 장면을 간단한 그림으로 남겨 보세요.",
        "spirit_yeokma": "{scene} 잠깐 자리를 옮기면 생각이 한결 가벼워져요. 일이 막히면 자리에서 일어나 몇 걸음 걸어 보세요.",
        "spirit_jangseong": "{scene} 먼저 방향을 제안하고 싶은 마음이 드러나요. 첫걸음을 정한 뒤 다른 의견도 들어 보세요.",
        "spirit_banan": "{scene} 그동안 익힌 솜씨를 한결 편하게 발휘하는 편이에요. 손에 익은 방법 한 가지를 짧은 메모로 남겨 보세요.",
        "spirit_jisal": "{scene} 낯선 방식에도 눈길이 가요. 평소와 다른 길로 짧은 산책을 해 보세요.",
        "special_hyeonchim": "{scene} 남들이 스쳐 간 작은 차이도 또렷이 보여요. 바로 고치기 전에 무엇을 의도했는지 물어보세요.",
        "special_hongyeom": "{scene} 솔직하게 건넨 한마디에 내 취향이 잘 묻어나요. 마음에 든 점을 구체적인 말로 칭찬해 보세요.",
    },
    "caution": {
        "wonjin_all_pairs": "{scene} 같은 말도 서로 다른 뜻으로 들릴 수 있어요. 마음에 남은 말은 어떤 뜻이었는지 물어보세요.",
        "special_gwimun": "{scene} 표정이나 목소리의 작은 변화도 마음에 오래 남는 편이에요. 직접 들은 말과 내가 짐작한 뜻을 따로 적어 보세요.",
        "special_goegang": "{scene} 내 기준이 또렷할수록 결정에 힘을 싣기 쉬워요. 양보할 수 있는 부분도 하나 골라 보세요.",
        "special_baekho": "{scene} 눈앞의 일에 짧고 깊게 몰입하기 쉬워요. 손이 바빠지면 하던 일을 마친 뒤 한 호흡 쉬어 가세요.",
        "special_yangin": "{scene} 내 몫을 스스로 정하고 싶은 마음이 들기도 해요. 맡을 수 있는 범위를 한 문장으로 말해 보세요.",
        "spirit_geopsal": "{scene} 여러 부탁이 겹치면 내 일에 쓸 시간이 빠듯해져요. 답을 주기 전에 남은 시간을 먼저 살펴보세요.",
        "spirit_jaesal": "{scene} 일의 순서가 생각과 다르게 흘러가기도 해요. 지금 내 손으로 바꿀 수 있는 일부터 골라 보세요.",
        "spirit_cheonsal": "{scene} 날씨나 일정처럼 내 뜻대로 정하기 어려운 조건도 있어요. 약속 사이에 여유 시간을 조금 남겨 보세요.",
        "spirit_wolsal": "{scene} 진도가 더디면 작은 진전을 지나치기 쉬워요. 끝낸 것 하나에 표시를 해 보세요.",
        "spirit_mangsinsal": "{scene} 내 이야기를 어디까지 나눌지 망설이기도 해요. 메시지를 보내기 전에 받는 사람을 한 번 확인해 보세요.",
        "spirit_yukhae": "{scene} 사소한 약속이 겹치면 쉬는 시간이 줄어들 수 있어요. 오늘 미뤄도 괜찮은 일 하나를 내일로 옮겨 보세요.",
    },
}

DOHWA = ("dohwa_year_triad", "dohwa_day_triad", "dohwa_broad_branches", "spirit_yeonsal")
LEADS = {
    "nobles": "{} 들어와 있어 주변의 도움과 배움이 힘이 돼요.",
    "expression": "{} 감각과 움직임을 살려 줘요.",
    "caution": "{} 관계와 생활 리듬을 돌아볼 실마리를 줘요.",
}
CLOSINGS = {
    "caution": "가장 눈에 띄는 자리부터 아래 카드를 살펴보고, 오늘 바로 챙길 한 가지만 골라 보세요.",
    "expression": "눈에 들어온 자리부터 아래 카드를 읽고, 오늘 내 방식으로 써 볼 한 가지를 골라 보세요.",
    "nobles": "아래 카드에서 내게 들어온 귀인의 자리를 보고, 오늘 먼저 활용해 볼 한 가지를 골라 보세요.",
}


def bucket_lead(groups):
    leads = []
    for group in groups:
        names = "·".join(item["label"] for item in group["items"][:3])
        leads.append(LEADS[group["id"]].format(names + _subject_particle(names)))
    return " ".join(leads) or "확인한 자리에서 읽을 신살이나 귀인은 아직 없어요."


def pillar_focus(counts, available):
    if not available:
        return "지금은 확인할 수 있는 기둥이 없어요."
    prefix = ""
    if len(available) < len(AREAS):
        prefix = ("시주를 알 수 없어 " if "time" not in available else "") + "확인된 자리만 살폈어요. "
    if not counts:
        return prefix.rstrip() or "두드러지는 자리는 없어요."
    maximum = max(counts.values())
    leaders = [p for p in available if counts.get(p, 0) == maximum]
    if len(leaders) == len(available) and len(leaders) > 1:
        return prefix + "확인된 자리 곳곳에 기운이 고르게 퍼져 있어요."
    places = "와 ".join(AREAS[p][0] for p in leaders)
    return prefix + f"특히 {places} 쪽에 기운이 모여 있어요."


def action_closing(groups):
    present = {group["id"] for group in groups}
    return next((cue for key, cue in CLOSINGS.items() if key in present),
                "오늘 편안했던 순간 하나를 떠올려 보세요.")


def build_natal_marker_reading(markers):
    detected = {rule["id"]: rule for rule in markers["rules"] if rule["status"] == "detected"}
    available = markers["coverage"]["available_positions"]
    counts = Counter()
    groups = []
    dohwa_hits = [key for key in DOHWA if key in detected]
    for group_id, catalog in READINGS.items():
        items = []
        for rule_id, template in catalog.items():
            if rule_id not in detected:
                continue
            aliases = dohwa_hits if rule_id in DOHWA else [rule_id]
            if rule_id != aliases[0]:
                continue
            positions = set()
            for key in aliases:
                for match in detected[key]["evidence"]:
                    places = match["positions"] if "positions" in match else [match["position"]]
                    positions.update(places)
                    counts.update(places)
            ordered = [p for p in available if p in positions]
            if rule_id in DOHWA:
                label = "도화"
            elif rule_id == "wonjin_all_pairs":
                label = "원진"
            else:
                label = detected[rule_id]["label"]
            items.append({
                "id": "dohwa" if rule_id in DOHWA else rule_id,
                "label": label,
                "pillar_label": " · ".join(AREAS[p][0] for p in ordered),
                "reading": template.format(scene=AREAS[ordered[0]][1]),
            })
        if items:
            groups.append({"id": group_id, "title": TITLES[group_id], "items": items})
    parts = {"bucket_lead": bucket_lead(groups), "pillar_focus": pillar_focus(counts, available),
             "action_closing": action_closing(groups)}
    return {"schema_version": 1, "rule_version": "natal-marker-reading-v1",
            "summary": {"headline": "내 사주에서 눈여겨볼 자리", "text": " ".join(parts.values()), "parts": parts},
            "groups": groups}
