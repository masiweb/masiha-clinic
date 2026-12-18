"""Synthetic DOM checks for the visible gallery and visit attachment selectors."""
import base64
import pathlib
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import worker
import source_id_worker
from worker import Stop, _click_visible_tab, _ehr_filter_count, _fetch_approved_media, _mark_gallery_root, close_patient_file
from timeline_v2 import TIMELINE_JS, classify

from playwright.sync_api import sync_playwright

PIXEL = base64.b64encode(bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000b49444154789c636000020000050001a5f645400000000049454e44ae426082")).decode()


def run_media_checks():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=pw.chromium.executable_path)
        page = browser.new_page(viewport={"width": 1365, "height": 768})
        page.route("**/*", lambda route: route.abort())
        tiles = "".join(
            f'<div class="tile"><img src="data:image/png;base64,{PIXEL}"><span>1405/09/{(i % 28) + 1:02d}</span></div>'
            for i in range(28)
        )
        page.set_content(f'''<div style="display:flex;width:1000px;height:600px">
          <div style="width:700px;height:500px"><img style="width:600px;height:400px" src="data:image/png;base64,{PIXEL}"></div>
          <div class="gallery" style="width:240px;height:300px;overflow:auto;border:1px solid">
            <div class="heading"><button>عکس‌ها</button><span>28</span></div>
            <div>{tiles}</div>
          </div>
        </div>''')
        meta, images, root = _mark_gallery_root(page)
        assert meta["expected"] == 28, meta
        assert len(images) == 28, len(images)
        assert root.count() == 1
        assert images[0]["date"] == "1405/09/01", images[0]

        # New EHR layout: photo blobs live in .imgCont, while AI icons are
        # separate card images and must never enter the gallery scan.
        page.set_content(f"""
          <div class="view-ehr-documents" style="width:1200px;height:400px;overflow:auto">
            <div class="ehrFilterCont">
              <md-checkbox style="display:block;width:180px;height:26px">
                <div class="_md-label"><span>عکس ها</span><b>2</b></div>
              </md-checkbox>
            </div>
            <ul class="patientImages">
              <li class="ehr-document-card">
                <div class="imgCont"><img class="absCenter" style="width:320px;height:180px" src="data:image/png;base64,{PIXEL}"></div>
                <div class="medicalDescribeBtnCont" role="button"><img class="no-viewer" src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1 1'%3E%3C/svg%3E"></div>
                <span>1405/09/01</span>
              </li>
              <li class="ehr-document-card">
                <div class="imgCont"><img class="absCenter" style="width:320px;height:180px" src="data:image/png;base64,{PIXEL}"></div>
                <div class="medicalDescribeBtnCont" role="button"><img class="no-viewer" src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 1 1'%3E%3C/svg%3E"></div>
                <span>1405/09/02</span>
              </li>
            </ul>
          </div>
        """)
        modern_meta, modern_images, modern_root = _mark_gallery_root(page, 2)
        assert modern_meta["layout"] == "ehr-document-card", modern_meta
        assert modern_meta["expected"] == 2 and len(modern_images) == 2
        assert [x["index"] for x in modern_images] == [0, 2], modern_images
        assert modern_root.count() == 1

        # Exercise the complete scanner against the redesigned DOM without
        # touching the bridge, archive, or patient database.
        saved_urls = []
        scan_marks = []
        with (
            patch.object(worker, "_ehr_filter_count", return_value=2),
            patch.object(worker, "_media_scan_done", return_value=False),
            patch.object(worker, "require_running"),
            patch.object(worker, "_save_visible_image", side_effect=lambda _page, url, *_a, **_k: saved_urls.append(url)),
            patch.object(worker, "_mark_scan", side_effect=lambda *args: scan_marks.append(args)),
        ):
            scanned = worker.scan_gallery(page, 77, "synthetic-source", "https://app.boghrat.com/clinic", pathlib.Path("/tmp"))
        assert scanned["saved"] == 2 and scanned["expected"] == 2, scanned
        assert len(saved_urls) == 2 and all(url.startswith("data:image/png;base64,") for url in saved_urls)
        assert len(scan_marks) == 1 and scan_marks[0][7] == "complete", scan_marks

        page.set_content('''
          <div class="ehrFilterCont">
            <md-checkbox style="display:block;width:180px;height:26px">
              <div class="_md-label"><span>عکس ها</span><b>۰</b></div>
            </md-checkbox>
            <md-checkbox style="display:block;width:180px;height:26px">
              <div class="_md-label"><span>مدارک</span><b>0</b></div>
            </md-checkbox>
            <md-checkbox style="display:block;width:180px;height:26px">
              <div class="_md-label"><span>فرم ها</span><b>۲</b></div>
            </md-checkbox>
          </div>
        ''')
        assert _ehr_filter_count(page, "عکس ها") == 0
        assert _ehr_filter_count(page, "مدارک") == 0
        assert _ehr_filter_count(page, "فرم ها") == 2
        assert _ehr_filter_count(page, "دارو ها") is None

        original_count = worker._ehr_filter_count
        original_done = worker._media_scan_done
        original_mark = worker._mark_scan
        marked = []
        try:
            worker._ehr_filter_count = lambda _page, _label: 0
            worker._media_scan_done = lambda _record_id, _scope, _expected: False
            worker._mark_scan = lambda *args: marked.append(args)
            with tempfile.TemporaryDirectory() as storage:
                gallery = worker.scan_gallery(None, 77, "test-key", "https://app.boghrat.com/clinic", pathlib.Path(storage))
            documents = worker.scan_documents(None, 77)
            assert gallery["empty"] is True and documents["empty"] is True
            assert [x[1] for x in marked] == ["gallery", "documents"]
            assert all(x[4:7] == (0, 0, 0) for x in marked)
        finally:
            worker._ehr_filter_count = original_count
            worker._media_scan_done = original_done
            worker._mark_scan = original_mark

        page.set_content('''
          <div class="ehrFilterCont">
            <md-checkbox aria-checked="false" style="display:block;width:180px;height:26px" onclick="this.setAttribute('aria-checked','true');this.dataset.clicks=String(Number(this.dataset.clicks||0)+1)">
              <div class="_md-label"><span>نوبت ها</span><b>۱</b></div>
            </md-checkbox>
          </div>
        ''')
        _click_visible_tab(page, r'نوبت[\s‌]*ها', 'visits_tab_missing')
        assert page.locator('.ehrFilterCont md-checkbox').get_attribute('aria-checked') == 'true'
        _click_visible_tab(page, r'نوبت[\s‌]*ها', 'visits_tab_missing')
        assert page.locator('.ehrFilterCont md-checkbox').get_attribute('data-clicks') == '1'

        page.set_content('''
          <div class="view-ehr-documents">
            <div class="mt-panel-header ehr-modal-header">
              <span class="mt-panel-close" onclick="this.closest('.view-ehr-documents').remove()">close</span>
            </div>
          </div>
        ''')
        close_patient_file(page)
        assert page.locator(".view-ehr-documents").count() == 0

        page.set_content('''<div class="view-ehr-documents"><div style="width:400px;height:160px"><h3>مدارک</h3><div>1405/09/04 <a href="https://app.boghrat.com/media/example.pdf" download>دانلود</a></div></div></div>''')
        doc_root=worker._document_root(page)
        assert doc_root is not None
        links=worker._visible_download_links(doc_root)
        assert len(links)==1 and links[0]['date']=='1405/09/04'
        assert links[0]['src'].endswith('example.pdf')

        page.set_content("""
          <div class="ehrFilterCont">
            <md-checkbox aria-checked="true"><div class="_md-label"><span>همه</span></div></md-checkbox>
            <md-checkbox><div class="_md-label"><span>نوبت ها</span><b>۱</b></div></md-checkbox>
          </div>
          <div class="ehr-date-card">
            <div class="ehr-date-card-dateLink">۱۴۰۵/۰۹/۰۴</div>
            <div class="content">
              <div class="ehr-appointment-block">
                <p>کد نوبت: 101</p><p>11:00 تا 11:30</p>
                <div class="ehr-records-section"><button>دانلود</button></div>
              </div>
            </div>
          </div>
        """)
        root = page.locator("body")
        timeline = classify(root.evaluate(TIMELINE_JS, True))
        assert timeline["ready"], timeline
        assert timeline["appointments"][0]["end"] == "11:30"
        assert timeline["items"][0]["appointment_code"] == "101"
        assert timeline["items"][0]["assignment_basis"] == "explicit"
        assert root.locator('[data-masiha-timeline-file="0-0-0"]').count() == 1

        page.route("https://app.boghrat.com/synthetic-media-test", lambda route: route.fulfill(status=200, content_type="text/html", body="<html><body></body></html>"))
        page.goto("https://app.boghrat.com/synthetic-media-test")
        page.set_content(f'<div data-masiha-gallery-root="1"><img style="width:100px;height:100px" src="data:image/png;base64,{PIXEL}"></div>')
        raw=page.locator('img').evaluate('e=>e.src')
        data,identity,name=worker._visible_media_bytes(page,raw,page.url)
        assert data==base64.b64decode(PIXEL) and len(identity)==64 and name==''
        blob=page.evaluate("(encoded)=>{const a=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));const u=URL.createObjectURL(new Blob([a],{type:'image/png'}));document.querySelector('img').src=u;return u;}",PIXEL)
        page.wait_for_function("document.querySelector('img').complete")
        # A clickable card can still expose the original as a loaded Boghrat
        # blob; use the verified image instead of requiring a second viewer.
        page.locator('img').evaluate("e=>e.parentElement.setAttribute('ng-click','openImage()')")
        assert worker._gallery_original(page,page.locator('img'),blob)==blob
        assert worker._visible_media_bytes(page,blob,page.url)[0]==data
        try:
            worker._visible_media_bytes(page,raw,page.url)
        except Stop as exc:
            assert exc.code=='media_not_visible'
        else:
            raise AssertionError('unexposed media accepted')
        png_url="https://app.boghrat.com/synthetic-photo.png"
        page.route(png_url,lambda route:route.fulfill(status=200,content_type="image/png",body=base64.b64decode(PIXEL)))
        worker._begin_image_capture(page,page.url)
        page.set_content(f'<div data-masiha-gallery-root="1"><img style="width:100px;height:100px" src="{png_url}"></div>')
        page.wait_for_function("document.querySelector('img').complete && document.querySelector('img').naturalWidth>0")
        assert worker._loaded_visible_image_bytes(page,png_url)==base64.b64decode(PIXEL)
        # A non-clickable thumbnail is itself the original Save image as… URL.
        page.locator('img').evaluate("e=>e.id='thumbnail'")
        assert worker._gallery_original(page,page.locator('#thumbnail'),png_url)==png_url
        original_fetch=worker._fetch_approved_media
        def unexpected_fetch(*args):
            raise AssertionError("loaded original image must not be downloaded again")
        worker._fetch_approved_media=unexpected_fetch
        try:
            assert worker._visible_media_bytes(page,png_url,page.url)[0]==base64.b64decode(PIXEL)
        finally:
            worker._fetch_approved_media=original_fetch
        page.locator("img").evaluate("e=>e.style.display='none'")
        assert worker._loaded_visible_image_bytes(page,png_url) is None
        worker._end_image_capture(page)
        assert page not in worker._IMAGE_CAPTURE
        page.unroute(png_url)
        page.unroute("https://app.boghrat.com/synthetic-media-test")

        with (patch.object(worker,'scan_gallery',return_value={'partial':False,'saved':1,'expected':1}) as gallery,
              patch.object(worker,'scan_documents',return_value={'partial':False,'saved':0,'expected':0}) as documents):
            scanned=worker.scan_patient_media(page,77,'source-key','https://app.boghrat.com/clinic',pathlib.Path('/tmp'))
            assert scanned['gallery']['saved']==1
            gallery.assert_called_once()
            documents.assert_called_once()
        with (patch.object(worker,'scan_gallery',return_value={'partial':True,'saved':4,'expected':5,'found':4,'error':'gallery_count_mismatch'}),
              patch.object(worker,'scan_documents',return_value={'partial':True,'saved':0,'expected':1,'found':0,'error':'documents_link_count_mismatch'}) as documents):
            try:
                worker.scan_patient_media(page,77,'source-key','https://app.boghrat.com/clinic',pathlib.Path('/tmp'))
            except Stop as exc:
                assert exc.code=='gallery_scan_incomplete'
                assert exc.detail['stage']=='media_scan'
                assert {x['scope'] for x in exc.detail['scopes']}=={'gallery','documents'}
            else:
                raise AssertionError('partial media scan was accepted')
            documents.assert_called_once()

        # A gallery panel discovery failure is isolated to that scope;
        # documents must still be attempted and the chart remains incomplete.
        with (patch.object(worker,'scan_gallery',side_effect=Stop('gallery_panel_not_found','blocked')),
              patch.object(worker,'scan_documents',return_value={'partial':False,'saved':1,'expected':1}) as documents):
            try:
                worker.scan_patient_media(page,77,'source-key','https://app.boghrat.com/clinic',pathlib.Path('/tmp'))
            except Stop as exc:
                assert exc.code=='gallery_scan_incomplete'
                assert exc.detail['scopes'][0]['scope']=='gallery'
            else:
                raise AssertionError('missing gallery panel was accepted')
            documents.assert_called_once()

        # A count mismatch must not discard images that were actually found.
        page.set_content(f'''
          <div class="view-ehr-documents" style="width:1200px;height:400px;overflow:auto">
            <div class="ehrFilterCont"><md-checkbox style="display:block;width:180px;height:26px">
              <div class="_md-label"><span>عکس ها</span><b>2</b></div>
            </md-checkbox></div>
            <ul class="patientImages"><li class="ehr-document-card">
              <div class="imgCont"><img class="absCenter" style="width:320px;height:180px" src="data:image/png;base64,{PIXEL}"></div>
            </li></ul>
          </div>
        ''')
        partial_saved=[];partial_marks=[]
        with (patch.object(worker,'_ehr_filter_count',return_value=2),
              patch.object(worker,'_media_scan_done',return_value=False),
              patch.object(worker,'require_running'),
              patch.object(worker,'_save_visible_image_retry',side_effect=lambda _page,url,*a,**k:partial_saved.append(url)),
              patch.object(worker,'_mark_scan',side_effect=lambda *a:partial_marks.append(a))):
            partial=worker.scan_gallery(page,78,'synthetic-source','https://app.boghrat.com/clinic',pathlib.Path('/tmp'))
        assert partial['partial'] is True and partial['saved']==1
        assert partial['expected']==2 and partial['found']==1
        assert len(partial_saved)==1 and partial_marks[-1][7]=='partial'

        # Image/document extraction failures are retried per chart, whereas
        # storage, authentication and identity failures remain fatal.
        assert source_id_worker.is_local_media_retry(Stop('gallery_scan_incomplete','blocked'))
        assert source_id_worker.is_local_media_retry(Stop('documents_scan_incomplete','blocked'))
        for code in ('local_storage_error','media_archive_write_failed','operator_pause',
                     'session_expired','source_id_list_changed','source_id_unconfirmed'):
            assert not source_id_worker.is_local_media_retry(Stop(code,'blocked')),code

        page.set_content("""<div class="mt-panel"><button onclick="this.dataset.clicked='yes'">person   اطلاعات شخصی</button><button>history سوابق ویزیت و پرداخت</button><p>اطلاعات شخصی نمونه آزمایشی</p></div>""")
        panel=page.locator('.mt-panel')
        assert 'اطلاعات شخصی' in worker._profile_tab(panel,'اطلاعات شخصی','person')
        assert panel.locator('button').first.get_attribute('data-clicked')=='yes'

        # Boghrat marks an active tab on its parent container, not on the
        # nested button's aria-selected/aria-pressed attributes.
        page.set_content("""<div class="mt-panel">
          <div class="tabBtnCont selected"><button onclick="this.dataset.clicked='yes'">person اطلاعات شخصی</button></div>
          <div class="mt-panel-inside"><h3>اطلاعات شخصی</h3><p>محتوای نمونه</p></div>
        </div>""")
        panel=page.locator('.mt-panel')
        assert 'اطلاعات شخصی' in worker._profile_tab(panel,'اطلاعات شخصی','person')
        assert panel.locator('button').first.get_attribute('data-clicked') is None

        # A missing form close control remains a safe hold with a non-PII reason.
        page.set_content("""<div class="raven-sidebar show" style="display:block">
          <div class="raven-sidebarContent"><form-fill><h3>فرم مشاهده‌ای تست</h3></form-fill></div>
        </div>""")
        try:
            worker._close_timeline_form(page,worker.Readiness('timeline_form_close'))
        except Stop as exc:
            assert exc.code=='timeline_form_close_unconfirmed'
            assert exc.detail=={'stage':'record_recovery','reason':'close_control_count',
                                'visible_close_count':0,'all_close_count':0,'visible_form_count':1}
        else:
            raise AssertionError('missing close control was not held')

        assert worker._profile_identity(['1','sample','a','b','c','x'])==worker._profile_identity(['2','sample','a','b','c','x'])
        assert worker._profile_identity(['1','sample','a','b','c','x'])!=worker._profile_identity(['1','other','a','b','c','x'])
        page.set_content('<div class="mt-panel"><button>اطلاعات شخصی</button><button>اطلاعات شخصی</button></div>')
        try:
            worker._profile_tab(page.locator('.mt-panel'),'اطلاعات شخصی','person')
        except Stop as exc:
            assert exc.code=='profile_tab_ambiguous'
        else:
            raise AssertionError('ambiguous profile tab accepted')

        class Response:
            def __init__(self, status, url, headers=None):
                self.status = status
                self.url = url
                self.headers = headers or {}
                self.ok = 200 <= status < 300

        class Request:
            def __init__(self, responses):
                self.responses = iter(responses)
                self.calls = []
            def get(self, url, **kwargs):
                self.calls.append((url, kwargs))
                return next(self.responses)

        class Context:
            def __init__(self, responses):
                self.request = Request(responses)

        class FakePage:
            def __init__(self, responses):
                self.context = Context(responses)

        good = FakePage([
            Response(302, 'https://app.boghrat.com/media/1', {'location': 'https://bucket.s3.amazonaws.com/image.jpg?sig=ok'}),
            Response(200, 'https://bucket.s3.amazonaws.com/image.jpg?sig=ok')
        ])
        response = _fetch_approved_media(good, 'https://app.boghrat.com/media/1', 'https://app.boghrat.com/clinic')
        assert response.status == 200 and len(good.context.request.calls) == 2
        assert all(call[1].get('max_redirects') == 0 for call in good.context.request.calls)

        bad = FakePage([
            Response(302, 'https://app.boghrat.com/media/1', {'location': 'http://127.0.0.1/admin'})
        ])
        try:
            _fetch_approved_media(bad, 'https://app.boghrat.com/media/1', 'https://app.boghrat.com/clinic')
        except Stop as exc:
            assert 'redirect' in exc.code
        else:
            raise AssertionError('unapproved redirect was followed')
        browser.close()


class WorkerMediaUITest(unittest.TestCase):
    def test_synthetic_media_ui(self):
        with patch.object(worker, "bridge", side_effect=AssertionError("Bridge call in offline test")):
            run_media_checks()


if __name__ == "__main__":
    unittest.main()
