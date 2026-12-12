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
