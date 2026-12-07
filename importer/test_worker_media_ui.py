"""Synthetic DOM checks for the visible gallery and visit attachment selectors."""
import base64
import copy
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import worker
from worker import Stop, _click_visible_tab, _ehr_filter_count, _fetch_approved_media, _mark_gallery_root, close_patient_file
import timeline_v2
import source_id_worker
from playwright.sync_api import sync_playwright

PIXEL = base64.b64encode(bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000b49444154789c636000020000050001a5f645400000000049454e44ae426082")).decode()


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, executable_path=pw.chromium.executable_path)
        page = browser.new_page(viewport={"width": 1365, "height": 768})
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
            worker._media_scan_done = lambda _record_id, _scope, _expected=None: False
            worker._mark_scan = lambda *args: marked.append(args)
            gallery = worker.scan_gallery(None, 77, "test-key", "https://app.boghrat.com/clinic", pathlib.Path("/tmp"))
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


        # Current All timeline: synthetic fixture only, no production identities.
        page.set_content('''<div id="timeline">
          <div class="ehrFilterCont">
            <md-checkbox aria-checked="true"><div class="_md-label"><span>همه</span><b>3</b></div></md-checkbox>
            <md-checkbox><div class="_md-label"><span>نوبت ها</span><b>2</b></div></md-checkbox>
            <md-checkbox><div class="_md-label"><span>عکس ها</span><b>0</b></div></md-checkbox>
            <md-checkbox><div class="_md-label"><span>مدارک</span><b>2</b></div></md-checkbox>
            <md-checkbox><div class="_md-label"><span>فرم ها</span><b>1</b></div></md-checkbox>
          </div>
          <div class="ehr-date-card">
            <div class="ehr-date-card-dateLink">1405/09/04</div>
            <div class="content">
              <div class="ehr-appointment-block">
                <p>کد نوبت: 900001</p><p>09:00</p><p>ویزیت شده</p>
                <div class="ehr-records-section">
                  <div>تاریخ مدرک: 1405/09/01</div><button>دانلود</button>
                </div>
              </div>
              <div class="ehr-appointment-block"><p>کد نوبت: 900002</p><p>11:00</p><p>ویزیت شده</p></div>
              <div class="ehr-records-section">
                <div>مدارک عمومی</div><div>تاریخ مدرک: 1405/09/02</div><button>دانلود</button>
              </div>
              <div class="ehr-form-card">
                <div class="formCont hidesOnSummary"><div class="smallBtnGroup"><p>فرم آزمایشی</p></div></div>
                <p>1405/09/03</p><button ng-click="quickViewForm(sample)" aria-label="مشاهده">مشاهده</button>
              </div>
            </div>
          </div>
        </div>''')
        root = page.locator('#timeline')
        result = timeline_v2.read_structure(root)
        assert result['ready'], result['issues']
        assert [a['code'] for a in result['appointments']] == ['900001', '900002']
        first, second = result['items']
        assert (first['owner'], first['appointment_code'], first['date'], first['appointment_date']) == ('appointment','900001','1405/09/01','1405/09/04')
        assert second['owner'] == 'general' and second['appointment_code'] == '' and second['date'] == '1405/09/02'
        assert result['forms'][0]['title'] == 'فرم آزمایشی' and result['forms'][0]['date'] == '1405/09/03'
        snapshot = root.evaluate(timeline_v2.TIMELINE_JS, False)
        last = copy.deepcopy(snapshot)
        attachment = last['cards'][0]['records'][1]['attachments'][0]
        attachment['general'] = False
        attachment['explicitCodes'] = []
        assigned = timeline_v2.classify(last)
        assert assigned['ready'] and assigned['items'][1]['appointment_code'] == '900002'
        assert assigned['items'][1]['assignment_basis'] == 'last_appointment_policy'
        last['cards'][0]['appointments'][1]['time'] = '09:00'
        held = timeline_v2.classify(last)
        assert not held['ready'] and 'timeline_attachment_ownership_unconfirmed' in held['issues']
        wrong_count = copy.deepcopy(snapshot)
        wrong_count['expectedAppointments'] = 3
        assert not timeline_v2.classify(wrong_count)['ready']
        wrong_form_count = copy.deepcopy(snapshot)
        wrong_form_count['expectedForms'] = 2
        assert not timeline_v2.classify(wrong_form_count)['ready']
        empty = {'allSelected':True,'pending':False,'cards':[],'emptyConfirmed':True,
                 'expectedAppointments':0,'unresolvedPagination':False,'expectedForms':0,
                 'positiveMedia':False,'positiveFiles':False,'unclassifiedDownload':False}
        assert timeline_v2.classify(empty)['ready']
        empty['emptyConfirmed'] = False
        assert not timeline_v2.classify(empty)['ready']

        fields = worker._structured_form_fields({'rows':[
            {'label':'سؤال نمونه','answer':''},
            {'label':'توضیحات نمونه','answer':'پاسخ آزمایشی'}
        ]}, 'فرم آزمایشی','1405/09/03')
        assert fields[0]['field_value'] == '1405/09/03' and fields[0]['is_meta']
        assert fields[1]['field_value'] == '' and not fields[1]['is_meta']
        assert fields[2]['field_value'] == 'پاسخ آزمایشی'

        page.set_content('''<div class="view-ehr-documents"><div style="width:400px;height:160px"><h3>مدارک</h3><div>1405/09/04 <a href="https://app.boghrat.com/media/example.pdf" download>دانلود</a></div></div></div>''')
        doc_root=worker._document_root(page)
        assert doc_root is not None
        links=worker._visible_download_links(doc_root)
        assert len(links)==1 and links[0]['date']=='1405/09/04'
        assert links[0]['src'].endswith('example.pdf')

        # Current source ID proof must reject row shifts, duplicate IDs and a wrong panel.
        page.set_content('''<table><tbody>
          <tr ng-repeat="item in patients track by item.id" data-test-id="synthetic-a"><td><button aria-label="more_vert">menu</button></td></tr>
          <tr ng-repeat="item in patients track by item.id" data-test-id="synthetic-b"><td><button aria-label="more_vert">menu</button></td></tr>
        </tbody></table><div id="patient-panel" data-test-id="synthetic-a">profile</div>
        <script>window.angular={element:e=>({scope:()=>e.id==='patient-panel'?{patient:{id:e.dataset.testId}}:{item:{id:e.dataset.testId}}})};</script>''')
        assert source_id_worker.row_ids(worker,page) == ('synthetic-a','synthetic-b')
        proof = {'source_id':'synthetic-a','page_ids':['synthetic-a','synthetic-b']}
        source_id_worker.check_row(worker,page,0,proof)
        source_id_worker.check_panel(worker,page.locator('#patient-panel'),'synthetic-a')
        try:
            source_id_worker.check_panel(worker,page.locator('#patient-panel'),'synthetic-b')
        except Stop as exc:
            assert exc.code == 'source_id_panel_mismatch'
        else:
            raise AssertionError('mismatched profile accepted')
        page.evaluate("document.querySelector('tbody').appendChild(document.querySelector('tr'))")
        try:
            source_id_worker.check_row(worker,page,0,proof)
        except Stop as exc:
            assert exc.code == 'source_id_list_changed'
        else:
            raise AssertionError('shifted row accepted')
        page.locator('tr').last.evaluate("e=>e.dataset.testId='synthetic-b'")
        try:
            source_id_worker.row_ids(worker,page)
        except Stop as exc:
            assert exc.code == 'source_id_unconfirmed'
        else:
            raise AssertionError('duplicate source ID accepted')

        page.route("https://app.boghrat.com/synthetic-media-test", lambda route: route.fulfill(status=200, content_type="text/html", body="<html><body></body></html>"))
        page.goto("https://app.boghrat.com/synthetic-media-test")
        page.set_content(f'<div data-masiha-gallery-root="1"><img style="width:100px;height:100px" src="data:image/png;base64,{PIXEL}"></div>')
        raw=page.locator('img').evaluate('e=>e.src')
        data,identity,name=worker._visible_media_bytes(page,raw,page.url)
        assert data==base64.b64decode(PIXEL) and len(identity)==64 and name==''
        blob=page.evaluate("(encoded)=>{const a=Uint8Array.from(atob(encoded),c=>c.charCodeAt(0));const u=URL.createObjectURL(new Blob([a],{type:'image/png'}));document.querySelector('img').src=u;return u;}",PIXEL)
        page.wait_for_function("document.querySelector('img').complete")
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

        page.set_content("""<div class="mt-panel"><button onclick="this.dataset.clicked='yes'">person   اطلاعات شخصی</button><button>history سوابق ویزیت و پرداخت</button><p>اطلاعات شخصی نمونه آزمایشی</p></div>""")
        panel=page.locator('.mt-panel')
        assert 'اطلاعات شخصی' in worker._profile_tab(panel,'اطلاعات شخصی','person')
        assert panel.locator('button').first.get_attribute('data-clicked')=='yes'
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


if __name__ == "__main__":
    main()
    print("synthetic live gallery, timeline, form and source-ID DOM tests: OK")
