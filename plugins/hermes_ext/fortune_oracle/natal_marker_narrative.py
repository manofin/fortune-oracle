"""Personal readings of detected v4 marker evidence. No chart calculation here."""

from collections import Counter

from .reading_narrative import _subject_particle

AREAS = {
    "year": ("초년·집안 자리(년주)", "가족이나 오래된 인연 사이에서는"),
    "month": ("일터·사회 자리(월주)", "일터나 함께하는 자리에서는"),
    "day": ("나 자신·가까운 관계 자리(일주)", "가까운 관계나 내 일상에서는"),
    "time": ("개인 시간·후반부 자리(시주)", "하루를 마무리할 때는"),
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
        "noble_cheoneul": "{scene} 일이 막히면 먼저 도움을 구하나요? 혼자 할 부분과 함께할 부분을 나눠 적어 보세요.",
        "noble_taegeuk": "{scene} 같은 질문을 나중에 다시 꺼내나요? 처음 답과 지금 답을 한 줄씩 적어 보세요.",
        "noble_mungok": "{scene} 말로 전하기 전에 먼저 글로 쓰나요? 최근에 쓴 초안과 보낸 글을 나란히 놓고 읽어 보세요.",
        "noble_cheonju": "{scene} 모임에 앞서 먹을 것을 챙기나요? 함께할 사람에게 마실 것을 미리 물어보세요.",
        "noble_jeongrok": "{scene} 매주 같은 날에 같은 일을 맡나요? 지난달 달력에서 그 일을 한 날을 짚어 보세요.",
        "noble_munchang": "{scene} 긴 설명을 시작하기 전에 순서부터 정하나요? 다음 설명은 작은 제목으로 나눠 보세요.",
        "noble_hakdang": "{scene} 새로 배운 방법을 그날 바로 써 보나요? 배운 대로 한 부분과 바꾼 부분을 나눠 적어 보세요.",
        "noble_amrok": "{scene} 일이 막히면 지난 기록부터 찾나요? 최근에 다시 쓴 메모에 날짜를 남겨 보세요.",
        "noble_geumyeo": "{scene} 모임 장소를 정할 때 오는 길부터 확인하나요? 약속 장소로 가는 길을 미리 알려 주세요.",
        "noble_woldeok": "{scene} 의견이 갈릴 때 합의한 점부터 말하나요? 함께 정한 것과 남은 문제를 따로 적어 보세요.",
        "noble_cheondeok": "{scene} 실수가 생기면 다시 맡을 기회를 주나요? 고칠 부분과 다시 해 볼 날짜를 함께 정해 보세요.",
        "noble_samgi": "{scene} 따로 배운 기술을 한 작업에 함께 쓰나요? 최근 작업에서 각 기술을 쓴 단계를 짚어 보세요.",
    },
    "expression": {
        "dohwa_year_triad": "{scene} 함께한 일로 대화를 시작하나요? 지난 모임에서 남긴 사진 한 장을 골라 보여 주세요.",
        "dohwa_day_triad": "{scene} 내 취향을 먼저 이야기하나요? 즐겨 듣는 노래 한 곡을 소개해 보세요.",
        "dohwa_broad_branches": "{scene} 같은 물건도 색을 바꿔 가며 고르나요? 최근에 고른 두 물건의 색을 비교해 보세요.",
        "spirit_yeonsal": "{scene} 새로 찾은 노래를 주변에 전하나요? 마지막으로 보낸 곡에 어떤 답이 왔는지 살펴보세요.",
        "spirit_hwagae": "{scene} 하루를 글이나 그림으로 기록하나요? 오늘 본 장면 하나를 그림으로 남겨 보세요.",
        "spirit_yeokma": "{scene} 하던 일이 막히면 자리를 옮기나요? 자리를 옮긴 뒤 어디서 다시 시작했는지 적어 보세요.",
        "spirit_jangseong": "{scene} 함께할 일의 순서를 먼저 제안하나요? 다른 사람이 낸 안도 함께 적어 보세요.",
        "spirit_banan": "{scene} 손에 익은 방법을 다른 사람에게 보여 주나요? 자주 쓰는 방법 하나를 순서대로 적어 보세요.",
        "spirit_jisal": "{scene} 같은 곳에 갈 때도 새 길을 택하나요? 지난번과 다른 길로 걸어 보세요.",
        "special_hyeonchim": "{scene} 글을 읽을 때 숫자와 이름부터 대조하나요? 고친 곳과 원문을 나란히 놓고 살펴보세요.",
        "special_hongyeom": "{scene} 인사할 때 상대의 이름부터 부르나요? 다음 인사에 함께했던 일 한 가지를 넣어 보세요.",
    },
    "caution": {
        "wonjin_all_pairs": "{scene} 약속을 정한 뒤 각자 따로 기록하나요? 서로 적은 시간과 장소를 맞춰 보세요.",
        "special_gwimun": "{scene} 말투가 달라진 이유를 바로 묻나요? 직접 들은 말과 내가 짐작한 뜻을 따로 적어 보세요.",
        "special_goegang": "{scene} 결정을 앞두고 양보할 수 없는 조건부터 밝히나요? 바꿀 수 있는 조건도 하나 골라 보세요.",
        "special_baekho": "{scene} 한 단계를 마치자마자 다음 일을 시작하나요? 넘어가기 전에 방금 끝낸 부분을 다시 살펴보세요.",
        "special_yangin": "{scene} 역할을 나눌 때 내 몫부터 정하나요? 맡을 범위를 말하고 상대가 맡을 몫도 물어보세요.",
        "spirit_geopsal": "{scene} 추가 요청을 받고 내 일부터 미루나요? 답하기 전에 달력에서 이미 잡힌 일정을 짚어 보세요.",
        "spirit_jaesal": "{scene} 한 건이 늦어지면 남은 일정도 전부 바꾸나요? 그대로 둘 수 있는 일을 골라 보세요.",
        "spirit_cheonsal": "{scene} 이동 시간을 빼고 약속을 이어 잡나요? 달력에 이동 시간도 따로 넣어 보세요.",
        "spirit_wolsal": "{scene} 작업이 길어지면 끝난 부분도 다시 손보나요? 이미 검토를 마친 곳에 표시해 보세요.",
        "spirit_mangsinsal": "{scene} 개인에게 할 말을 모임 전체에 전하나요? 글을 보내기 전에 받는 사람을 확인해 보세요.",
        "spirit_yukhae": "{scene} 쉬는 시간에 작은 일을 몰아서 처리하나요? 그중 내일 해도 되는 일 하나를 옮겨 보세요.",
    },
}

