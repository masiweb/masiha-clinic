"""Exercise loss of the private Chromium behind the shared controller."""
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

from playwright.sync_api import Error, sync_playwright

from browser_controller import browser_controller, connect


class BrowserControllerLifecycleTest(unittest.TestCase):
    def test_browser_loss_closes_context_and_cleans_up_without_callback_error(self):
        with sync_playwright() as playwright:
            executable = playwright.chromium.executable_path
        with tempfile.TemporaryDirectory(prefix="browser-loss-") as work:
            profile = Path(work)
            chrome = subprocess.Popen(
                [executable, "--headless", "--no-sandbox", "--disable-background-networking",
                 "--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND",
                 "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0",
                 f"--user-data-dir={profile}", "about:blank"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                until = time.monotonic() + 10
                active = profile / "DevToolsActivePort"
                while not active.exists() and chrome.poll() is None and time.monotonic() < until:
                    time.sleep(.05)
                self.assertTrue(active.exists())
                endpoint = "http://127.0.0.1:" + active.read_text().splitlines()[0]
                errors = StringIO()
                closed = []
                with redirect_stderr(errors), browser_controller(endpoint) as path:
                    with connect(path) as browser:
                        context, = browser.contexts
                        context.on("close", lambda *_: closed.append(True))
                        page = context.new_page()
                        page.set_content("<main>synthetic browser lifecycle</main>")
                        self.assertTrue(page.get_by_text("synthetic browser lifecycle").is_visible())
                        with context.expect_event("close", timeout=5000):
                            chrome.kill()
                            chrome.wait(timeout=5)
                        with self.assertRaises(Error):
                            page.title()
                self.assertEqual(closed, [True])
                self.assertEqual(errors.getvalue(), "")
                self.assertFalse(Path(path).exists())
            finally:
                if chrome.poll() is None:
                    chrome.terminate()
                    chrome.wait(timeout=5)
