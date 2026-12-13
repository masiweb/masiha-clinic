"""Offline viewer regressions with real DOM and canvas and an RFB event fixture."""
from pathlib import Path
import subprocess
import unittest

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://viewer.invalid"
RFB = """
export default class extends EventTarget {
    constructor(screen, url, options) {
        super();
        this.canvas = document.createElement('canvas');
        this.canvas.width = 800;
        this.canvas.height = 600;
        screen.append(this.canvas);
        window.syntheticRfb = this;
        window.syntheticEndpoint = {url, shared: options.shared};
    }
    emit(name, detail) { this.dispatchEvent(new CustomEvent(name, {detail})); }
    paint(color) {
        const ctx = this.canvas.getContext('2d');
        ctx.fillStyle = color;
        ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);
    }
    sendCredentials(values) {
        window.syntheticSent = {
            keys: Object.keys(values).sort(),
            approved: (!('username' in values) || values.username === 'synthetic-user')
                && values.password === 'synthetic-pass'
        };
    }
    disconnect() { this.emit('disconnect', {clean: true}); }
}
"""


class ImportBrowserViewerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        playwright = cls.enterClassContext(sync_playwright())
        cls.browser = playwright.chromium.launch(executable_path=playwright.chromium.executable_path)
        cls.addClassCleanup(cls.browser.close)
        cls.markup = subprocess.check_output(
            ["php", "-r", 'require "app/import.php"; importBrowserPanel();'],
            cwd=ROOT, text=True,
        )
        cls.script = (ROOT / "public/assets/import-browser.js").read_text()

    def setUp(self):
        context = self.browser.new_context(service_workers="block")
        self.addCleanup(context.close)
        self.page = context.new_page()
        self.requests = []

        def fulfill(route):
            self.requests.append(route.request.url)
            path = route.request.url.removeprefix(ORIGIN)
            if path == "/":
                route.fulfill(body=self.markup, content_type="text/html")
            elif path == "/assets/import-browser.js?v=3":
                route.fulfill(body=self.script, content_type="application/javascript")
            elif path == "/imports/browser/core/rfb.js":
                route.fulfill(body=RFB, content_type="application/javascript")
            else:
                route.abort()

        self.page.route("**/*", fulfill)
        self.page.goto(ORIGIN)
        self.page.locator("[data-connect]").click()
        self.page.wait_for_function("Boolean(window.syntheticRfb)")
        self.assertEqual(self.page.evaluate("window.syntheticEndpoint"), {
            "url": "wss://viewer.invalid/imports/browser/socket", "shared": True,
        })
        self.form = self.page.locator("[data-vnc-credentials]")
        self.password = self.page.locator("[data-vnc-password]")
        self.username = self.page.locator("[data-vnc-username]")
        self.fullscreen = self.page.locator("[data-fullscreen]")

    def status(self, text):
        self.page.locator('[role="status"]').get_by_text(text, exact=True).wait_for()

    def test_blank_frame_never_marks_viewer_ready_and_late_paint_recovers(self):
        self.page.evaluate("syntheticRfb.paint('#000'); syntheticRfb.emit('connect')")
        self.status("اتصال برقرار شد؛ در انتظار تصویر…")
        self.assertTrue(self.fullscreen.is_disabled())
        self.status("اتصال برقرار است؛ تصویر خالی یا نامشخص است.")
        self.assertTrue(self.fullscreen.is_disabled())
        self.page.evaluate("syntheticRfb.paint('#fafafa')")
        self.status("تصویر مرورگر آماده است")
        self.assertTrue(self.fullscreen.is_enabled())
        self.page.evaluate("syntheticRfb.paint('#000')")
        self.status("اتصال برقرار است؛ تصویر خالی یا نامشخص است.")
        self.assertTrue(self.fullscreen.is_disabled())

    def test_password_challenge_submits_only_over_rfb_and_clears_form(self):
        self.page.evaluate("syntheticRfb.emit('credentialsrequired', {types: ['password']})")
        self.assertTrue(self.form.is_visible())
        self.assertTrue(self.username.is_hidden())
        self.assertEqual(self.password.get_attribute("type"), "password")
        self.assertTrue(self.password.evaluate("element => element === document.activeElement"))
        self.password.fill("synthetic-pass")
        self.form.locator("[type=submit]").click()
        self.assertEqual(self.page.evaluate("window.syntheticSent"), {
            "keys": ["password"], "approved": True,
        })
        self.assertTrue(self.form.is_hidden())
        self.assertEqual(self.password.input_value(), "")
        self.assertTrue(all("synthetic-pass" not in url for url in self.requests))
        self.assertEqual(self.page.evaluate("localStorage.length + sessionStorage.length"), 0)

    def test_user_and_password_challenge_and_failed_authentication(self):
        self.page.evaluate("syntheticRfb.emit('credentialsrequired', {types: ['username', 'password']})")
        self.username.fill("synthetic-user")
        self.password.fill("synthetic-pass")
        self.form.locator("[type=submit]").click()
        self.assertEqual(self.page.evaluate("window.syntheticSent"), {
            "keys": ["password", "username"], "approved": True,
        })
        self.page.evaluate("syntheticRfb.emit('securityfailure', {reason: 'private-synthetic-reason'})")
        self.status("احراز هویت VNC ناموفق بود.")
        self.assertNotIn("private-synthetic-reason", self.page.locator("body").inner_text())
        self.assertEqual(self.password.input_value(), "")
        self.assertEqual(self.username.input_value(), "")

    def test_cancel_clears_unsubmitted_credentials_and_target_request_is_rejected(self):
        self.page.evaluate("window.oldRfb = syntheticRfb; syntheticRfb.emit('credentialsrequired', {types: ['password']})")
        self.password.fill("synthetic-pass")
        self.form.locator("[data-vnc-cancel]").click()
        self.status("ورود به VNC لغو شد.")
        self.assertEqual(self.password.input_value(), "")
        self.page.locator("[data-connect]").click()
        self.page.wait_for_function("oldRfb !== syntheticRfb")
        self.page.evaluate("oldRfb.emit('credentialsrequired', {types: ['password']})")
        self.assertTrue(self.form.is_hidden())
        self.page.evaluate("syntheticRfb.emit('credentialsrequired', {types: ['password', 'target']})")
        self.status("روش احراز هویت VNC پشتیبانی نمی‌شود.")
        self.assertTrue(self.form.is_hidden())
        self.assertFalse(self.page.evaluate("Boolean(window.syntheticSent)"))