DOHWA = ("dohwa_year_triad", "dohwa_day_triad", "dohwa_broad_branches", "spirit_yeonsal")
LEADS = {
    "nobles": "{} 도움과 배움에 관한 귀인으로 나왔어요.",
    "expression": "{} 표현과 움직임을 다루는 카드에 있어요.",
    "caution": "{} 관계와 생활 리듬을 살피는 항목이에요.",
}
CLOSINGS = {
    "caution": "아래 카드에서 최근 약속이나 일정과 관련된 질문을 골라 보세요.",
    "expression": "아래 카드의 질문에 최근에 한 행동을 예로 들어 답해 보세요.",
    "nobles": "아래 귀인 카드에서 오늘 해 볼 행동 하나를 골라 보세요.",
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
        prefix = ("시주를 알 수 없어 " if "time" not in available else "") + "확인된 자리만 살펴봤어요. "
    if not counts:
        return prefix.rstrip() or "두드러지는 자리는 없어요."
    maximum = max(counts.values())
    leaders = [p for p in available if counts.get(p, 0) == maximum]
    if len(available) == 1:
        return prefix + f"{AREAS[leaders[0]][0]}에서 조건에 맞는 기록을 {maximum}건 찾았어요."
    if len(leaders) == len(available):
        return prefix + f"확인된 자리마다 조건에 맞는 기록이 {maximum}건씩 있어요."
    places = "와 ".join(AREAS[p][0] for p in leaders)
    each = "각 " if len(leaders) > 1 else ""
    return prefix + f"{places}에서 조건에 맞는 기록이 {each}{maximum}건으로 가장 많아요."


def action_closing(groups):
    present = {group["id"] for group in groups}
    return next((cue for key, cue in CLOSINGS.items() if key in present),
                "입력한 출생 정보를 확인해 보세요.")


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
