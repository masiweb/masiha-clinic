"""Offline DOM regressions for the importer readers."""
from contextlib import redirect_stdout
from io import StringIO
import json
import unittest
from unittest.mock import patch

from parser import row_identity
from timeline_v2 import read_structure
import worker

from playwright.sync_api import sync_playwright


TIMELINE = """
<style>
  #timeline {height: 220px; overflow-y: auto}
  .ehr-date-card {content-visibility: auto; contain-intrinsic-size: auto 120px}
  .spacer {height: 5000px}
</style>
<div id="timeline">
  <div class="ehrFilterCont">
    <md-checkbox aria-checked="true"><div class="_md-label"><span>همه</span></div></md-checkbox>
    <md-checkbox><div class="_md-label"><span>نوبت ها</span><b>۲</b></div></md-checkbox>
  </div>
  <div class="ehr-date-card">
    <div class="ehr-date-card-dateLink">۱۴۰۵/۰۹/۰۴</div>
    <div class="content">
      <div class="ehr-appointment-block"><p>کد نوبت: 101</p><p>09:00</p></div>
    </div>
  </div>
  <div class="spacer"></div>
  <div class="ehr-date-card">
    <div class="ehr-date-card-dateLink">۱۴۰۵/۰۹/۰۵</div>
    <div class="content">
      <div class="ehr-appointment-block"><p>کد نوبت: 102</p><p>11:00</p></div>
    </div>
  </div>
</div>
"""
PATIENT_ROW = """
<table><tbody><tr>
  <td>1</td>
  <td><span class="patient-name">{name}</span>{tags}</td>
  <td>آزمایشی</td>
  <td></td>
  <td>{mobile}</td>
  <td><button aria-label="info">اطلاعات</button></td>
</tr></tbody></table>
"""
TAGS = '<div class="hashtags"><span>#نمونه</span> <span>#پیگیری</span></div>'
NAME = "بیمار مصنوعی‌الف"
MOBILE = "۰۹۰۰۰۰۰۰۰۰۱"
PROFILE = "نام بیمار: بیمار مصنوعی الف\nموبایل: " + MOBILE


class ChromiumRegressionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        playwright = cls.enterClassContext(sync_playwright())
        cls.browser = playwright.chromium.launch(executable_path=playwright.chromium.executable_path)
        cls.addClassCleanup(cls.browser.close)
        print(f"Chromium version: {cls.browser.version}", flush=True)

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 900, "height": 600})
        self.addCleanup(self.page.close)
        self.page.route("**/*", lambda route: route.abort())
        self.enterContext(patch.object(worker, "bridge", side_effect=AssertionError("Offline test called bridge")))

    def timeline(self):
        self.page.set_content(TIMELINE)
        return self.page.locator("#timeline")

    def assert_complete(self, result):
        self.assertTrue(result["ready"], result)
        self.assertEqual([(a["date"], a["code"], a["time"]) for a in result["appointments"]],
                         [("1405/09/04", "101", "09:00"), ("1405/09/05", "102", "11:00")])

    def test_timeline_reads_offscreen_appointments_without_render_skipping(self):
        root = self.timeline()
        self.page.add_style_tag(content=".ehr-date-card {content-visibility: visible}")
        self.assertGreater(root.locator(".ehr-date-card").last.evaluate("e => e.getBoundingClientRect().top"), 4000)
        self.assert_complete(read_structure(root))

    def test_timeline_reads_offscreen_appointments_with_render_skipping(self):
        self.assert_complete(read_structure(self.timeline()))

    def read_row(self, name=NAME, tags=TAGS, mobile=MOBILE):
        self.page.set_content(PATIENT_ROW.format(name=name, tags=tags, mobile=mobile))
        cells = worker._row_cells(self.page, 0)
        self.assertEqual(json.loads(worker.signature(self.page)), [cells[:5]])
        return cells

    def test_untagged_name_matches_profile(self):
        cells = self.read_row(tags="")
        self.assertEqual(row_identity(cells)[1], NAME)
        self.assertEqual(worker._mobile_profile(PROFILE, cells)["name"], NAME)

    def test_tagged_name_matches_profile_and_keeps_source_key(self):
        clean = self.read_row(tags="")
        tagged = self.read_row()
        self.assertEqual(row_identity(tagged), row_identity(clean))
        self.assertEqual(worker._mobile_profile(PROFILE, tagged), worker._mobile_profile(PROFILE, clean))

    def test_scoped_materialization_keeps_both_appointments_and_restores_styles(self):
        root = self.timeline()
        cards = root.locator(".ehr-date-card")
        cards.last.evaluate("card=>card.setAttribute('style','content-visibility:auto !important; color: red')")
        before = cards.evaluate_all("cards=>cards.map(c=>c.getAttribute('style'))")
        self.assert_complete(worker._timeline_snapshot(root, []))
        self.assertEqual(cards.evaluate_all("cards=>cards.map(c=>c.getAttribute('style'))"), before)
        self.assertEqual(cards.evaluate_all("cards=>cards.map(c=>getComputedStyle(c).contentVisibility)"), ["auto", "auto"])

    def test_materialization_keeps_missing_and_contradictory_evidence_blocked(self):
        cases = [
            ("cards[1].remove()", "timeline_count_unconfirmed", None),
            ("blocks[1].firstElementChild.remove()", "timeline_appointment_identity_unconfirmed",
             "missing_appointment_code"),
            ("cards[1].querySelector('.ehr-date-card-dateLink').remove()",
             "timeline_appointment_identity_unconfirmed", "missing_appointment_date"),
            ("blocks[1].firstElementChild.textContent = 'کد نوبت: 101'",
             "timeline_appointment_identity_unconfirmed", "duplicate_code_different_date"),
        ]
        for change, issue, reason in cases:
            with self.subTest(change=change):
                root = self.timeline()
                root.evaluate(f"""root => {{
                    const cards = root.querySelectorAll('.ehr-date-card');
                    const blocks = root.querySelectorAll('.ehr-appointment-block');
                    {change};
                }}""")
                result = read_structure(root)
                self.assertFalse(result["ready"], result)
                self.assertIn(issue, result["issues"])
                if reason:
                    self.assertIn(reason, [detail["reason"] for detail in result["details"]])

    def test_materialization_keeps_hidden_blocks_excluded(self):
        root = self.timeline()
        root.locator(".content").first.evaluate("""content => {
            for (const style of ['display:none', 'visibility:hidden']) {
                content.insertAdjacentHTML('beforeend', `<div class="ehr-appointment-block"
                    style="${style}">کد نوبت: 101</div>`);
            }
        }""")
        self.assert_complete(read_structure(root))

    def test_scoped_name_keeps_key_and_literal_hash_and_ignores_hidden_text(self):
        original = self.read_row(tags="")
        tagged = self.read_row()
        self.assertEqual(row_identity(original), row_identity(tagged))
        self.assertEqual(worker._mobile_profile(PROFILE, tagged)["name"], NAME)
        cells = self.read_row(name=NAME + '#الف<span style="display:none">پنهان</span>')
        self.assertEqual(row_identity(cells)[1], NAME + "#الف")

    def test_candidate_name_rejects_missing_hidden_or_ambiguous_evidence(self):
        for name in ("", " ", NAME + '</span><span class="patient-name">نام دیگر',
                     '</span><span class="patient-name" style="visibility:hidden">' + NAME):
            with self.subTest(name=name), self.assertRaisesRegex(worker.Stop, "reception_row_name_unconfirmed"):
                self.read_row(name=name)
        with self.assertRaisesRegex(worker.Stop, "reception_row_name_unconfirmed"):
            self.read_row(name="</span><span hidden>نام</span><span>")

    def open_named_profile(self, header, *, delay=False):
        cells = self.read_row(name="نام آزمایشی‌پور<br>بخش #الف")
        self.page.evaluate("""([header, delay]) => {
            document.body.insertAdjacentHTML('beforeend', `
              <div class="mt-panel" hidden>
                <button aria-pressed="true">person اطلاعات شخصی</button>
                <div class="gray" style="padding: 1em;">
                  ${header}
                  <div class="infoBox">موبایل: ۰۹۰۰۰۰۰۰۰۰۱</div>
                </div>
              </div>`);
            const panel = document.querySelector('.mt-panel');
            document.querySelector('button[aria-label="info"]').onclick = () => {
                panel.hidden = false;
                if (delay) setTimeout(() => {
                    panel.querySelector('b').innerHTML = 'آقای نام آزمایشی پور<br>بخش #الف';
                }, 150);
            };
        }""", [header, delay])
        return cells

    def test_observed_profile_header_compares_without_replacing_reception_name(self):
        for honorific in ("آقای", "خانم", "آقا"):
            with self.subTest(honorific=honorific):
                cells = self.open_named_profile(
                    f'<b class="font-12x darkMustard ng-binding">{honorific} نام آزمایشی پور<br>'
                    'بخش #الف<span class="hashtags">#نمونه</span><span hidden>نام دیگر</span></b>')
                panel, personal, _ = worker._read_profile_tabs(self.page, 0, cells, open_history=False)
                self.assertTrue(panel.is_visible())
                self.assertEqual(worker._mobile_profile(personal, cells)["name"], "نام آزمایشی‌پور بخش #الف")
                self.assertTrue(worker._profile_name_matches("آقای آقا رضایی", "آقا رضایی"))
                self.assertFalse(worker._profile_name_matches("آقاخان رضایی", "خان رضایی"))
                self.assertFalse(worker._profile_name_matches("آقای خانم رضایی", "رضایی"))

    def test_profile_waits_for_delayed_angular_header_even_with_existing_contacts(self):
        cells = self.open_named_profile('<b class="font-12x darkMustard ng-binding"></b>', delay=True)
        worker._read_profile_tabs(self.page, 0, cells, open_history=False)
        self.assertIn("نام آزمایشی", self.page.locator('.gray > b').inner_text())

    def test_profile_name_failures_are_distinct_from_reception(self):
        cases = [
            ("", "profile_name_unconfirmed", "missing"),
            ('<b class="font-12x darkMustard ng-binding" hidden>نام آزمایشی پور بخش #الف</b>',
             "profile_name_unconfirmed", "hidden"),
            ('<b class="font-12x darkMustard ng-binding">نام آزمایشی پور بخش #الف</b>'
             '<b class="font-12x darkMustard ng-binding">نام دیگر</b>', "profile_name_unconfirmed", "ambiguous"),
            ('<b class="font-12x darkMustard ng-binding">{{patient.fullName}}</b>',
             "profile_name_unconfirmed", "placeholder"),
            ('<b class="font-12x darkMustard ng-binding">خانم نام دیگر</b>',
             "profile_name_conflict", "row_profile_disagreement"),
        ]
        for header, code, reason in cases:
            with self.subTest(reason=reason), patch.object(worker, "PERSONAL_TAB_READINESS_SECONDS", .7):
                cells = self.open_named_profile(header)
                with self.assertRaises(worker.Stop) as caught:
                    worker._read_profile_tabs(self.page, 0, cells, open_history=False)
                self.assertEqual(caught.exception.code, code)
                self.assertEqual(caught.exception.detail, {"stage": "personal_tab", "reason": reason})

    def test_reception_name_waits_and_excludes_separate_tags_without_using_dialog(self):
        self.page.set_content(PATIENT_ROW.format(name="", tags=TAGS, mobile=MOBILE) +
                              '<ul><li role="button" class="active">1</li></ul>')
        self.page.evaluate("""() => setTimeout(() => {
            document.querySelector('.patient-name').textContent = 'نام‌ آزمایشی';
        }, 150)""")
        self.assertTrue(worker.wait_rows(self.page))
        self.assertEqual(worker._row_cells(self.page, 0)[1], "نام‌ آزمایشی")
        self.page.locator('td').nth(1).evaluate("""cell => {
            cell.innerHTML = 'نام‌ آزمایشی<br>بخش #الف<div class="hashtags">#جدا</div>';
        }""")
        self.assertEqual(row_identity(worker._row_cells(self.page, 0))[1], "نام‌ آزمایشی بخش #الف")
        self.page.locator('td').nth(1).evaluate("""cell => {
            cell.innerHTML = '<div class="hashtags">#فقط_برچسب</div>';
            document.body.insertAdjacentHTML('beforeend',
                '<div class="gray"><b class="darkMustard">نام آزمایشی</b><div class="infoBox"></div></div>');
        }""")
        with patch.object(worker, "READINESS_SECONDS", .35), self.assertRaises(worker.Stop) as caught:
            worker.wait_rows(self.page)
        self.assertEqual(caught.exception.code, "reception_row_name_unconfirmed")
        self.assertEqual(caught.exception.stage, "patient_list")

    def test_existing_identity_checks_reject_conflicts_after_candidate_extraction(self):
        cases = [
            (MOBILE, PROFILE.replace("مصنوعی الف", "مصنوعی ب"), "profile_name_conflict"),
            (MOBILE, PROFILE.replace("۰۰۰۱", "۰۰۰۲"), "profile_mobile_conflict"),
            ("", PROFILE, "row_mobile_unconfirmed"),
            (MOBILE, PROFILE + "\nکد ملی: 0000000000", "profile_national_unconfirmed"),
        ]
        for mobile, profile, reason in cases:
            log = StringIO()
            with self.subTest(reason=reason), redirect_stdout(log):
                self.assertIsNone(worker._mobile_profile(profile, self.read_row(mobile=mobile)))
                self.assertIn(reason, log.getvalue())

    def test_long_timeline_full_worker_read_and_offscreen_control(self):
        root = self.timeline()
        root.evaluate("""root=>{
          const count=260;
          root.querySelector('b').textContent=count;
          const original=root.querySelector('.ehr-date-card');
          root.querySelector('.spacer').remove();
          root.querySelector('.ehr-date-card:last-child').remove();
          for(let index=2;index<=count;index++){
            const copy=original.cloneNode(true);
            copy.querySelector('p').textContent='کد نوبت: '+(100+index);
            if(index===count)copy.querySelector('.ehr-appointment-block').insertAdjacentHTML(
              'beforeend','<section class="ehr-records-section"><button aria-label="دانلود">file</button></section>');
            root.append(copy);
          }
          root.querySelectorAll('.ehr-date-card').forEach(card=>card.style.containIntrinsicSize='auto 45px');
        }""")
        result = worker._timeline_snapshot(root, [])
        self.assertEqual(len(result["appointments"]), 260)
        self.assertEqual(result["items"][0]["appointment_code"], "360")
        root.evaluate("root=>root.scrollTop=0")
        control = root.locator('[data-masiha-timeline-file="259-0-0"]')
        worker._activate_timeline_control(control, worker.Readiness("attachment_control"))
        self.assertTrue(control.is_visible())
        self.assertEqual(root.locator(".ehr-date-card").last.evaluate(
            "card=>card.style.getPropertyValue('content-visibility')"), "")
