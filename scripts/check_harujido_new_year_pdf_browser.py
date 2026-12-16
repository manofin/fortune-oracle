#!/usr/bin/env python3
"""Generate and check three offline Chromium print samples for visual review."""

import argparse
import json
from pathlib import Path

from build_harujido_new_year_pdf import generate_samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--ephemeris", type=Path, help="Verified local DE440s file")
    parser.add_argument("--require-all-systems", action="store_true",
                        help="Fail if any report lacks a system, Daewoon or Ziwei chart")
    args = parser.parse_args()
    try:
        reports = generate_samples(args.output, ephemeris=args.ephemeris,
                                   require_all_systems=args.require_all_systems)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")
    print(json.dumps(reports, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
