import base64
import pathlib
import tempfile
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright
import worker

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADUlEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC"
)


class ProfilePhotoHardeningTest(unittest.TestCase):
    def test_pipe2x_photo_does_not_require_round_css(self):
        with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
            browser = pw.chromium.launch(headless=True, executable_path=pw.chromium.executable_path)
            page = browser.new_page()
            page.set_content('<div class="mt-panel"><div class="pipe2x"><img alt="patient" style="width:80px;height:80px;border-radius:0" src="data:image/png;base64,' + base64.b64encode(PNG).decode() + '"></div></div>')
            panel = page.locator('.mt-panel')
            with patch.object(worker, '_visible_media_bytes', return_value=(PNG, 'a'*64, 'photo.png')), patch.object(worker, 'require_running'):
                result = worker._stage_profile_photo(page, panel, 'https://app.boghrat.com/profile', pathlib.Path(tmp))
            self.assertEqual(result['status'], 'ready', result)
            self.assertTrue(pathlib.Path(result['temp_path']).is_file())
            self.assertEqual(pathlib.Path(result['temp_path']).read_bytes(), PNG)
            self.assertEqual(panel.get_attribute('data-masiha-profile-photo-root'), None)
            browser.close()

    def test_alternate_avatar_wrapper_is_detected(self):
        with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
            browser = pw.chromium.launch(headless=True, executable_path=pw.chromium.executable_path)
            page = browser.new_page()
            page.set_content('<div class="mt-panel"><div class="patient-photo"><img alt="portrait" style="width:90px;height:90px" src="data:image/png;base64,' + base64.b64encode(PNG).decode() + '"></div></div>')
            with patch.object(worker, '_visible_media_bytes', return_value=(PNG, 'b'*64, 'photo.png')), patch.object(worker, 'require_running'):
                result = worker._stage_profile_photo(page, page.locator('.mt-panel'), 'https://app.boghrat.com/profile', pathlib.Path(tmp))
            self.assertEqual(result['status'], 'ready', result)
            browser.close()

    def test_lazy_profile_photo_source_is_activated(self):
        with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
            browser = pw.chromium.launch(headless=True, executable_path=pw.chromium.executable_path)
            page = browser.new_page()
            page.set_content('<div class="mt-panel"><div class="profile-photo"><img alt="portrait" style="width:90px;height:90px" data-src="data:image/png;base64,' + base64.b64encode(PNG).decode() + '"></div></div>')
            with patch.object(worker, '_visible_media_bytes', return_value=(PNG, 'c'*64, 'photo.png')), patch.object(worker, 'require_running'):
                result = worker._stage_profile_photo(page, page.locator('.mt-panel'), 'https://app.boghrat.com/profile', pathlib.Path(tmp))
            self.assertEqual(result['status'], 'ready', result)
            browser.close()

    def test_ambiguous_portraits_are_not_saved(self):
        with sync_playwright() as pw, tempfile.TemporaryDirectory() as tmp:
            browser = pw.chromium.launch(headless=True, executable_path=pw.chromium.executable_path)
            page = browser.new_page()
            data = base64.b64encode(PNG).decode()
            page.set_content('<div class="mt-panel"><div class="pipe2x"><img style="width:80px;height:80px" src="data:image/png;base64,'+data+'"><img style="width:80px;height:80px" src="data:image/png;base64,'+data+'"></div></div>')
            with patch.object(worker, 'require_running'):
                result = worker._stage_profile_photo(page, page.locator('.mt-panel'), 'https://app.boghrat.com/profile', pathlib.Path(tmp))
            self.assertEqual(result, {'status':'warning','code':'profile_photo_ambiguous'})
            browser.close()


if __name__ == '__main__':
    unittest.main()
