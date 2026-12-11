"""Reuse executable code, never a person's chart; compare the original CLI."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from unittest.mock import patch

import pytest

from hermes_ext.fortune_oracle import bazi_bridge as bridge, bazi_runtime as runtime


@pytest.fixture
def pool():
    value = runtime._Pool(capacity=2, idle_seconds=2)
    try:
        yield value
    finally:
        value.close()


def call(pool, script, raw='{"value":1}', timeout=2, limit=8192, env=None):
    return pool.run([sys.executable, str(script)], raw, str(script.parent),
                    env or {"PATH": os.environ.get("PATH", "/usr/bin")}, timeout, limit)


def write_echo(path, prefix=""):
    path.write_text(prefix + "\nimport json,sys,os\n"
                    "for line in sys.stdin:\n"
                    " value=json.loads(line)\n"
                    " print(json.dumps({'ok':True,'value':value,'pid':os.getpid()}),flush=True)\n")


def wait_until(predicate):
    deadline = time.monotonic() + 3
    while not predicate():
        assert time.monotonic() < deadline
        time.sleep(.005)


def test_scope_resets_on_exception_and_keeps_original_default():
    assert not runtime.enabled()
    with pytest.raises(RuntimeError):
        with runtime.reuse_runtime():
            assert runtime.enabled()
            raise RuntimeError()
    assert not runtime.enabled()
    with patch.object(bridge.subprocess, "run", side_effect=subprocess.TimeoutExpired("node", 5)) as cli:
        assert bridge.calculate_bazi(bridge.BaziInput("1990-01-01", "12:00")).error_code == "TIMEOUT"
    assert cli.call_count == 1


@pytest.mark.skipif(not bridge.bridge_available(), reason="Node unavailable")
def test_real_cli_and_runtime_all_fields_match_with_different_profiles(pool, monkeypatch):
    monkeypatch.setattr(runtime, "_pool", pool)
    profiles = [
        {"birth_date":"1992-08-14","birth_time":"10:30","timezone":"Asia/Seoul","gender":"male"},
        {"birth_date":"2000-01-01","birth_time":"12:00","timezone":"UTC","gender":"female"},
        {"birth_date":"1990-05-17","unknown_time":True,"timezone":"Asia/Seoul"},
        {"birth_date":"2024-02-04","unknown_time":True,"timezone":"America/New_York"},
        {"birth_date":"2018-11-04","unknown_time":True,"timezone":"America/Sao_Paulo"},
        {"birth_date":"1990-05-15","birth_time":"23:30","timezone":"Asia/Seoul","gender":"female",
         "use_true_solar_time":True,"solar_longitude":126.98},
        {"birth_date":"2024-03-05","birth_time":"10:00","birth_time_precision":"shichen",
         "timezone":"Asia/Seoul","gender":"male"},
        {"birth_date":"2024-11-03","birth_time":"01:30","timezone":"America/New_York","gender":"male"},
    ]
    for flag in ("", "1"):
        monkeypatch.setenv("FORTUNE_BAZI_SOLAR_TERM_MONTH", flag)
        for profile in profiles:
            expected = bridge.calculate_bazi_from_profile(profile, reference_date="2026-12-11")
            with runtime.reuse_runtime():
                actual = bridge.calculate_bazi_from_profile(profile, reference_date="2026-12-11")
            assert asdict(actual) == asdict(expected)


def test_concurrent_distinct_inputs_are_isolated_and_pool_is_bounded(tmp_path, pool):
    script = tmp_path / "echo.py"
    write_echo(script)
    values = [{"value":i,"synthetic_profile":f"fiction-{i}"} for i in range(36)]
    def run(value):
        return json.loads(call(pool, script, json.dumps(value)).stdout)
    with ThreadPoolExecutor(max_workers=12) as executor:
        responses = list(executor.map(run, values))
    assert [row["value"] for row in responses] == values
    assert len({row["pid"] for row in responses}) <= 2
    assert len(pool.workers) <= 2
    for worker in pool.workers:
        assert set(vars(worker)) == {"key", "idle_since", "stop_lock", "process"}
        assert "fiction-" not in repr(worker.key)


def test_timeout_kills_reaps_and_next_call_restarts(tmp_path, pool):
    script = tmp_path / "slow.py"
    pid_file = tmp_path / "synthetic.pid"
    script.write_text("import os,time\n" + f"open({str(pid_file)!r},'w').write(str(os.getpid()))\n" + "time.sleep(30)\n")
    with pytest.raises(subprocess.TimeoutExpired):
        call(pool, script, timeout=.15)
    pid = int(pid_file.read_text())
    assert not Path(f"/proc/{pid}").exists()
    with pytest.raises(ChildProcessError):
        os.waitpid(pid, os.WNOHANG)
    assert not pool.workers
    write_echo(script)
    assert json.loads(call(pool, script).stdout)["value"] == {"value":1}


def test_queue_wait_has_its_own_deadline_and_does_not_kill_another_request(tmp_path):
    script = tmp_path / "slow_echo.py"
    script.write_text("import json,sys,time,os\nfor line in sys.stdin:\n time.sleep(.2)\n print(json.dumps({'ok':True,'pid':os.getpid()}),flush=True)\n")
    pool = runtime._Pool(capacity=1, idle_seconds=2)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            first = executor.submit(call, pool, script)
            wait_until(lambda: bool(pool.workers))
            start = time.monotonic()
            with pytest.raises(subprocess.TimeoutExpired):
                call(pool, script, timeout=.04)
            assert time.monotonic() - start < .15
            response = json.loads(first.result().stdout)
        assert json.loads(call(pool, script).stdout)["pid"] == response["pid"]
    finally:
        pool.close()


@pytest.mark.parametrize("output", ["not json", "x" * 9000])
def test_malformed_or_oversize_output_evicts_child_and_preserves_response(tmp_path, pool, output):
    script = tmp_path / "broken.py"
    script.write_text("import sys\nfor line in sys.stdin:\n print(" + repr(output) + ",flush=True)\n")
    response = call(pool, script)
    assert response.stdout.startswith(output[:20])
    assert not pool.workers
    write_echo(script)
    assert json.loads(call(pool, script).stdout)["ok"]


def test_child_exit_evicts_and_retry_is_not_cached(tmp_path, pool):
    script = tmp_path / "exit.py"
    script.write_text("import os\nos._exit(1)\n")
    with pytest.raises(OSError):
        call(pool, script)
    assert not pool.workers
    write_echo(script)
    assert json.loads(call(pool, script).stdout)["ok"]


def test_script_or_safe_environment_change_restarts_child(tmp_path, pool):
    script = tmp_path / "echo.py"
    write_echo(script)
    one = json.loads(call(pool, script).stdout)["pid"]
    two = json.loads(call(pool, script).stdout)["pid"]
    assert one == two
    write_echo(script, "# replacement provider")
    three = json.loads(call(pool, script).stdout)["pid"]
    assert three != one and not Path(f"/proc/{one}").exists()
    four = json.loads(call(pool, script, env={"PATH":"/usr/bin","FORTUNE_BAZI_SOLAR_TERM_MONTH":"1"}).stdout)["pid"]
    assert four != three and not Path(f"/proc/{three}").exists()


def test_idle_and_explicit_close_release_and_reap_resources(tmp_path):
    script = tmp_path / "echo.py"
    write_echo(script)
    pool = runtime._Pool(capacity=1, idle_seconds=.05)
    try:
        pid = json.loads(call(pool, script).stdout)["pid"]
        wait_until(lambda: not Path(f"/proc/{pid}").exists())
        assert not pool.workers
        new_pid = json.loads(call(pool, script).stdout)["pid"]
        assert new_pid != pid
    finally:
        pool.close()
    assert not Path(f"/proc/{new_pid}").exists()


def test_shutdown_aborts_active_child_and_wakes_queued_call(tmp_path):
    script = tmp_path / "blocked.py"
    script.write_text("import time\ntime.sleep(30)\n")
    pool = runtime._Pool(capacity=1)
    with ThreadPoolExecutor(max_workers=2) as executor:
        active = executor.submit(call, pool, script)
        wait_until(lambda: bool(pool.workers))
        pid = next(iter(pool.workers)).process.pid
        queued = executor.submit(call, pool, script)
        pool.close()
        for response in (active, queued):
            with pytest.raises(OSError):
                response.result(timeout=1)
    assert not Path(f"/proc/{pid}").exists()
    assert not pool.workers


def test_non_posix_and_oversize_inputs_retain_one_shot_cli(monkeypatch):
    command = ["node", "provider.mjs"]
    for supported, value in ((False, "{}"), (True, "x" * 4097)):
        monkeypatch.setattr(runtime, "_SUPPORTS_PIPES", supported)
        with patch.object(runtime.subprocess, "run", return_value="original") as cli:
            assert runtime.run(command, input=value, cwd=".", env={"PATH":"/usr/bin"}, timeout=5, limit=8192) == "original"
        assert cli.call_args.kwargs == {"input":value,"capture_output":True,"text":True,
                                       "timeout":5,"cwd":".","env":{"PATH":"/usr/bin"}}


@pytest.mark.skipif(not bridge.bridge_available() or not hasattr(os, "fork"), reason="Node/POSIX required")
def test_forked_worker_uses_fresh_pipes_and_parent_still_works(tmp_path):
    script = tmp_path / "fork_check.py"
    script.write_text('''import os,json
from hermes_ext.fortune_oracle import bazi_bridge as b,bazi_runtime as r
def calculate():
 with r.reuse_runtime():
  assert b.calculate_bazi_from_profile({'birth_date':'1990-05-17','birth_time':'12:30'}).ok
 return next(iter(r._pool.workers)).process.pid
parent=calculate()
child=os.fork()
if child == 0:
 assert not r._pool.workers
 own=calculate()
 assert own != parent
 r._pool.close()
 os._exit(0)
assert os.waitpid(child,0)[1] == 0
assert calculate() == parent
print(parent)
''')
    env = {"PATH":os.environ.get("PATH", "/usr/bin"), "PYTHONPATH":str(Path(__file__).resolve().parents[1]),
           "PYTHONDONTWRITEBYTECODE":"1"}
    response = subprocess.run([sys.executable, "-B", str(script)], env=env, capture_output=True, text=True, timeout=10)
    assert response.returncode == 0, response.stderr
    pid = int(response.stdout.strip())
    assert not Path(f"/proc/{pid}").exists()  # atexit cleanup also reaps the parent runtime.
