#!/usr/bin/env python3
"""Loopback-only, real Gunicorn throughput check with isolated synthetic sessions.

Run with a Python environment containing the application's dependencies and
Gunicorn. --source can point at an exported baseline; --reference compares every
complete JSON response with a previous run. No production service or DB is used.
The fixed clock changes the reading date, not rate-limiter wall-clock behavior.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import hashlib
import http.client
from http.cookies import SimpleCookie
import json
import math
import os
from pathlib import Path
import platform
import secrets
import signal
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time


NOW = "2026-10-28T01:00:00+00:00"
ROUTE = "/api/readings/today"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def profiles(count):
    return [{"birth_date": (date(1980, 1, 1) + timedelta(days=137 * i)).isoformat(),
             "birth_time": f"{(i * 3 + 5) % 24:02}:{(i * 7 + 11) % 60:02}",
             "display_name": f"가상부하{i:02}", "timezone": "Asia/Seoul",
             "gender": "male" if i % 2 == 0 else "female"} for i in range(count)]


class Client:
    def __init__(self, port):
        self.port = port
        self.connection = http.client.HTTPConnection("127.0.0.1", port, timeout=45)
        self.headers = {"Origin": f"http://127.0.0.1:{port}", "Accept-Encoding": "identity"}

    def request(self, method, path, payload=None):
        headers = dict(self.headers)
        body = None
        if payload is not None:
            body = json.dumps(payload).encode()
            headers["Content-Type"] = "application/json"
        self.connection.request(method, path, body=body, headers=headers)
        response = self.connection.getresponse()
        raw = response.read()
        if cookie := response.getheader("Set-Cookie"):
            parsed = SimpleCookie(cookie)
            self.headers["Cookie"] = "; ".join(f"{key}={item.value}" for key, item in parsed.items())
        return response.status, json.loads(raw)

    def close(self):
        self.connection.close()


def source_digest(source):
    hashes = {}
    for folder in (source / "web/fortune_web", source / "plugins/hermes_ext/fortune_oracle"):
        for path in sorted(folder.rglob("*")):
            if (path.suffix in {".py", ".js", ".mjs"} and "node_modules" not in path.parts
                    and path.is_file()):
                hashes[str(path.relative_to(source))] = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest(hashes)


def percentile95(values):
    return sorted(values)[math.ceil(len(values) * .95) - 1] if values else None


def measure(clients, expected, rounds):
    barrier = threading.Barrier(len(clients) + 1)

    def run(index):
        client = clients[index]
        rows = []
        barrier.wait()
        for _ in range(rounds):
            start = time.perf_counter()
            status, computed, identical, error = None, False, False, None
            try:
                status, body = client.request("GET", ROUTE)
                computed = status == 200 and body.get("ok") is True and body.get("computed") is True
                identical = computed and digest(body) == expected[index]
            except Exception as exc:
                # No response bodies, cookies or CSRF secrets enter diagnostics.
                error = type(exc).__name__
                client.close()
            rows.append({"latency_seconds": time.perf_counter() - start, "status": status,
                         "computed": computed, "identical": identical, "error": error})
        return rows

    with ThreadPoolExecutor(max_workers=len(clients)) as pool:
        pending = [pool.submit(run, i) for i in range(len(clients))]
        start = time.perf_counter()
        barrier.wait()
        rows = [row for future in pending for row in future.result()]
        elapsed = time.perf_counter() - start
    good = [row for row in rows if row["identical"]]
    return {"requests": len(rows), "elapsed_seconds": elapsed,
            "computed_responses": sum(row["computed"] for row in rows),
            "verified_responses": len(good),
            "computed_per_second": sum(row["computed"] for row in rows) / elapsed,
            "verified_per_second": len(good) / elapsed,
            "failure_rate": 1 - len(good) / len(rows),
            "response_mismatches": sum(row["computed"] and not row["identical"] for row in rows),
            "latency_p95_seconds": percentile95([row["latency_seconds"] for row in rows]),
            "verified_latency_p95_seconds": percentile95([row["latency_seconds"] for row in good]),
            "http_status_counts": dict(Counter(str(row["status"]) for row in rows)),
            "transport_errors": dict(Counter(row["error"] for row in rows if row["error"])),
            "samples": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--label", default="working-tree")
    parser.add_argument("--clients", type=int, default=12)
    parser.add_argument("--rounds", type=int, default=32)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    # Even if the entire run fits in one 60s window, default budgets remain safe.
    if not (1 <= args.clients <= 32 and args.rounds > 0 and args.repeats > 0
            and args.rounds * args.repeats + 3 <= 120
            and args.clients * (args.rounds * args.repeats + 3) <= 3500):
        parser.error("Use 1..32 clients; total per-client requests <=120 and total requests <=3500")
    if args.reference and args.reference.resolve() == args.output.resolve():
        parser.error("Reference and output must be different files")
    source = args.source.resolve()
    inputs = profiles(args.clients)
    before = source_digest(source)
    reference = json.loads(args.reference.read_text()) if args.reference else None
    if reference and (reference["profiles"] != inputs or reference["now"] != NOW):
        parser.error("Reference must use exactly the same synthetic profiles and clock")
    if reference and (reference["rounds"] != args.rounds or len(reference["repeats"]) != args.repeats):
        parser.error("Reference must use the same rounds and repeats")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="fortune-throughput-") as temporary:
        folder = Path(temporary)
        (folder / "bench_wsgi.py").write_text(
            "from datetime import datetime\nfrom fortune_web import create_app\n"
            f"app = create_app({{'SECRET_KEY': {secrets.token_hex(32)!r}, "
            f"'WEB_STORE': {str(folder / 'isolated.sqlite3')!r}, 'COOKIE_SECURE': False, "
            f"'NOW': datetime.fromisoformat({NOW!r})}})\n"
            "assert app.config['TESTING'] is False\n"
            "assert app.config['RATE_LIMIT_REQUESTS'] == 120\n"
            "assert app.config['RATE_LIMIT_WINDOW'] == 60\n"
            "assert app.config['RATE_LIMIT_INGRESS_REQUESTS'] == 3600\n"
            "assert app.config['CALCULATION_WAIT_SECONDS'] == 5.0\n"
            "assert app.extensions['fortune_calculations']._initial_value == 4\n")
        env = {key: value for key, value in os.environ.items()
               if not key.startswith(("FORTUNE_", "HERMES_SESSION_", "GUNICORN_", "PYTHONPATH"))}
        env["PYTHONPATH"] = os.pathsep.join(map(str, (folder, source / "web", source / "plugins")))
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(2048)
        port = listener.getsockname()[1]
        command = [sys.executable, "-m", "gunicorn", "--bind", f"fd://{listener.fileno()}",
                   "--workers", "1", "--threads", "6", "--timeout", "45", "--no-control-socket", "--error-logfile", "-",
                   "bench_wsgi:app"]
        clients = []
        with (folder / "server.log").open("w+") as log:
            process = subprocess.Popen(command, cwd=source, env=env, stdout=log, stderr=log,
                                       pass_fds=(listener.fileno(),), start_new_session=True)
            listener.close()
            try:
                deadline = time.monotonic() + 30
                while True:
                    probe = Client(port)
                    try:
                        if probe.request("GET", "/healthz")[0] == 200:
                            break
                    except (OSError, ValueError):
                        if process.poll() is not None or time.monotonic() > deadline:
                            log.seek(0)
                            raise RuntimeError("Gunicorn did not become ready: " + log.read())
                        time.sleep(.05)
                    finally:
                        probe.close()
                expected = []
                for profile in inputs:
                    client = Client(port)
                    clients.append(client)
                    status, session = client.request("GET", "/api/session")
                    assert status == 200, ("session", status)
                    client.headers["X-CSRF-Token"] = session["csrf"]
                    status, _ = client.request("PUT", "/api/profile", profile)
                    assert status == 200, ("profile", status)
                    status, body = client.request("GET", ROUTE)
                    assert status == 200 and body.get("ok") is True and body.get("computed") is True
                    expected.append(digest(body))
                reference_matches = reference is None or expected == reference["response_sha256"]
                repeats = [measure(clients, expected, args.rounds) for _ in range(args.repeats)]
                assert source_digest(source) == before, "Source changed during measurement"
                result = {"label": args.label, "source": str(source), "source_sha256": before,
                          "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                          "python": sys.version, "platform": platform.platform(),
                          "cpu_count": os.cpu_count(),
                          "cpu_affinity": sorted(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else None,
                          "node": subprocess.check_output(["node", "--version"], text=True).strip(),
                          "gunicorn": subprocess.check_output([sys.executable, "-m", "gunicorn", "--version"], text=True).strip(),
                          "endpoint": ROUTE, "workers": 1, "threads": 6, "calculation_slots": 4,
                          "rate_limit_requests": 120, "rate_limit_window": 60, "ingress_limit": 3600,
                          "clients": args.clients, "rounds": args.rounds, "now": NOW, "profiles": inputs,
                          "response_sha256": expected, "reference_matches": reference_matches,
                          "reference": str(args.reference) if args.reference else None,
                          "repeats": repeats,
                          "median_verified_per_second": statistics.median(r["verified_per_second"] for r in repeats),
                          "measurement": "Closed-loop, one outstanding request per client; warmed by one serial reference request per session. p95 uses nearest rank; latency includes server queue and loopback HTTP. No static assets, TLS or external network."}
                args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
                print(json.dumps({"output": str(args.output), "reference_matches": reference_matches,
                                  "median_verified_per_second": result["median_verified_per_second"],
                                  "repeats": [{k: v for k, v in r.items() if k != "samples"} for r in repeats]},
                                 ensure_ascii=False, indent=2))
                return 0 if reference_matches and all(r["failure_rate"] == 0 for r in repeats) else 1
            finally:
                for client in clients:
                    client.close()
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
