#!/usr/bin/env python3
"""Build a new current/ deployment tree, never change an installed release.

Uses tracked runtime files (including working-tree edits) and npm's lockfile.
Sizes are sums of regular-file bytes, before compression; shared Python/DE440s
installations can be measured read-only and added equally to each comparison.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

REPO = Path(__file__).resolve().parents[1]
NODE_DIR = Path("plugins/hermes_ext/fortune_oracle/scripts")
CHART_FONTS = tuple(Path("plugins/hermes_ext/fortune_oracle/fonts") / name for name in (
    "NotoSansCJKkr-Regular.otf", "NotoSerifCJKkr-Medium.otf"))
# iztro's Node main is lib/index.js. Neither file is a package entry or used by
# our bridges: these are the separately bundled browser build and its source map.
NODE_EXTRAS = ("iztro/dist/iztro.min.js", "iztro/dist/iztro.min.js.map")
RUNTIME_PATHS = ("web", "plugins/hermes_ext", "LICENSE", "THIRD_PARTY_NOTICES.md", "licenses")


def file_bytes(path):
    """Do not follow symlinks (e.g. a venv's shared Python and lib64 link)."""
    if path.is_symlink():
        return 0
    if path.is_file():
        return path.stat().st_size
    if not path.is_dir():
        raise ValueError(f"Not a file or directory: {path}")
    return sum(item.stat().st_size for item in path.rglob("*")
               if not item.is_symlink() and item.is_file())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def copy_runtime(source, current):
    tracked = subprocess.run(["git", "ls-files", "-z", "--", *RUNTIME_PATHS],
                             cwd=source, check=True, capture_output=True).stdout
    for name in tracked.decode().split("\0"):
        if not name:
            continue
        relative = Path(name)
        if "node_modules" in relative.parts or "__pycache__" in relative.parts:
            raise ValueError(f"Generated dependency/cache tracked in source: {name}")
        original = source / relative
        if original.is_symlink() or not original.is_file():
            raise ValueError(f"Runtime source is missing or is a symlink: {name}")
        destination = current / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(original, destination)
    if not (current / "web/wsgi.py").is_file():
        raise ValueError("Source must be a Fortune Oracle Git checkout")


def install_node(current, temporary):
    # npm receives no operator HOME, npmrc, credentials, or inherited hooks.
    home = temporary / "home"
    home.mkdir()
    npmrc = temporary / "npmrc"
    npmrc.write_text("")
    global_npmrc = temporary / "global-npmrc"
    global_npmrc.write_text("")
    env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": str(home),
           "NPM_CONFIG_USERCONFIG": str(npmrc), "NPM_CONFIG_GLOBALCONFIG": str(global_npmrc)}
    subprocess.run(["npm", "ci", "--ignore-scripts", "--omit=dev", "--no-audit", "--no-fund", "--no-update-notifier",
                    "--cache", str(temporary / "npm-cache")],
                   cwd=current / NODE_DIR, env=env, check=True, timeout=180)


def verify_node(current):
    # Check both normal CJS and ESM package imports, not only file presence.
    subprocess.run(["node", "--input-type=module", "-e", """
import { createRequire } from 'node:module';
const require = createRequire(process.cwd() + '/package.json');
for (const name of ['iztro', 'lunar-javascript', 'lunar-lite', 'lunar-typescript', 'dayjs', 'i18next',
                    '@babel/runtime/helpers/interopRequireDefault']) {
  require(name); await import(name);
}
"""], cwd=current / NODE_DIR, check=True, timeout=30)


def prune_node(current):
    modules = current / NODE_DIR / "node_modules"
    lock = json.loads((current / NODE_DIR / "package-lock.json").read_text())
    if lock["packages"]["node_modules/iztro"]["version"] != "2.5.8":
        raise ValueError("Review Node pruning for the updated iztro version")
    removed = []
    for relative in NODE_EXTRAS:
        path = modules / relative
        if path.is_symlink() or not path.is_file():
            raise ValueError(f"Expected locked Node extra is missing: {relative}")
        removed.append({"path": str(path.relative_to(current)), "bytes": file_bytes(path),
                        "sha256": digest(path)})
        path.unlink()
    return removed


