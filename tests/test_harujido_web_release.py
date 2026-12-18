"""Deployment preparation preserves runtime files and measures actual bytes."""
import importlib.util
import json
from pathlib import Path
import shlex
import subprocess
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/build_harujido_web_release.py"
spec = importlib.util.spec_from_file_location("harujido_web_release", SCRIPT)
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)


def test_gunicorn_accepts_the_service_worker_and_timeout_settings(monkeypatch):
    from gunicorn.app.wsgiapp import WSGIApplication
    from gunicorn.workers.gthread import ThreadWorker

    web = release.REPO / "web"
    service = (web / "deploy/harujido-web.service").read_text()
    command = shlex.split(next(line for line in service.splitlines() if line.startswith("ExecStart=")))
    assert command[1:3] == ["-m", "gunicorn"]
    monkeypatch.chdir(web)
    monkeypatch.delenv("GUNICORN_CMD_ARGS", raising=False)
    monkeypatch.setattr(sys, "argv", command[2:])
    monkeypatch.setattr(sys, "path", sys.path.copy())
    app = WSGIApplication()
    assert app.app_uri == "wsgi:app" and not app.cfg.preload_app
    assert app.cfg.worker_class is ThreadWorker
    assert (app.cfg.workers, app.cfg.threads, app.cfg.timeout) == (1, 6, 45)


def test_core_and_ephemeris_share_one_numpy_version():
    def numpy_pin(path):
        pin, = (line for line in (release.REPO / path).read_text().splitlines() if line.startswith("numpy=="))
        return pin

    assert numpy_pin("web/requirements-test.txt") == numpy_pin("plugins/hermes_ext/harujido/ephemeris-requirements.txt")


@pytest.fixture
def prepared_build(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    original = {"web/wsgi.py": b"entry point", "web/harujido_web/static/font.woff2": b"web font",
                "plugins/hermes_ext/harujido/fonts/NotoSans-OFL.txt": b"font license",
                "LICENSE": b"project notice"}
    pwa = Path("web/harujido_web/static")
    runtime_files = [pwa / "manifest.webmanifest",
                     Path("plugins/hermes_ext/harujido/natal_marker_narrative.py")]
    runtime_files.extend(pwa / "icons" / name for name in (
        "icon-192.png", "icon-512.png", "icon-maskable-512.png", "apple-touch-icon.png"))
    original.update({str(path): (release.REPO / path).read_bytes() for path in runtime_files})
    original.update({str(path): b"server chart font" * (index + 1)
                     for index, path in enumerate(release.CHART_FONTS)})
    for name, contents in original.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)

    subprocess.run(["git", "init", "--quiet"], cwd=source, check=True)
    subprocess.run(["git", "add", "--", *original], cwd=source, check=True)

    def install_node(current, _):
        node = current / release.NODE_DIR
        node.mkdir(parents=True, exist_ok=True)
        (node / "package-lock.json").write_text(json.dumps({"packages": {
            "node_modules/iztro": {"version": "2.5.8"}}}))
        for name in (*release.NODE_EXTRAS, "iztro/lib/index.js", "iztro/LICENSE", "dayjs/plugin/utc.js"):
            path = node / "node_modules" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())

    monkeypatch.setattr(release, "install_node", install_node)
    monkeypatch.setattr(release, "verify_node", lambda _: None)
    monkeypatch.setattr(release, "verify_web", lambda _: None)
    return source, original


@pytest.mark.parametrize("with_fonts", [False, True])
def test_release_profiles_preserve_files_and_share_identical_baseline(tmp_path, prepared_build, with_fonts):
    source, original = prepared_build
    shared = tmp_path / "shared-venv"
    shared.mkdir()
    (shared / "python-package.py").write_bytes(b"shared installed dependency")
    (shared / "lib64").symlink_to(shared, target_is_directory=True)
    shared_before = (shared / "python-package.py").read_bytes()
    output = tmp_path / "release"
    result = release.build_release(source, output, "synthetic-revision", with_fonts, [shared])
    current = output / "current"
    for name, contents in original.items():
        path = current / name
        if Path(name) in release.CHART_FONTS and not with_fonts:
            assert not path.exists()
        else:
            assert path.read_bytes() == contents
        assert (source / name).read_bytes() == contents
    sizes = result["current_bytes"]
    assert release.file_bytes(current) == sizes["with_chart_fonts_current" if with_fonts else "web_current"]
    assert sizes["with_chart_fonts_current"] - sizes["web_current"] == sum(result["optional_chart_fonts"].values())
    assert sizes["baseline_current"] - sizes["with_chart_fonts_current"] == sum(
        row["bytes"] for row in result["removed_node_files"])
    assert result["shared_runtime_bytes"] == len(shared_before)
    assert result["with_shared_runtime_bytes"] == {key: value + len(shared_before) for key, value in sizes.items()}
    assert (shared / "python-package.py").read_bytes() == shared_before
    assert (current / "DEPLOYED_COMMIT").read_text() == "synthetic-revision\n"
    assert json.loads((output / "release-manifest.json").read_text()) == result
    modules = current / release.NODE_DIR / "node_modules"
    assert all(not (modules / name).exists() for name in release.NODE_EXTRAS)
    for name in ("iztro/lib/index.js", "iztro/LICENSE", "dayjs/plugin/utc.js"):
        assert (modules / name).read_bytes() == name.encode()


def test_existing_output_is_refused_without_changing_it(tmp_path, prepared_build):
    source, _ = prepared_build
    output = tmp_path / "existing"
    output.mkdir()
    marker = output / "keep"
    marker.write_text("existing release")
    with pytest.raises(FileExistsError):
        release.build_release(source, output, "synthetic")
    assert list(output.iterdir()) == [marker]
    assert marker.read_text() == "existing release"


def test_overlapping_shared_inputs_cannot_inflate_the_total(tmp_path):
    package = tmp_path / "venv" / "package.py"
    package.parent.mkdir()
    package.write_text("installed")
    with pytest.raises(ValueError, match="overlap"):
        release.shared_bytes([package.parent, package])


@pytest.mark.parametrize("stage", ["install_node", "verify_node", "verify_web"])
def test_failed_build_removes_only_its_new_output(tmp_path, prepared_build, monkeypatch, stage):
    source, original = prepared_build
    output = tmp_path / "failed-release"

    def fail(*_):
        raise RuntimeError("simulated build failure")

    monkeypatch.setattr(release, stage, fail)
    with pytest.raises(RuntimeError, match="simulated build failure"):
        release.build_release(source, output, "synthetic")
    assert not output.exists()
    assert all((source / name).read_bytes() == contents for name, contents in original.items())
