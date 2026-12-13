"""Start the candidate's record engine against a sealed synthetic browser and bridge."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from playwright.sync_api import sync_playwright
from parser import row_identity
import worker

URL = "https://app.boghrat.com/clinic/secretary/reception/"
FIXTURE = """
<meta charset=utf-8>
<ul><li role="button" class="active">1</li></ul>
<table><tr><td>1</td><td><span class="patient-name">بیمار مصنوعی</span>
 <span class="hashtags">#نمونه</span></td><td>آزمایشی</td><td></td><td>09000000001</td>
 <td><button aria-label="more_vert" aria-owns="row-menu" onclick="toggle(true)">Menu</button></td></tr></table>
<div id="row-menu" hidden>
 <button role="menuitem" onclick="toggle(false);historyView(false);profile.hidden=false">اطلاعات کامل بیمار</button>
 <button role="menuitem" onclick="toggle(false);ehr.hidden=false">مشاهده پرونده</button></div>
<div class="mt-panel" id="profile" hidden>
 <button class="mt-panel-close" onclick="profile.hidden=true">X</button>
 <button aria-pressed="true" onclick="historyView(false)">person اطلاعات شخصی</button>
 <button id="historyTab" onclick="historyView(true)">history سوابق ویزیت و پرداخت</button>
 <div id="personal">نام بیمار: بیمار مصنوعی<br>موبایل: 09000000001</div>
 <div id="history" hidden>موردی یافت نشد</div>
</div>
<div class="view-ehr-documents" id="ehr" hidden>
 <div class="ehr-modal-header"><button class="mt-panel-close" onclick="ehr.hidden=true">X</button></div>
 <div class="ehrFilterCont"><md-checkbox aria-checked="true"><div class="_md-label"><span>همه</span></div></md-checkbox>
 <md-checkbox><div class="_md-label"><span>نوبت ها</span><b>0</b></div></md-checkbox></div>
 <p>موردی یافت نشد</p>
</div>
<script>
function toggle(on){
 document.querySelector('[aria-owns]').setAttribute('aria-expanded',on);
 document.getElementById('row-menu').hidden=!on;
}
function historyView(on){
 document.getElementById('history').hidden=!on;personal.hidden=on;
 historyTab.setAttribute('aria-pressed',on);
}
</script>
"""


class IsolatedEngineTest(unittest.TestCase):
    def test_record_retry_keeps_checkpoint_key_and_never_touches_other_tab(self):
        with sync_playwright() as pw, tempfile.TemporaryDirectory() as directory:
            browser = pw.chromium.launch(executable_path=pw.chromium.executable_path)
            self.addCleanup(browser.close)
            context = browser.new_context(service_workers="block")
            context.route("**/*", lambda route: route.fulfill(body=FIXTURE, content_type="text/html")
                          if route.request.url == URL else route.abort())
            page = context.new_page()
            page.goto(URL)
            unrelated = context.new_page()
            unrelated.set_content("<p>Independent synthetic tab</p>")
            cells = worker._row_cells(page, 0)
            key = row_identity(cells)[0]
            snapshot = worker._page_snapshot(page)
            legacy = row_identity((cells[0], "بیمار مصنوعی #نمونه", *cells[2:]))[0]
            with patch.object(worker, "bridge", return_value={"ok": True, "found": True}) as legacy_bridge:
                with self.assertRaisesRegex(worker.Stop, "legacy_patient_name_key_review"):
                    worker._guard_previous_name_keys(page, snapshot)
                self.assertEqual(legacy_bridge.call_args.kwargs["keys"], [legacy])
            state = {"checkpoint": None, "writes": 0, "reserves": 0}
            def bridge(op, **data):
                if op == "state":
                    return {"run": {"status": "running"}}
                if op == "checkpoint_begin":
                    self.assertEqual(data["source_key"], key)
                    state["checkpoint"] = "pending"
                elif op == "reserve":
                    self.assertEqual(state["checkpoint"], "pending")
                    self.assertEqual(data["source_key"], key)
                    state["reserves"] += 1
                elif op == "timeline_save":
                    self.assertEqual(data["identity"]["source_key"], key)
                    self.assertEqual(data["identity"]["name"], "بیمار مصنوعی")
                    self.assertEqual(data["appointments"], [])
                    self.assertEqual(data["files"], [])
                    self.assertEqual(state["checkpoint"], "pending")
                    state["writes"] += 1
                elif op == "patient_states":
                    return {"patients": {key: {"linked": state["writes"] == 1}}}
                elif op == "checkpoint_finish":
                    self.assertEqual(data["source_key"], key)
                    self.assertEqual(data["error_code"], "")
                    state["checkpoint"] = "complete"
                else:
                    self.fail(op)
                return {"ok": True}

            real_snapshot = worker._timeline_snapshot
            calls = 0
            def snapshot_once(root, history):
                nonlocal calls
                calls += 1
                if calls == 1:
                    raise worker.ReadinessTimeout("timeline", 1, 0)
                return real_snapshot(root, history)

            def reopen(tab, config, **kwargs):
                self.assertIs(tab, page)
                tab.goto(config["source_url"])
                return True

            with (patch.object(worker, "bridge", side_effect=bridge),
                  patch.object(worker, "RUN", 1),
                  patch.object(worker, "_timeline_snapshot", side_effect=snapshot_once),
                  patch.object(worker, "_open_reception", side_effect=reopen),
                  patch.object(worker, "wait_to_retry")):
                worker.run_record(page, {"source_url": URL}, Path(directory), 1, 0, key,
                                  previous=False, expected_page=snapshot)
            self.assertEqual(state, {"checkpoint": "complete", "writes": 1, "reserves": 2})
            self.assertEqual(unrelated.locator("p").inner_text(), "Independent synthetic tab")
            self.assertEqual(len(context.pages), 2)
            context.close()
            browser.close()
            self.doCleanups()


if __name__ == "__main__":
    unittest.main(verbosity=2)
