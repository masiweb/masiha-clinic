import pathlib
import unittest
from unittest.mock import patch
from playwright.sync_api import sync_playwright
import worker


class DocumentMediaHardeningTest(unittest.TestCase):
    def test_visible_downloads_are_deduplicated_and_count_checked(self):
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, executable_path=pw.chromium.executable_path)
            page = browser.new_page()
            page.set_content("""
              <div class="view-ehr-documents">
                <section><h3>مدارک</h3>
                  <div class="document-list">
                    <a href="https://app.boghrat.com/files/one.pdf" download>دانلود مدرک اول</a>
                    <a href="https://app.boghrat.com/files/one.pdf" download>دانلود مدرک اول تکراری</a>
                  </div>
                </section>
                <div class="ehrFilterCont"><md-checkbox><div class="_md-label"><span>مدارک</span><b>1</b></div></md-checkbox></div>
              </div>
            """)
            saved=[];marks=[]
            with (patch.object(worker,'_ehr_filter_count',return_value=1),
                  patch.object(worker,'_media_scan_done',return_value=False),
                  patch.object(worker,'require_running'),
                  patch.object(worker,'_save_visible_image_retry',side_effect=lambda _p,url,*a,**k:saved.append(url)),
                  patch.object(worker,'_mark_scan',side_effect=lambda *a:marks.append(a))):
                result=worker.scan_documents(page,7,'source','https://app.boghrat.com/clinic',pathlib.Path('/tmp'))
            self.assertEqual(result['saved'],1,result)
            self.assertEqual(saved,['https://app.boghrat.com/files/one.pdf'])
            self.assertEqual(marks[-1][7],'complete')
            browser.close()


if __name__ == '__main__':
    unittest.main()
