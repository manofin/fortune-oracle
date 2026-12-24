"""The 64 yut lots recorded in Yu Deukgong's Gyeongdo japji, with their sources.

``yut_lots.json`` keeps the classical text apart from the site's own translation
and suggestion. ``docs/YUT_SOURCES.md`` records the collation of both sources.
"""
import json
from pathlib import Path

# 1 도, 2 개, 3 걸, 4 윷 or 모: the book gives 윷 and 모 the same lot.
THROWS = {"1": "도", "2": "개", "3": "걸", "4": "모"}
SOURCES = {
    "original": "https://zh.wikisource.org/wiki/%E4%BA%AC%E9%83%BD%E9%9B%9C%E8%AA%8C/%E5%8D%B7%E4%B9%8B%E4%BA%8C",
    "collation": "https://encykorea.aks.ac.kr/Article/E0042795",
}
LOTS = tuple({**lot, "names": "·".join(THROWS[digit] for digit in lot["throws"])}
             for lot in json.loads(Path(__file__).with_name("yut_lots.json").read_text(encoding="utf-8")))
