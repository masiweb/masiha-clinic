"""Generate and execute the isolated Playwright CLI fixture."""
import json
from pathlib import Path
import subprocess
import tempfile
import uuid

from playwright.sync_api import sync_playwright
from timeline_v2 import TIMELINE_JS
from worker import PATIENT_CELLS_JS

with sync_playwright() as playwright:
    executable = playwright.chromium.executable_path
with tempfile.TemporaryDirectory(prefix="masiha-cli-") as directory:
    path = Path(directory)
    source = Path(__file__).with_name("browser_stress_fixture.js").read_text()
    fixture = path / "stress.js"
    fixture.write_text(source.replace("__TIMELINE_READER__", TIMELINE_JS)
                       .replace("__PATIENT_READER__", PATIENT_CELLS_JS))
    config = path / "config.json"
    config.write_text(json.dumps({"browser": {"isolated": True, "browserName": "chromium",
                                             "launchOptions": {"executablePath": executable}}}))
    base = ["playwright-cli", "-s=masiha-" + uuid.uuid4().hex[:12]]
    def run(*args, **kwargs):
        return subprocess.run(base + list(args), cwd=directory, check=True, **kwargs)
    try:
        run("open", "about:blank", "--config", str(config))
        run("run-code", "--filename", str(fixture))
    finally:
        run("close")
