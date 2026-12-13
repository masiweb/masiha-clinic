"""Synthetic regressions for the verified All timeline structure."""
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright

from timeline_v2 import merge_appointments, read_structure, validate_history_finance
import worker


def card(codes=(), content="", date="1405/09/04"):
    return ('<div class="ehr-date-card"><span class="ehr-date-card-dateLink">'
            f'{date}</span><div class="content">{content}' +
            ''.join(f'<div class="ehr-appointment-block">کد نوبت: {code}</div>' for code in codes)
            + '</div></div>')


def timeline(cards, count, pending=False):
    return f"""<div class="view-ehr-documents"><div class="ehrFilterCont">
      <md-checkbox aria-checked="true"><div class="_md-label"><span>همه</span></div></md-checkbox>
      <md-checkbox><div class="_md-label"><span>نوبت ها</span><b>{count}</b></div></md-checkbox>
      </div><md-progress-linear style="height:5px;display:{'block' if pending else 'none'}">
      </md-progress-linear>{cards}</div>"""


FILE = '<button aria-label="دانلود">file</button>'


class TimelineStructureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)
        self.root = self.page.locator('.view-ehr-documents')

    def test_waits_until_loading_completes_even_at_zero(self):
        self.page.set_content(timeline("", 0, pending=True))
        self.assertFalse(read_structure(self.root)["ready"])
        self.page.evaluate("""() => setTimeout(() => {
            const progress=document.querySelector('md-progress-linear');
            progress.insertAdjacentHTML('afterend','<p>موردی یافت نشد</p>');
            progress.style.display='none'
        }, 500)""")
        with patch.object(worker, "require_running"):
            result = worker._timeline_snapshot(self.root, [])
        self.assertEqual(result["items"], [])
        self.assertEqual(result["appointments"], [])

    def test_code_per_attachment_and_original_source_date(self):
        files = f"""<div class="ehr-records-section">
          <div>کد نوبت: 101 تاریخ مدرک: 1405/09/07 {FILE}</div>
          <div>کد نوبت: 102 {FILE}</div></div>"""
        self.page.set_content(timeline(card([101, 102], files), 2))
        result = read_structure(self.root)
        self.assertTrue(result["ready"], result)
        self.assertEqual([(x["appointment_code"], x["date"], x["appointment_date"]) for x in result["items"]],
                         [("101", "1405/09/07", "1405/09/04"), ("102", "1405/09/04", "1405/09/04")])

    def test_ambiguity_across_multiple_cards_on_same_date(self):
        self.page.set_content(timeline(card([101], f'<div class="ehr-records-section">{FILE}</div>') +
                                       card([102]), 2))
        result = read_structure(self.root)
        self.assertTrue(result["ready"], result)
        self.assertEqual((result["items"][0]["owner"],result["items"][0]["appointment_code"],
                          result["items"][0]["assignment_basis"]), ("policy","","latest_patient_appointment_policy"))

    def test_last_appointment_policy_across_cards(self):
        files=f'<div class="ehr-records-section">{FILE}</div>'
        late='<div class="ehr-appointment-block">کد نوبت: 101<br>ساعت 16:00</div>'
        early='<div class="ehr-appointment-block">کد نوبت: 102<br>ساعت 09:00</div>'
        self.page.set_content(timeline(card(content=early+files)+card(content=late),2))
        result=read_structure(self.root)
        self.assertTrue(result["ready"],result)
        self.assertEqual(result["items"][0]["appointment_code"],"101")
        self.assertEqual(result["items"][0]["assignment_basis"],"last_appointment_policy")

    def test_last_appointment_policy_refuses_equal_time_and_explicit_conflict(self):
        late='<div class="ehr-appointment-block">کد نوبت: 101<br>ساعت 16:00</div>'
        other='<div class="ehr-appointment-block">کد نوبت: 102<br>ساعت 16:00</div>'
        self.page.set_content(timeline(card(content=late+other+f'<div class="ehr-records-section">{FILE}</div>'),2))
        result=read_structure(self.root)
        self.assertEqual((result["items"][0]["owner"],result["items"][0]["appointment_code"]),("policy",""))
        self.page.set_content(timeline(card(content=late+other.replace("16:00","09:00")+f'<div class="ehr-records-section">کد نوبت: 999 {FILE}</div>'),2))
        self.assertIn("timeline_attachment_ownership_unconfirmed",read_structure(self.root)["issues"])

    def test_non_downloadable_form_reader_and_blank_fields(self):
        forms='<div class="ehr-records-section"><li class="ehr-form-card"><div class="formCont hidesOnSummary"><div class="smallBtnGroup"><p>فرم تست</p><button ng-click="quickViewForm(1)" aria-label="مشاهده" onclick="reader.style.display=\'block\'">مشاهده</button></div></div></li></div>'
        sidebar="""<div class="raven-sidebar show" id="reader" style="display:none"><div class="raven-sidebarContent" style="height:40px;overflow:auto"><span class="raven-sidebar-close" onclick="reader.style.display='none'">X</span><form-fill><h3>فرم تست</h3><div class="frmOnlyAnsweredCheckbox"><md-checkbox style="display:block" aria-checked="false">All</md-checkbox></div><div class="formGen-items-cont"><div><b class="darkMustard">پرسش اول؟</b><span class="pipe">-</span></div><div><b class="darkMustard">پرسش دوم؟</b><span class="pipe">پاسخ آزمایشی</span></div><div><b class="darkMustard">وضعیت تأهل:</b><md-chip>مجرد</md-chip></div><div><b class="darkMustard">سؤال گزینه‌ای؟</b><span class="badge">خیر</span></div><div><b class="darkMustard">سؤال خالی؟</b></div></div></form-fill></div></div>"""
        html=timeline(card([101],forms),1).replace('<div class="_md-label"><span>نوبت ها</span><b>1</b></div></md-checkbox>', '<div class="_md-label"><span>نوبت ها</span><b>1</b></div></md-checkbox><md-checkbox><div class="_md-label"><span>فرم ها</span><b>1</b></div></md-checkbox>')
        self.page.set_content(html+sidebar)
        with patch.object(worker,'require_running'):
            result=worker._timeline_snapshot(self.root,[])
        self.assertTrue(result['ready'])
        self.assertEqual(len(result['forms']),1)
        self.assertEqual(result['items'],[])
        fields=worker._read_timeline_form(self.root,result['forms'][0])
        self.assertEqual([x['field_value'] for x in fields],['1405/09/04','','پاسخ آزمایشی','مجرد','خیر',''])
        self.assertFalse(self.page.locator('#reader').is_visible())
        self.assertEqual(worker._merge_timeline_form_fields(fields,fields),fields)

    def test_profile_structured_form_choices_and_empty_answers(self):
        rows = []
        answers = ['<md-chip>مجرد</md-chip>', '<span class="badge">خیر</span>',
                   '<md-chip>متاهل</md-chip>', '', '<span class="pipe">-</span>',
                   '<span class="pipe">پاسخ آزمایشی</span><i class="dscr">(-)</i>']
        for i in range(13):
            rows.append('<div><b class="darkMustard">سؤال '+str(i+1)+'؟</b>'+ (answers[i] if i<len(answers) else '') +'</div>')
        self.page.set_content('<div id="profile"><form-fill><h3>فرم پذیرش</h3><div class="frmOnlyAnsweredCheckbox"><md-checkbox style="display:block" aria-checked="false">All</md-checkbox></div><div class="formGen-items-cont">'+''.join(rows)+'</div></form-fill></div>')
        fields=worker._read_profile_structured_form(self.page.locator('#profile'),'assignment فرم پذیرش')
        self.assertEqual(len(fields),13)
        self.assertEqual([x['field_value'] for x in fields],['مجرد','خیر','متاهل','','','پاسخ آزمایشی']+['']*7)
        self.assertTrue(all(x['form_name']=='فرم پذیرش' for x in fields))
        self.assertEqual(len(set(x['field_name'] for x in fields)),13)

    def test_form_missing_view_control_is_not_complete(self):
        self.page.set_content(timeline(card([101],'<div class="ehr-records-section"><li class="ehr-form-card">Form</li></div>'),1))
        self.assertIn('timeline_form_structure_unconfirmed',read_structure(self.root)['issues'])

    def test_count_requires_all_visible_appointments(self):
        self.page.set_content(timeline(card([101]), 2))
        self.assertIn("timeline_count_unconfirmed", read_structure(self.root)["issues"])

    def test_incomplete_or_conflicting_appointment_identity(self):
        for history, timeline_items in [
            ([{"date_jalali": "1405/09/04", "status": "ویزیت شده"}], []),
            ([{"appointment_code": "101", "date_jalali": "1405/09/04"}],
             [{"code": "101", "date": "1405/09/05"}]),
        ]:
            with self.assertRaisesRegex(ValueError, "appointment_identity_conflict"):
                merge_appointments(history, timeline_items)


    def test_visit_payment_total_needs_detailed_support(self):
        with self.assertRaisesRegex(ValueError, "financial_reconciliation_review"):
            validate_history_finance({"events": [{"payments_toman": 45, "payment_methods": [{"amount_toman": 15}]}]})
        validate_history_finance({"events": [{"payments_toman": 45, "payment_methods": [{"amount_toman": 45}]}]})
