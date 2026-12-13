"""Browser fixtures for the authenticated attachment click and navigation paths."""
import base64
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright

import worker
from test_worker_media_ui import PIXEL

SOURCE = "https://app.boghrat.com/clinic/secretary/reception/"
IMAGE = "https://app.boghrat.com/original.png"
DOCUMENT = "https://app.boghrat.com/original.pdf"
DOWNLOAD = "https://app.boghrat.com/download.pdf"
PDF = b"%PDF-1.4\n% synthetic original fixture\n%%EOF\n"


class AttachmentBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch(channel="chromium", args=["--host-resolver-rules=MAP * ~NOTFOUND"])
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.context = self.browser.new_context(offline=True, accept_downloads=True)
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.other_tab = self.context.new_page()
        self.context.add_cookies([{"name": "session", "value": "fixture", "url": "https://app.boghrat.com/"}])
        self.requests = []
        self.unauthenticated = []
        self.html = ""
        self.context.route("**/*", self.serve)
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = directory.name
        # Playwright's APIRequest and route.fetch bypass browser request
        # routing. Exercise real download events using only fixture responses.
        self.enterContext(patch.object(worker, "_direct_attachment", return_value=None))
        self.enterContext(patch.object(worker, "_capture_attachment_navigation",
                                        side_effect=lambda page, src, route, captured, errors: route.fallback()))
        running = patch.object(worker, "require_running")
        running.start()
        self.addCleanup(running.stop)

    def serve(self, route):
        url = route.request.url
        if url == SOURCE:
            route.fulfill(body=self.html, content_type="text/html")
            return
        if url.startswith(("chrome://", "chrome-extension://")):
            # Chromium's PDF viewer also requests its own UI resources.
            route.abort()
            return
        self.requests.append(url)
        cookie = route.request.header_value("cookie") or ""
        if url == DOCUMENT and self.requests.count(url) > 1 and "session=fixture" not in cookie:
            # Chromium can issue a second request from its internal PDF
            # renderer. The fixture only serves document bytes to the session.
            route.fulfill(status=403)
            return
        if "session=fixture" not in cookie:
            self.unauthenticated.append(url)
            route.fulfill(status=403)
            return
        if url == IMAGE:
            route.fulfill(body=base64.b64decode(PIXEL), content_type="image/png")
        elif url == DOCUMENT:
            route.fulfill(body=PDF, content_type="application/pdf")
        elif url == DOWNLOAD:
            route.fulfill(body=PDF, content_type="application/pdf",
                          headers={"Content-Disposition": 'attachment; filename="source.pdf"'})
        else:
            route.abort()

    def click(self):
        self.addCleanup(self.assertEqual, self.unauthenticated, [])

        def restore(_):
            self.restorations += 1
            self.page.goto(SOURCE)
        result = worker._timeline_file(self.page, self.page.locator("#file"), "1405/09/04",
                                       "101", SOURCE, self.directory, "1405/09/05", restore=restore)
        self.assertEqual(self.page.url, SOURCE)
        self.assertEqual(self.context.pages, [self.page, self.other_tab])
        self.assertEqual((result["date"], result["code"], result["appointment_date"]),
                         ("1405/09/04", "101", "1405/09/05"))
        return result["name"], Path(result["temp_path"]).read_bytes()

    def open(self, markup):
        self.html = markup
        self.restorations = 0
        self.page.goto(SOURCE)

    def test_direct_blob_download(self):
        self.open("""<button id=file onclick="
          let a = document.createElement('a');
          a.href = window.URL.createObjectURL(new Blob(['%PDF-1.4 fixture'], {type:'application/pdf'}));
          a.download = 'original.pdf'; a.click()">Download</button>""")
        self.assertEqual(self.click(), ("original.pdf", b"%PDF-1.4 fixture"))
        self.assertEqual(self.restorations, 0)
        self.assertEqual(self.requests, [])

    def test_beforeunload_then_same_tab_original(self):
        self.open(f"""<a id=file href="{IMAGE}">Download</a>
          <script>window.onbeforeunload = event => {{event.preventDefault(); event.returnValue='';}}</script>""")
        self.assertEqual(self.click(), ("original.png", base64.b64decode(PIXEL)))
        self.assertEqual(self.restorations, 1)
        self.assertEqual(self.requests, [IMAGE])

    def test_popup_original_pdf(self):
        self.open(f'<a id=file href="{DOCUMENT}" target="_blank">Download</a>')
        self.assertEqual(self.click(), ("original.pdf", PDF))
        self.assertEqual(self.restorations, 0)
        self.assertIn(self.requests, ([DOCUMENT], [DOCUMENT, DOCUMENT]))

    def test_popup_http_download(self):
        self.open(f'<a id=file href="{DOWNLOAD}" target="_blank">Download</a>')
        self.assertEqual(self.click(), ("source.pdf", PDF))
        self.assertEqual(self.restorations, 0)
        self.assertEqual(self.requests, [DOWNLOAD])

    def test_beforeunload_is_dismissed_outside_download(self):
        self.open(f'<a id=file href="{DOWNLOAD}">Download</a>')
        self.assertEqual(self.click(), ("source.pdf", PDF))
        self.page.evaluate("""() => {
          window.onbeforeunload = e => {e.preventDefault(); e.returnValue=''};
          setTimeout(() => location.href = '/original.png', 0);
        }""")
        self.page.wait_for_timeout(250)
        self.assertEqual(self.page.url, SOURCE)
        self.assertEqual(self.requests, [DOWNLOAD])

    def test_dirty_page_blocks_click(self):
        self.open(f"""<input id=note><a id=file href="{IMAGE}">Download</a>
          <script>window.onbeforeunload = event => {{event.preventDefault(); event.returnValue='';}}</script>""")
        self.page.locator("#note").fill("source edit")
        with self.assertRaises(worker.Stop) as error:
            self.click()
        self.assertEqual(error.exception.code, "attachment_source_edits_unconfirmed")
        self.assertEqual(self.page.locator("#note").input_value(), "source edit")
        self.assertEqual(self.requests, [])
