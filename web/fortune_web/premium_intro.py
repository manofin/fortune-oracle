"""Issue #20: chapter 01 (서장) of the paid 「정밀 풀이 · 한 주제」 reading.

The free web reading's first chapter is the integrated personality story. The paid
reading starts somewhere else: the three period values the free chart already
shows (the current 대운 interval, this year's 세운 with the current month, the
자미두수 명궁). This module ties those values into one short chapter.

It only accepts the *projected* free chart reports (``chart_boundary.free_*``),
so it cannot quote anything the free boundary removed: no later 대운, no other
months, no other palaces, no interpretation/practice text.
"""

RULE_VERSION = "premium-intro-v1"
TITLE = "지금 계산된 시기 세 가지"
BASIS = "위 시기 값은 출생정보로 계산했으며 무료 화면과 같은 계산입니다."
BASIS_WITH_MING = "명궁 풀이 외의 해석은 2장부터 고른 주제에 맞춰 붙습니다."
BASIS_WITHOUT_MING = "해석은 2장부터 고른 주제에 맞춰 붙습니다."
CLOSING = ("정밀 풀이는 위 계산값을 고른 주제 하나에 맞춰 엮습니다. 2장부터 다음 대운 이후의 흐름, "
           "나머지 11개월 월운, 나머지 11궁 해설을 주제에 맞춰 읽고, 실천 방향과 멈출 지점을 정리합니다.")


def _ready(report):
    return isinstance(report, dict) and report.get("status") == "ready"


def _dayun_sentence(dayun):
    if not _ready(dayun) or len(dayun.get("cycles") or []) != 1:
        return None
    cycle = dayun["cycles"][0]
    return (f"지금은 {cycle['start_year']}~{cycle['end_year']}년의 {cycle['pillar']}({cycle['pillar_korean']}) "
            f"대운 구간입니다(연 나이 {cycle['age_from']}~{cycle['age_to']}세). 일간 기준 십성은 "
            f"{cycle['ten_god']}, 천간은 {cycle['stem_element']}·지지는 {cycle['branch_element']} 오행입니다.")


def _seun_sentence(seun):
    if not _ready(seun) or not seun.get("seun") or len(seun.get("months") or []) != 1:
        return None
    year, month = seun["seun"], seun["months"][0]
    return (f"올해 {year['year']}년 세운은 {year['pillar']}({year['pillar_korean']}, 일간 기준 {year['ten_god']})이며, "
            f"지금은 {month['label']} {month['pillar']}({month['pillar_korean']}, {month['ten_god']}) 구간입니다"
            f"({month['start_date'].replace('-', '.')}~{month['end_date'].replace('-', '.')}).")


def _star(star):
    text = f"{star['korean']}({star['brightness_label']})" if star.get("brightness_label") else star["korean"]
    return f"{text}·{star['sihua']}" if star.get("sihua") else text


def _ming_sentences(ziwei):
    if not _ready(ziwei) or len(ziwei.get("palaces") or []) != 1:
        return []
    ming = ziwei["palaces"][0]
    if ming.get("id") != "ming":
        return []
    place = f"자미두수 명궁은 {ming['branch_korean']}궁({ming['ganzhi_korean']})"
    if ming.get("is_empty") or not ming.get("main_stars"):
        return [f"{place}이며 주성이 없는 공궁입니다."]
    stars = ", ".join(_star(star) for star in ming["main_stars"])
    sentences = [f"{place}에 있고 주성은 {stars}입니다."]
    if ming.get("reading"):
        sentences.append(ming["reading"])
    return sentences


def build(dayun, seun, ziwei):
    """Return chapter 01 from the projected free reports, or an unavailable stub."""
    ming = _ming_sentences(ziwei)
    ming_reading = len(ming) > 1
    parts = (("대운", _dayun_sentence(dayun)), ("세운", _seun_sentence(seun)), ("명궁", " ".join(ming) or None))
    paragraphs = [text for _, text in parts if text]
    # Say what is missing instead of silently shrinking the chapter. Every name
    # here ends in a final consonant, so the particle is always 은.
    omitted = [f"{name}은 계산값이 없어 이 장에서 뺐습니다." for name, text in parts if not text]
    if not paragraphs:
        return {"schema_version": 1, "rule_version": RULE_VERSION, "status": "unavailable",
                "title": TITLE, "paragraphs": [], "basis": "",
                "reason": "서장에 쓸 대운·세운·명궁 계산값이 없습니다. 출생시각과 성별을 입력하면 계산할 수 있습니다."}
    return {"schema_version": 1, "rule_version": RULE_VERSION, "status": "ready", "title": TITLE,
            "paragraphs": paragraphs + [CLOSING],
            "basis": " ".join([BASIS, BASIS_WITH_MING if ming_reading else BASIS_WITHOUT_MING] + omitted),
            "reason": ""}
