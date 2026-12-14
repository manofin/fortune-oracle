"""Run the existing command-line Chromium checks under pytest on loopback."""
from pathlib import Path
import runpy

import pytest

from check_harujido_web_reading_flow_browser import start_preview


@pytest.mark.parametrize("suite", [
    "integrated", "reading_flow", "natal_markers", "general", "compat_invite", "growth", "sharing",
])
def test_browser_regression(suite, monkeypatch, tmp_path):
    filename = "check_harujido_web_browser.py" if suite == "general" else f"check_harujido_web_{suite}_browser.py"
    script = Path(__file__).with_name(filename)
    args = [str(script), "--output", str(tmp_path)]
    if suite == "reading_flow":
        # This script starts its own preview and checks the full report.
        monkeypatch.setattr("sys.argv", args)
        runpy.run_path(str(script), run_name="__main__")
        return

    server, thread, temporary = start_preview()
    try:
        server.app.config["INTEGRATED_ENABLED"] = suite == "integrated"
        monkeypatch.setattr("sys.argv", args + ["--url", f"http://127.0.0.1:{server.server_port}"])
        runpy.run_path(str(script), run_name="__main__")
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
        temporary.cleanup()
