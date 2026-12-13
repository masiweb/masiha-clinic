"""Browser regression coverage for reception row menus, with no database access."""
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright

import worker

SOURCE = "https://app.boghrat.com/clinic/secretary/reception"
FIXTURE = """
<table><tbody>
<tr><td>1</td><td>Synthetic A</td><td></td><td>0000000001</td><td></td>
<td><button aria-label="more_vert" aria-owns="menu-a" aria-expanded="false">More</button></td></tr>
<tr><td>2</td><td>Synthetic B</td><td></td><td>0000000002</td><td></td>
<td><button aria-label="more_vert" aria-owns="menu-b" aria-expanded="false">More</button></td></tr>
</tbody></table>
<ul><li role="button" class="active">1</li></ul>
<button onclick="window.selected.push('unrelated')">info اطلاعات کامل مراجعه کننده</button>
<div id="menu-a" class="_md-open-menu-container" role="menu" hidden>
  <button role="menuitem" onclick="selectProfile('a')">info اطلاعات کامل مراجعه کننده</button>
</div>
<div id="menu-b" class="_md-open-menu-container" role="menu" hidden>
  <button role="menuitem" onclick="selectProfile('b')">info اطلاعات کامل مراجعه کننده</button>
  <button role="menuitem" onclick="closeMenu();setTimeout(()=>ehr.hidden=false,120)">description مشاهده پرونده</button>
</div>
<div class="mt-panel" id="profile" hidden>
  <button aria-pressed="true">person اطلاعات شخصی</button>
  <div id="personal"></div>
</div>
<div class="view-ehr-documents" id="ehr" hidden>File</div>
<script>
  window.selected=[];
  window.opened=[];
  let current;
  function closeMenu() {
    if (!current) return;
    current.setAttribute('aria-expanded','false');
    const menu=document.getElementById(current.getAttribute('aria-owns'));
    menu.classList.remove('_md-active');
    menu.hidden=true;
    current=null;
  }
  document.addEventListener('keydown', e=>{if(e.key==='Escape')closeMenu();});
  for (const trigger of document.querySelectorAll('tr button')) {
    trigger.addEventListener('click', ()=>{
      current=trigger;
      const owner=trigger.getAttribute('aria-owns');
      opened.push(owner);
      trigger.setAttribute('aria-expanded','true');
      setTimeout(()=>{
        if(current!==trigger)return;
        const menu=document.getElementById(owner);
        menu.hidden=false;
        menu.classList.add('_md-active');
      },100);
    });
  }
  function selectProfile(row) {
    selected.push(row);
    closeMenu();
    setTimeout(()=>{
      personal.innerText='اطلاعات شخصی\\nکد ملی: 000000000'+(row==='a'?1:2);
      profile.hidden=false;
    },120);
  }
</script>
"""


class PatientMenuBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.addClassCleanup(cls.playwright.stop)
        cls.browser = cls.playwright.chromium.launch()
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)
        self.page.route(SOURCE, lambda route: route.fulfill(body=FIXTURE, content_type="text/html; charset=utf-8"))
        self.page.goto(SOURCE)

    def test_exact_row_and_delayed_profile_and_file(self):
        cells = worker._row_cells(self.page, 1)
        panel, personal, _ = worker._read_profile_tabs(self.page, 1, cells, open_history=False, complete_menu=True)
        self.assertIn(cells[3], personal)
        self.assertEqual(self.page.evaluate("selected"), ["b"])
        self.assertEqual(self.page.evaluate("opened"), ["menu-b"])
        self.assertFalse(self.page.locator("#menu-b").is_visible())
        panel.evaluate("el=>el.hidden=true")
        worker._open_patient_file(self.page, worker.patient_rows(self.page).nth(1))
        self.assertTrue(self.page.locator("#ehr").is_visible())
        self.assertEqual(self.page.evaluate("opened"), ["menu-b", "menu-b"])

    def test_ambiguous_menu_dismisses_and_retries_same_row_in_place(self):
        self.page.locator("#menu-b").evaluate("el=>el.append(el.firstElementChild.cloneNode(true))")
        cells = worker._row_cells(self.page, 1)
        key = worker.row_identity(cells)[0]
        previous = worker.row_identity(worker._row_cells(self.page, 0))[0]
        snapshot = worker._page_snapshot(self.page)

        def extract(page, config, storage, number, index, target, revisit):
            worker._read_profile_tabs(page, index, target, open_history=False, complete_menu=True)
            return ""

        def resolve_ambiguity():
            self.assertFalse(self.page.locator("#menu-b").is_visible())
            self.assertEqual(self.page.evaluate("selected"), [])
            self.page.locator("#menu-b").evaluate("el=>el.lastElementChild.remove()")

        self.page.locator("body").evaluate(
            """body => body.insertAdjacentHTML('afterbegin','<md-select aria-label="appClinic: Fixture">Fixture</md-select>')""")
        navigations = []
        self.page.on("framenavigated", lambda frame: navigations.append(frame.url) if frame == self.page.main_frame else None)
        with (
            patch.object(worker, "bridge", return_value={"ok": True, "run": {"status": "running"},
                                                       "previous_exists": True}),
            patch.object(worker, "import_record", side_effect=extract),
            patch.object(worker, "wait_to_retry", side_effect=resolve_ambiguity),
            patch.object(worker, "finish_record") as finish,
            patch.object(worker, "_open_reception", wraps=worker._open_reception) as reopen,
        ):
            worker.run_record(self.page, {"clinic_name": "Fixture", "source_url": SOURCE}, None, 1, 1, key, previous=previous, expected_page=snapshot)
            reopen.assert_called_once()
            self.assertEqual(navigations, [])
            finish.assert_called_once_with(key, 1, 1, False, "")
        self.assertEqual(self.page.evaluate("opened"), ["menu-b", "menu-b"])
        self.assertEqual(self.page.evaluate("selected"), ["b"])

    def test_preexisting_foreign_overlay_blocks_without_clicking(self):
        self.page.locator("#menu-a").evaluate("el=>{el.hidden=false;el.classList.add('_md-active')}")
        with self.assertRaises(worker.Stop) as caught:
            worker._read_profile_tabs(self.page, 1, worker._row_cells(self.page, 1),
                                      open_history=False, complete_menu=True)
        self.assertEqual((caught.exception.code, caught.exception.status),
                         ("record_menu_state_unconfirmed", "blocked"))
        self.assertTrue(self.page.locator("#menu-a").is_visible())
        self.assertEqual(self.page.evaluate("opened"), [])


if __name__ == "__main__":
    unittest.main()
