#!/usr/bin/env python3
"""Measure the first screen of the fortune web app against the issue #12 budget.

First screen means everything the browser must fetch to draw the input screen
and be ready to show a reading, with the transfer encoding a static host uses.
This is a static estimate of the assets, not a measurement of a running server:
scripts/check_fortune_web_reading_flow_browser.py reads the browser's own
``encodedBodySize`` for the same files. The 300 KiB ceiling is 300 KiB plus a
2.5% rounding allowance agreed as "300KB 안팎".

* the HTML document (the Jinja template, since both flags only add markup),
* the stylesheet and the four deferred scripts,
* the two subset font files requested by ``@font-face``.

Images are not included because they are lazy-loaded (``loading="lazy"`` with an
explicit size), and the Open Graph image is fetched by link previews, not by the
reader's browser. The accepted ceiling is "300KB 안팎": 300 KiB plus the 2.5%
rounding an "around" budget allows.

Usage:
    python3 scripts/check_fortune_web_first_screen_budget.py [--json]
"""
from __future__ import annotations

import argparse
import gzip
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
STATIC = REPO / "web/fortune_web/static"
TEXT_ASSETS = ("index.html", "style.css", "app.js", "share-card.js", "integrated-card.js", "reading-flow.js")
FONT_ASSETS = ("fonts/pretendard-variable.woff2", "fonts/fortune-korean.woff2")
BUDGET_BYTES = int(300 * 1024 * 1.025)
TEXT_BUDGET_BYTES = 120 * 1024
FONT_BUDGET_BYTES = 210 * 1024


def transferred_bytes(path: Path) -> int:
    """woff2 is already compressed; text assets are measured as gzip on the wire."""
    if path.suffix == ".woff2":
        return path.stat().st_size
    return len(gzip.compress(path.read_bytes(), compresslevel=9, mtime=0))


def measure() -> dict:
    rows, missing = [], []
    for name in TEXT_ASSETS + FONT_ASSETS:
        path = STATIC / name
        if not path.exists():
            missing.append(name)
            continue
        rows.append({"path": name, "raw": path.stat().st_size, "transfer": transferred_bytes(path),
                     "kind": "font" if name in FONT_ASSETS else "text"})
    text = sum(row["transfer"] for row in rows if row["kind"] == "text")
    fonts = sum(row["transfer"] for row in rows if row["kind"] == "font")
    total = text + fonts
    return {"rows": rows, "missing": missing, "text_bytes": text, "font_bytes": fonts,
            "total_bytes": total, "budget_bytes": BUDGET_BYTES,
            "text_budget_bytes": TEXT_BUDGET_BYTES, "font_budget_bytes": FONT_BUDGET_BYTES,
            "ok": not missing and total <= BUDGET_BYTES and text <= TEXT_BUDGET_BYTES and fonts <= FONT_BUDGET_BYTES}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the measurement as JSON")
    args = parser.parse_args()
    result = measure()
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print(f"{'asset':38} {'raw':>10} {'transfer':>10}")
        for row in result["rows"]:
            print(f"{row['path']:38} {row['raw']:>10,} {row['transfer']:>10,}")
        print(f"{'first screen total':38} {'':>10} {result['total_bytes']:>10,} / {result['budget_bytes']:,}")
        print(f"  text (gzip): {result['text_bytes']:,} / {result['text_budget_bytes']:,}"
              f" · fonts (woff2): {result['font_bytes']:,} / {result['font_budget_bytes']:,}")
        if result["missing"]:
            print("missing assets: " + ", ".join(result["missing"]))
        print("PASS" if result["ok"] else "OVER BUDGET")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
