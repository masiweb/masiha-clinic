#!/usr/bin/env python3
"""Synthetic shared-CDP download regression; run only on a fresh isolated CI host."""
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "importer"))
from browser_controller import browser_controller, connect, claim_download_page

expected = Path("/var/lib/masiha-clinic/importer/controller-tmp")
assert Path(tempfile.gettempdir()) == expected, "Importer temporary path not shared"
with browser_controller("http://127.0.0.1:9222") as controller:
    with connect(controller) as browser:
        context = browser.new_context()
        try:
            page = context.new_page()
            claim_download_page(page)
            page.set_content('<a download="synthetic.txt" href="data:text/plain,synthetic-check">download</a>')
            with page.expect_download(timeout=10000) as event:
                page.locator("a").click()
            download = event.value
            artifact = download.path()
            assert artifact.is_relative_to(expected)
            assert artifact.read_bytes() == b"synthetic-check"
            download.delete()
        finally:
            context.close()
print("PASS: real synthetic CDP download with PrivateTmp retained")
