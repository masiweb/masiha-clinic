"""Offline Chromium checks for the real ten-second readiness budget."""
import time
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright

import worker
from test_worker_patient_menu_ui import FIXTURE, SOURCE
from test_worker_recovery_ui import reception


class ReadinessBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        playwright = sync_playwright().start()
        cls.addClassCleanup(playwright.stop)
        cls.browser = playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        context = self.browser.new_context(offline=True)
        self.addCleanup(context.close)
        self.page = context.new_page()
        self.page.route(SOURCE, lambda route: route.fulfill(
            body=FIXTURE, content_type="text/html; charset=utf-8"))
        self.page.goto(SOURCE)

    def test_ready_reception_reuses_tab_and_dismisses_pending_confirmation(self):
        self.page.set_content('<md-select aria-label="appClinic: Synthetic">Clinic</md-select>' + FIXTURE)
        worker._guard_source_dialogs(self.page)
        self.page.evaluate("setTimeout(() => { window.confirmed = confirm('synthetic'); }, 0)")
        c = dict(source_url=SOURCE, clinic_name="Synthetic")
        with patch.object(self.page, "goto", side_effect=AssertionError("unexpected navigation")):
            self.assertIs(worker._start_reception_session(self.page.context, c), self.page)
        self.assertIs(self.page.evaluate("window.confirmed"), False)

    def test_reception_recovers_after_download_navigation(self):
        ready = SOURCE + "/ready"
        attachment = SOURCE + "/attachment"
        self.page.route(ready, lambda route: route.fulfill(
            body='<md-select aria-label="appClinic: Synthetic">Clinic</md-select>' + FIXTURE,
            content_type="text/html; charset=utf-8"))
        self.page.route(attachment, lambda route: route.fulfill(
            headers={"content-disposition": "attachment; filename=synthetic.txt"},
            body="synthetic"))
        self.page.route("https://app.boghrat.com/other", lambda route: route.fulfill(
            body="<p>Synthetic attachment viewer</p>", content_type="text/html"))
        self.page.goto("https://app.boghrat.com/other")
        self.page.evaluate("(url) => setTimeout(() => location.href = url, 250)", ready)
        self.assertTrue(worker._open_reception(self.page, dict(source_url=attachment, clinic_name="Synthetic")))
        self.assertEqual(self.page.url, ready)

    def test_closed_reception_tab_is_reported_and_skipped(self):
        context = self.page.context
        self.page.close()
        with self.assertRaises(worker.Stop) as stopped:
            worker._open_reception(self.page, dict(source_url=SOURCE, clinic_name="Synthetic"))
        self.assertEqual(stopped.exception.code, "reception_tab_closed")
        self.assertIsNot(worker._select_reception_tab(context), self.page)

    def test_row_snapshot_and_cell_whitespace_agree(self):
        reception(self.page, pages=[[1, 2]])
        row = worker.patient_rows(self.page).nth(0)
        row.locator('td').nth(1).evaluate("e => e.innerText = '  Synthetic 1\\n  '")
        snapshot = worker._page_snapshot(self.page)
        self.assertEqual(tuple(worker._row_cells(self.page, 0)[1:5]), snapshot[0])
        row.locator('td').nth(1).evaluate("e => e.innerText = 'Different synthetic person'")
        self.assertNotEqual(tuple(worker._row_cells(self.page, 0)[1:5]), snapshot[0])

    def test_fast_pagination_waits_for_new_rows(self):
        reception(self.page, pages=[[1], [2]], delay=100)
        started = time.monotonic()
        with patch.object(worker, "require_running"):
            worker.turn_page(self.page, 2)
        self.assertIn("Synthetic 2", worker._row_cells(self.page, 0))
        self.assertEqual(self.page.evaluate("visited"), [1, 2])
        self.assertLess(time.monotonic() - started, 1.5)

    def test_nine_second_timeline_does_not_accept_loading_zero(self):
        self.page.set_content("""
          <style>md-checkbox { display:block }</style>
          <div id="ehr">
            <div class="ehrFilterCont">
              <md-checkbox aria-checked="false" onclick="load(this)">
                <div class="_md-label"><span>همه</span></div></md-checkbox>
              <md-checkbox><div class="_md-label"><span>نوبت ها</span><b id="count">0</b></div></md-checkbox>
            </div>
            <div id="message">Loading…</div>
            <div class="ehr-date-card" id="card" hidden>
              <div class="ehr-date-card-dateLink">1405/09/04</div>
              <div class="content">
                <div class="ehr-appointment-block">کد نوبت: 101<br>ساعت 11:00<br>ویزیت شده</div>
              </div>
            </div>
          </div>
          <script>
            function load(control) {
              control.setAttribute('aria-checked','true');
              setTimeout(() => {
                count.innerText='1';
                card.hidden=false;
                message.remove();
              }, 9000);
            }
          </script>""")
        started = time.monotonic()
        result = worker._timeline_snapshot(self.page.locator("#ehr"), [])
        elapsed = time.monotonic() - started
        self.assertEqual([entry["code"] for entry in result["appointments"]], ["101"])
        self.assertGreaterEqual(elapsed, 9)
        self.assertLess(elapsed, 10)

    def test_popup_timeout_leaves_checkpoint_and_does_not_retry(self):
        self.page.evaluate("""() => {
            const original=selectProfile;
            window.selectProfile=row=>{
              closeMenu();
              setTimeout(()=>original(row), 12500);
            };
        }""")
        cells = worker._row_cells(self.page, 1)
        key = worker.row_identity(cells)[0]
        previous = worker.row_identity(worker._row_cells(self.page, 0))[0]

        def extract(page, config, storage, number, index, target, revisit):
            worker._read_profile_tabs(page, index, target, open_history=False, complete_menu=True)

        started = time.monotonic()
        with (
            patch.object(worker, "bridge", return_value={"ok": True, "run": {"status": "running"},
                                                         "previous_exists": True}),
            patch.object(worker, "checkpoint") as checkpoint,
            patch.object(worker, "import_record", side_effect=extract) as read,
            patch.object(worker, "_open_reception") as reopen,
            patch.object(worker, "wait_to_retry") as retry,
            self.assertRaises(worker.ReadinessTimeout) as caught,
        ):
            worker._run_record_once(self.page, {}, None, 1, 1, key, previous=previous)
        self.assertEqual((caught.exception.stage, caught.exception.number, caught.exception.index),
                         ("profile_popup", 1, 1))
        self.assertEqual(caught.exception.status, "blocked")
        elapsed = time.monotonic() - started
        self.assertGreaterEqual(elapsed, 9.9)
        self.assertLess(elapsed, 11.5)  # The wall clock includes menu interactions before the popup deadline.
        checkpoint.assert_called_once_with("checkpoint_begin", key, 1, 1, False, repair=False)
        read.assert_called_once()
        reopen.assert_not_called()
        retry.assert_not_called()
        self.assertEqual(self.page.evaluate("opened"), ["menu-b"])
        self.assertEqual(self.page.evaluate("selected"), [])

    def test_reception_closes_previous_profile_without_reload(self):
        self.page.set_content("""
          <md-select aria-label="appClinic: Synthetic">Clinic</md-select>
          <table><tbody><tr><td>1</td><td>Synthetic</td><td></td><td></td><td>09100000001</td><td><button aria-label="more_vert">More</button></td></tr></tbody></table>
          <ul><li role="button" class="active">2</li></ul>
          <div class="mt-panel" id="oldProfile">
           <div class="mt-panel-header"><span role="button" class="mt-panel-close" onclick="oldProfile.hidden=true">×</span></div>
           <button>person اطلاعات شخصی</button>
           <div class="mt-panel-body"><h3>adjust فرم پذیرش</h3></div>
          </div>
        """)
        before=worker._page_snapshot(self.page)
        with patch.object(self.page,"goto",side_effect=AssertionError("unexpected navigation")):
            self.assertTrue(worker._open_reception(self.page,{"source_url":SOURCE,"clinic_name":"Synthetic"}))
        self.assertFalse(self.page.locator("#oldProfile").is_visible())
        self.assertEqual(worker._page_snapshot(self.page),before)
        self.assertEqual(worker.page_number(self.page),2)

    def test_recovery_closes_nested_visit_and_ehr(self):
        self.page.set_content("""
          <md-select aria-label="appClinic: Synthetic">Clinic</md-select>
          <table><tbody><tr><td>1</td><td>Synthetic</td><td></td><td></td><td>09100000001</td><td><button aria-label="more_vert">More</button></td></tr></tbody></table>
          <ul><li role="button" class="active">2</li></ul>
          <div class="mt-panel" id="file">
            <header class="ehr-modal-header"><span role="button" class="mt-panel-close" onclick="file.hidden=true">×</span></header>
            <main class="view-ehr-documents" aria-owns="visit"><p>Timeline</p></main>
          </div>
          <div role="dialog" id="visit"><button onclick="visit.hidden=true">بازگشت به تایم‌لاین</button></div>
        """)
        before=worker._page_snapshot(self.page)
        with patch.object(self.page,"goto",side_effect=AssertionError("unexpected navigation")):
            self.assertTrue(worker._open_reception(self.page,{"source_url":SOURCE,"clinic_name":"Synthetic"}))
        self.assertFalse(self.page.locator("#visit").is_visible())
        self.assertFalse(self.page.locator("#file").is_visible())
        self.assertEqual(worker._page_snapshot(self.page),before)

    def test_recovery_does_not_confirm_or_close_unknown_dialog(self):
        self.page.set_content("""
          <div class="mt-panel" id="profile">
            <button>person اطلاعات شخصی</button>
            <span class="mt-panel-close" onclick="profile.hidden=true">×</span>
            <div role="alertdialog"><button aria-label="Close" onclick="this.parentElement.remove()">×</button>
             <button onclick="window.changed=true">تأیید</button></div>
          </div>
        """)
        with self.assertRaises(worker.Stop) as caught:
            worker._recover_reader_popups(self.page,worker.Readiness("recovery"))
        self.assertEqual(caught.exception.code,"recovery_popup_requires_review")
        self.assertTrue(self.page.locator("#profile").is_visible())
        self.assertTrue(self.page.locator('[role="alertdialog"]').is_visible())
        self.assertFalse(self.page.evaluate("!!window.changed"))

    def test_legacy_form_selected_body_and_heading(self):
        self.page.set_content("""
          <div class="mt-panel" id="record">
            <div class="tabBtnCont selected" id="history"><button>history سوابق ویزیت و پرداخت</button></div>
            <div class="tabBtnCont" id="admission"><button onclick="openForm()">assignment فرم پذیرش</button></div>
            <div class="mt-panel-body"><h3>سوابق ویزیت و پرداخت</h3></div>
          </div>
          <script>
          function openForm(){
            history.classList.remove('selected');admission.classList.add('selected');
            setTimeout(()=>{document.querySelector('.mt-panel-body').innerHTML='<h3>adjust فرم پذیرش</h3><div>پاسخ آزمایشی؟ بله</div><div>—</div><div>-</div>'},150);
          }
          </script>
        """.replace("id=\"history\"", "id=\"historyTab\"").replace("history.classList", "historyTab.classList"))
        status={}
        with patch.object(worker,"require_running"):
            forms,_,_,incomplete=worker._read_record_sections(self.page.locator("#record"),status=status,categories={"forms"})
        self.assertFalse(incomplete)
        self.assertIn("پاسخ آزمایشی",next(iter(forms.values())))
        self.assertEqual(list(status.values()),["complete"])

    def test_timeout_retry_preserves_exact_target(self):
        args=(self.page,{},None,2,2,"a"*64,False,False,(("Synthetic","","","09100000001"),),False,None,None)
        timeout=worker.ReadinessTimeout("profile_forms_tab",2,2)
        with (patch.object(worker,"_run_record_once",side_effect=[timeout,None]) as execute,
              patch.object(worker,"wait_to_retry") as wait,
              patch.object(worker,"require_running"),
              patch.object(worker,"_open_reception",return_value=True),
              patch.object(worker,"return_to_page"),
              patch.object(worker,"_check_snapshot") as check):
            worker.run_record(*args)
        self.assertEqual(execute.call_count,2)
        self.assertEqual(execute.call_args_list[0],execute.call_args_list[1])
        wait.assert_called_once()
        check.assert_called_once()

    def test_manual_pause_during_recovery_stops(self):
        with (patch.object(worker,"_run_record_once",side_effect=worker.ReadinessTimeout("profile_forms_tab",2,2)) as execute,
              patch.object(worker,"wait_to_retry",side_effect=worker.Stop("operator_pause","paused")),
              self.assertRaises(worker.Stop) as caught):
            worker.run_record(self.page,{},None,2,2,"a"*64)
        self.assertEqual(caught.exception.code,"operator_pause")
        execute.assert_called_once()

    def test_busy_empty_marker_is_ignored_then_confirmed(self):
        self.page.set_content("""
          <div id="record">
            <button role="tab" aria-controls="forms" onclick="load()">فرم ها</button>
            <button role="tab" aria-controls="notes" onclick="notes.hidden=false">یادداشت ها</button>
            <div role="tabpanel" id="forms" hidden aria-busy="true">موردی یافت نشد</div>
            <div role="tabpanel" id="notes" hidden>متن یادداشت آزمایشی</div>
          </div>
          <script>
            function load() {
              forms.hidden=false;
              setTimeout(() => {
                window.confirmed=true;
                forms.removeAttribute('aria-busy');
              }, 200);
            }
          </script>""")
        status = {}
        with patch.object(worker, "require_running"):
            _, sections, _, incomplete = worker._read_record_sections(
                self.page.locator("#record"), status=status, categories={"forms", "notes"})
        self.assertTrue(self.page.evaluate("confirmed"))
        self.assertEqual(status, {"profile_forms": "empty", "profile_notes": "complete"})
        self.assertEqual(sections, {"یادداشت ها": "متن یادداشت آزمایشی"})
        self.assertFalse(incomplete)


if __name__ == "__main__":
    unittest.main()
