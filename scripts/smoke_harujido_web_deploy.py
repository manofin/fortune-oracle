#!/usr/bin/env python3
"""Check a deployed Harujido web origin using a disposable five-system profile."""
import argparse
from http.client import HTTPException
import json
import math
import re
import sys
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, HTTPErrorProcessor, Request, build_opener


SYSTEMS = ("bazi", "ziwei", "western", "vedic", "qimen")
INTEGRATED = "/api/readings/integrated"
PROFILE = {
    "display_name": "스모크점검", "birth_date": "1990-05-15",
    "birth_calendar": "solar", "birth_leap_month": False,
    "birth_time": "12:30", "birth_time_precision": "exact", "gender": "male",
    "timezone": "Asia/Seoul", "birthplace_text": "서울",
    "latitude": 37.5665, "longitude": 126.9780,
}


class KeepStatus(HTTPErrorProcessor):
    """Inspect the original status, including redirects and the expected 404."""

    def http_response(self, request, response):
        return response

    https_response = http_response


def fail(message):
    # Report both a failed check and any subsequent cleanup failure. Never
    # echo server bodies, cookies, profile fields or CSRF tokens.
    print(f"FAIL {message}", file=sys.stderr)
    raise SystemExit(1)


def check_systems(report):
    methods = report.get("methods")
    if not isinstance(methods, list):
        methods = []
    failed = []
    for name in SYSTEMS:
        rows = [row for row in methods if isinstance(row, dict) and row.get("method") == name]
        if len(rows) != 1 or rows[0].get("used_in_reading") is not True or rows[0].get("status") != "ready":
            failed.append(name)
    if failed:
        fail(f"{INTEGRATED} missing or not ready for {', '.join(failed)}")
    if report.get("used_count") != len(SYSTEMS) or len(methods) != len(SYSTEMS):
        fail(f"{INTEGRATED} expected five methods and used_count == 5")


def check_core_font(home, css):
    """The operator's details in the footer exist only on the server, so compare the deployed home.

    A character outside the core face makes every new visitor fetch another 120-150 KB file.
    """
    face = re.search(r"/pretendard-core\.woff2'[^}]*unicode-range:([^;}]+)", css)
    if not face:
        fail("/assets/fonts.css has no pretendard-core.woff2 face")
    core = set()
    for span in face[1].split(","):
        first, _, last = span.strip().removeprefix("U+").partition("-")
        core.update(range(int(first, 16), int(last or first, 16) + 1))
    if extra := sorted({char for char in home if char >= " " and ord(char) not in core}):
        fail(f"all other checks passed, but / has characters outside pretendard-core.woff2: {' '.join(extra)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True, help="Deployment origin, e.g. https://harujido.example.com")
    parser.add_argument("--expected-version", help="Exact version reported by /healthz")
    parser.add_argument("--expect-qimen", action="store_true", help="Require /api/qimen to return 200 instead of 404")
    parser.add_argument("--timeout", type=float, default=20, help="Timeout in seconds per request (default 20)")
    args = parser.parse_args()
    origin = args.base_url.rstrip("/")
    url = urlsplit(origin)
    if (url.scheme not in ("http", "https") or not url.hostname or url.username is not None
            or url.path or url.query or url.fragment):
        parser.error("--base-url must be an HTTP(S) origin without credentials or a path")
    if not math.isfinite(args.timeout) or args.timeout <= 0:
        parser.error("--timeout must be positive and finite")

    opener = build_opener(HTTPCookieProcessor(), KeepStatus())

    def request(path, *, method="GET", payload=None, status_only=None):
        headers = {}
        if method != "GET":
            headers.update({"Origin": origin, "X-CSRF-Token": csrf})
        body = None
        if payload is not None:
            body = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        req = Request(origin + path, data=body, headers=headers, method=method)
        try:
            with opener.open(req, timeout=args.timeout) as response:
                status = response.status
                raw = response.read()
        except (HTTPException, OSError, ValueError) as exc:
            fail(f"{method} {path} {type(exc).__name__}")
        if status_only is not None:
            if status != status_only:
                fail(f"{method} {path} HTTP {status}, expected {status_only}")
            return raw.decode("utf-8", "replace")
        try:
            result = json.loads(raw)
        except ValueError:
            fail(f"{method} {path} HTTP {status}, invalid JSON")
        if not isinstance(result, dict):
            fail(f"{method} {path} HTTP {status}, expected a JSON object")
        # A report with no successful systems is returned with HTTP 503.
        if path == INTEGRATED and (status == 200 or "methods" in result):
            check_systems(result)
        if status != 200:
            fail(f"{method} {path} HTTP {status}, expected 200")
        if path.startswith("/api/") and result.get("ok") is not True:
            fail(f"{method} {path} expected ok=true")
        return result

    health = request("/healthz")
    if health.get("status") != "ok":
        fail("/healthz expected status=ok")
    if args.expected_version is not None and health.get("version") != args.expected_version:
        fail("/healthz version mismatch")
    pages = {path: request(path, status_only=200)
             for path in ("/", "/samples", "/privacy", "/assets/manifest.webmanifest", "/assets/fonts.css")}
    request("/api/qimen", status_only=200 if args.expect_qimen else 404)

    session = request("/api/session")
    csrf = session.get("csrf")
    if not isinstance(csrf, str) or not csrf or session.get("profile") is not None:
        fail("/api/session expected a fresh session and CSRF token")
    try:
        request("/api/profile", method="PUT", payload=PROFILE)
        for path in (INTEGRATED, "/api/readings/today", "/api/chart"):
            result = request(path)
            if result.get("computed") is not True:
                fail(f"{path} expected computed=true")
    finally:
        request("/api/profile", method="DELETE")
    check_core_font(pages["/"], pages["/assets/fonts.css"])
    print("PASS Harujido web deployment, all five systems ready, synthetic profile deleted")


if __name__ == "__main__":
    main()