def verify_web(current):
    # Exercise the deployed WSGI module and real daily/Node calculations. A
    # missing tracked runtime module must fail the build, not become a 500 later.
    code = """
from datetime import datetime, timezone
from pathlib import Path
import os, secrets, sys, tempfile
current = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(current / 'web'))
with tempfile.TemporaryDirectory(prefix='fortune-release-smoke-') as folder:
    os.environ['FORTUNE_WEB_SECRET'] = secrets.token_hex(32)
    os.environ['FORTUNE_WEB_STORE'] = str(Path(folder) / 'synthetic.sqlite3')
    import wsgi
    assert Path(wsgi.__file__).resolve() == current / 'web/wsgi.py'
    app = wsgi.app
    app.config.update(TESTING=True, COOKIE_SECURE=False,
                      NOW=datetime(2026, 10, 28, 1, tzinfo=timezone.utc))
    try:
        client = app.test_client()
        assert client.get('/').status_code == 200
        session = client.get('/api/session')
        headers = [('X-CSRF-Token', session.json['csrf'])]
        profile = {'birth_date':'1990-05-17', 'birth_time':'12:30', 'display_name':'Synthetic',
                   'timezone':'Asia/Seoul', 'gender':'male'}
        assert client.put('/api/profile', headers=headers, json=profile).status_code == 200
        for view in ('today', 'tomorrow'):
            response = client.get('/api/readings/' + view)
            assert response.status_code == 200 and response.json['computed'] is True, ('reading', view, response.status_code)
        response = client.get('/api/chart')
        assert response.status_code == 200 and response.json['computed'] is True, ('chart', response.status_code)
        assert response.json['ziwei']['status'] == 'ready'
        assert client.get('/api/kline').status_code == 200
        assert client.delete('/api/profile', headers=headers).status_code == 200
    finally:
        stop, worker = app.extensions['fortune_cleanup']
        stop.set()
        worker.join(timeout=10)
"""
    with tempfile.TemporaryDirectory(prefix="fortune-release-smoke-home-") as home:
        env = {"PATH": os.environ.get("PATH", os.defpath), "HOME": home,
               "PYTHONDONTWRITEBYTECODE": "1"}
        subprocess.run([sys.executable, "-B", "-c", code, str(current)],
                       cwd=current / "web", env=env, check=True, timeout=60)


def shared_bytes(paths):
    resolved = [path.resolve(strict=True) for path in paths]
    for index, path in enumerate(resolved):
        if any(path.is_relative_to(other) or other.is_relative_to(path)
               for other in resolved[:index]):
            raise ValueError("Shared runtime paths must not overlap")
    return sum(file_bytes(path) for path in resolved)


def build_release(source, output, revision, with_chart_fonts=False, shared_runtime=()):
    source, output = source.resolve(strict=True), output.absolute()
    shared = shared_bytes(shared_runtime)
    output.mkdir(parents=True, exist_ok=False)
    try:
        return _populate_release(source, output, revision, with_chart_fonts, shared_runtime, shared)
    except BaseException:
        # This directory was just created above; never remove an older release.
        shutil.rmtree(output)
        raise


def _populate_release(source, output, revision, with_chart_fonts, shared_runtime, shared):
    current = output / "current"
    current.mkdir()
    copy_runtime(source, current)
    (current / "DEPLOYED_COMMIT").write_text(revision.strip() + "\n")
    font_sizes = {str(path): file_bytes(current / path) for path in CHART_FONTS}
    with tempfile.TemporaryDirectory(prefix="fortune-release-build-") as folder:
        install_node(current, Path(folder))
    verify_node(current)
    before = file_bytes(current)
    node_removed = prune_node(current)
    verify_node(current)
    fonts = sum(font_sizes.values())
    plugin_size = file_bytes(current)
    web_size = plugin_size - fonts
    if not with_chart_fonts:
        for path in CHART_FONTS:
            (current / path).unlink()
    verify_web(current)
    sizes = {"baseline_current": before, "web_current": web_size,
             "with_chart_fonts_current": plugin_size}
    manifest = {
        "schema_version": 1, "revision": revision.strip(),
        "profile": "with-chart-fonts" if with_chart_fonts else "web",
        "measurement": "Sum of regular-file bytes, uncompressed. Symlinks and filesystem allocation excluded.",
        "scope": "current/ runtime source, assets, notices, DEPLOYED_COMMIT and locked Node installation. "
                 "Same source set before/after; tests, Git and development environments do not count as savings.",
        "external": "Python/Node executables, Python venv, DE440s, runtime.env, DB and logs are outside current/. "
                    "Only explicitly supplied shared-runtime paths are added below; none are changed.",
        "current_bytes": sizes, "shared_runtime_bytes": shared,
        "with_shared_runtime_bytes": {key: value + shared for key, value in sizes.items()},
        "shared_runtime_paths_supplied": len(shared_runtime),
        "removed_node_files": node_removed, "optional_chart_fonts": font_sizes,
        "files": {str(path.relative_to(current)): {"bytes": path.stat().st_size, "sha256": digest(path)}
                  for path in sorted(current.rglob("*")) if path.is_file()},
    }
    (output / "release-manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=REPO)
    parser.add_argument("--output", type=Path, required=True, help="New directory; existing paths are refused")
    parser.add_argument("--revision", required=True, help="Source identifier written to DEPLOYED_COMMIT")
    parser.add_argument("--with-chart-fonts", action="store_true", help="Also ship both server PNG chart OTF fonts")
    parser.add_argument("--shared-runtime", action="append", default=[], type=Path,
                        help="Read-only shared venv/kernel path to add equally to all totals; repeatable")
    args = parser.parse_args()
    if not args.revision.strip() or "\n" in args.revision or "\r" in args.revision:
        parser.error("revision must be a nonempty single line")
    result = build_release(args.source, args.output, args.revision, args.with_chart_fonts, args.shared_runtime)
    print(json.dumps({key: result[key] for key in ("profile", "current_bytes", "shared_runtime_bytes",
                                                 "with_shared_runtime_bytes")}, indent=2))


if __name__ == "__main__":
    main()
