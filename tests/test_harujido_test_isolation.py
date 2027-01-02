"""Regression checks for the runner that protects operator state."""

# Numeric user/chat identities in this module are synthetic fixtures.
import json
import os
from pathlib import Path
import subprocess
import sys

from _harujido_paths import repo_path


def test_library_comes_from_this_checkout():
    from hermes_ext.harujido import bazi_bridge
    assert Path(bazi_bridge.__file__).resolve().is_relative_to(Path(repo_path("plugins")))


def test_runner_preserves_inherited_store_and_identity(tmp_path):
    home = tmp_path / "operator-home"
    store = home / "harujido/store.json"
    store.parent.mkdir(parents=True)
    original = json.dumps({
        "profiles": {"telegram:333333333333": {"birth_date": "2000-01-01"}},
        "daily_push": {"telegram:333333333333": {"opt_in": True, "time": "08:00"}},
        "location_settings:telegram:333333333333": {"timezone": "UTC"},
    }).encode()
    store.write_bytes(original)
    env = dict(os.environ, HERMES_HOME=str(home), HARUJIDO_STORE=str(store),
               HARUJIDO_USER="telegram:333333333333", HARUJIDO_DEEP_ANALYSIS="1")
    result = subprocess.run([
        sys.executable, repo_path("scripts/run_harujido_tests.py"),
        "plugins/tests/test_harujido_ziwei_deep_decoupling.py",
        "-k", "test_prepare_ziwei_deep_narrative_disabled",
    ], env=env, capture_output=True, text=True, timeout=90)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout
    assert store.read_bytes() == original
    assert sorted(p.relative_to(home).as_posix() for p in home.rglob("*") if p.is_file()) == [
        "harujido/store.json"
    ]


def test_runner_refuses_unrelated_test_directories():
    result = subprocess.run([
        sys.executable, repo_path("scripts/run_harujido_tests.py"), "tests/agent",
    ], capture_output=True, text=True, timeout=10)
    assert result.returncode == 2
    assert "individual Harujido test file" in result.stderr
