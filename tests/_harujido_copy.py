"""Shared editorial checks for the integrated, daily and D-day copy inventories."""
import re

ACCIDENT = re.compile(r"(?:교통사고|(?<![가-힣])사고(?=수|[가를는로의에도]|\s|[^\w]|$))")
FILLER = ("수록", "다 보면", "늘면서", "기운", "흐름", "호흡", "판을 연다", "판 전체", "밀도",
          "공통으로", "마음", "불안", "부담", "구조예요", "동시에 짚었어요", "함께 작동해요",
          "0개로 하위권", "좋은 날", "중요하게 여기는 것", "할 수 있어요")


def check_copy(line):
    assert not ACCIDENT.search(line), line
    assert not re.search(r"\d|[a-zA-Z]|다\s*보면", line), line
    for phrase in FILLER:
        assert phrase not in line, (phrase, line)


# Rendered evidence includes numbers, degrees and method names in Latin letters.
# Keep the same prose checks as the copy inventory without banning those facts.
_BARNUM = re.compile(
    r"다\s*보면|한마디로\s*말하기\s*어려운\s*날|어긋남이[^.?!]*단서|"
    r"분인 것 같아요|같은 분이에요|한 박자 늦|제자리[를로] 잡|싶어요|"
    r"안정감|안도감|안심이|편안해|편해져|힘이 나요|기분이|느껴져|"
    r"아깝지|덜 지쳐|답답|서운|망설|\d+\s*분(?:간|씩|만)?\b"
)

# Retire the interpreter's comma lead-ins altogether. Matching the rest of
# that sentence catches new action verbs without maintaining a verb list.
_SPLIT_SUBJECT = re.compile(
    r"(?:짚으면|풀면|적용하면|연결하면|짚을\s*때|풀\s*때|볼\s*때|예(?:로|를)\s*들면|따르면)"
    r"\s*,\s*[^.?!\n]*[가-힣]요(?=[.?!]|$)"
)


def check_narrative(text):
    assert not ACCIDENT.search(text), text
    assert not re.search(r"[을를]\s+기준으로는", text), text
    split = _SPLIT_SUBJECT.search(text)
    assert not split, (split.group(), text)
    hit = _BARNUM.search(text)
    assert not hit, (hit.group(), text)
    for phrase in FILLER:
        assert phrase not in text, (phrase, text)
