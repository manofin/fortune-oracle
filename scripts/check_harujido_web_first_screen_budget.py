#!/usr/bin/env python3
"""Estimate the compressed assets for the anonymous first screen of the web app.

Measure the gzip response for / with both feature flags, including the inline
lunar calendar, plus compressed static assets, the core and heading WOFF2 and
the report page in the hero. For network transfer including response headers and
on-demand nickname fonts, run
``scripts/check_harujido_web_font_budget_browser.py``.

Usage (with web/requirements.txt installed):
    python3 scripts/check_harujido_web_first_screen_budget.py [--stars] [--json]
"""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "web/harujido_web/static"
# One theme is downloaded. Budget for the larger dark SVG.
TEXT_ASSETS = ("index.html", "fonts.css", "style.css", "home.css", "theme.css", "theme-dark.css", "theme.js",
               "icons/compass-full-dark.svg", "icons/star-chart.svg", "birth-cities.js", "birth-calendar.js", "app.js",
               "share-card.js", "integrated-card.js", "reading-flow.js")
FONT_ASSETS = ("fonts/pretendard-core.woff2", "fonts/harujido-serif.woff2")
# The hero shows one real report page. The other sample pages load near the offer.
IMAGE_ASSETS = ("2027/thumb-11.webp",)
# Issue #12 ("첫 화면 예산 300KB 안팎") is the basis for the 300 KiB budget.
# A 2.5% rounding allowance gives 307.5 KiB, or int(300 * 1024 * 1.025) = 314,880 B.
# The browser enforces this limit, the two home fonts and zero external
# requests for anonymous cold loads. The returning nickname (힣뷁) case requires
# selective chunks, self-hosted glyphs and zero external requests. Its transfer
# total is a reference measurement with a non-blocking warning above 400 KiB (409,600 B).
BUDGET_BYTES = 314_880
# 2026-12-23 판매 전 화면 작업 여유 확보. 다음 상향 전 줄이는 작업 먼저
TEXT_BUDGET_BYTES = 128 * 1024  # 131,072 B of compressed text assets
FONT_BUDGET_BYTES = 140 * 1024  # 143,360 B for pretendard-core.woff2 and harujido-serif.woff2


def home_sizes(stars: bool = False) -> tuple[int, int]:
    """Render the anonymous page in-process, without a network or a real store."""
    for folder in ("web", "plugins"):
        sys.path.insert(0, str(REPO / folder))
    from harujido_web import create_app

    with TemporaryDirectory(prefix="harujido-budget-") as tmp:
        app = create_app({"TESTING": True, "SECRET_KEY": secrets.token_hex(32),
                          "WEB_STORE": str(Path(tmp) / "budget.sqlite3"), "START_CLEANUP": False,
                          "PUBLIC_ORIGIN": "", "MAIL_ORDER_NUMBER": "", "SUPPORT_PHONE": "",
                          "INTEGRATED_ENABLED": True, "BIRTH_LOCATION_ENABLED": True, "STARS_ENABLED": stars})
        response = app.test_client().get("/", headers={"Accept-Encoding": "gzip"})
        if response.status_code != 200 or response.headers.get("Content-Encoding") != "gzip":
            raise RuntimeError("Expected a gzipped home page")
        return len(gzip.decompress(response.data)), len(response.data)


def asset_sizes(path: Path, stars: bool = False) -> tuple[int, int]:
    if path.name == "index.html":
        return home_sizes(stars)
    raw = path.stat().st_size
    if path.suffix in (".woff2", ".webp"):
        return raw, raw
    return raw, len(gzip.compress(path.read_bytes(), compresslevel=9, mtime=0))


def measure(stars: bool = False) -> dict:
    rows, missing = [], []
    kinds = dict.fromkeys(TEXT_ASSETS, "text") | dict.fromkeys(FONT_ASSETS, "font") | dict.fromkeys(IMAGE_ASSETS, "image")
    for name, kind in kinds.items():
        path = STATIC / name
        if not path.exists():
            missing.append(name)
            continue
        raw, transfer = asset_sizes(path, stars)
        rows.append({"path": name, "raw": raw, "transfer": transfer, "kind": kind})
    text, fonts, images = (sum(row["transfer"] for row in rows if row["kind"] == kind)
                           for kind in ("text", "font", "image"))
    total = text + fonts + images
    return {"rows": rows, "missing": missing, "text_bytes": text, "font_bytes": fonts,
            "image_bytes": images, "total_bytes": total, "budget_bytes": BUDGET_BYTES,
            "text_budget_bytes": TEXT_BUDGET_BYTES, "font_budget_bytes": FONT_BUDGET_BYTES,
            "ok": not missing and total <= BUDGET_BYTES and text <= TEXT_BUDGET_BYTES and fonts <= FONT_BUDGET_BYTES}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the measurement as JSON")
    parser.add_argument("--stars", action="store_true", help="measure the home page with the /stars link")
    args = parser.parse_args()
    result = measure(args.stars)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"{'asset':38} {'raw':>10} {'transfer':>10}")
        for row in result["rows"]:
            print(f"{row['path']:38} {row['raw']:>10,} {row['transfer']:>10,}")
        print(f"{'first screen total':38} {'':>10} {result['total_bytes']:>10,} / {result['budget_bytes']:,}")
        print(f"  text (gzip): {result['text_bytes']:,} / {result['text_budget_bytes']:,}"
              f" · fonts (woff2): {result['font_bytes']:,} / {result['font_budget_bytes']:,}"
              f" · images: {result['image_bytes']:,}")
        if result["missing"]:
            print("missing assets: " + ", ".join(result["missing"]))
        print("PASS" if result["ok"] else "OVER BUDGET")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
