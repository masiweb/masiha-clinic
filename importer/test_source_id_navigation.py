"""Isolated synthetic browser and database tests for single-entry navigation."""
import unittest
from unittest.mock import patch
import worker
import source_id_worker as sid
from test_source_id_live import LiveDB
import test_timeline_v2_integration as base

class Navigation(LiveDB):
    def make_page(self,n,identifier,wrong_ehr=False,with_form=False):
        context=self.browser.new_context(offline=True,accept_downloads=True)
        self.addCleanup(context.close)
        page=context.new_page()
        html=base.fixture(n).replace('<tr><td>1','<tr ng-repeat="item in patients track by item.id"><td>1')
        html=html.replace('کد نوبت: 101','کد نوبت: '+str(n*10+1)).replace('کد نوبت: 102','کد نوبت: '+str(n*10+2))
        html+='<script>window.angular={element:e=>({scope:()=>e.matches("tr")?{item:{id:"'+identifier+'"}}:{patient:{id:e.id==="ehr"?'+repr('wrong' if wrong_ehr else identifier)+':'+repr(identifier)+'}}})};</script>'
        if with_form:
            form='<div class="ehr-records-section"><li class="ehr-form-card"><div class="formCont hidesOnSummary"><div class="smallBtnGroup"><p>فرم مشاهده‌ای تست</p><button ng-click="quickViewForm(1)" aria-label="مشاهده" onclick="reader.style.display=\'block\'">مشاهده</button></div></div></li></div>'
            html=html.replace('<section id="cards" hidden>', '<section id="cards" hidden><div class="ehr-date-card"><span class="ehr-date-card-dateLink">1405/09/06</span><div class="content">'+form+'</div></div>')
            sidebar="""<div class="raven-sidebar show" id="reader" style="display:none"><div class="raven-sidebarContent" style="height:40px;overflow:auto"><span class="raven-sidebar-close" onclick="reader.style.display='none'">X</span><form-fill><h3>فرم مشاهده‌ای تست</h3><div class="frmOnlyAnsweredCheckbox"><md-checkbox style="display:block" aria-checked="false">All</md-checkbox></div><div class="formGen-items-cont"><div><b class="darkMustard">پرسش اول؟</b><span class="pipe">-</span></div><div><b class="darkMustard">پرسش دوم؟</b><span class="pipe">پاسخ آزمایشی</span></div></div></form-fill></div></div>"""
            html+=sidebar
        page.route('**/*',lambda route:route.fulfill(body=html,content_type='text/html; charset=utf-8'))
        page.goto(base.SOURCE)
        return page
    def test_one_profile_one_ehr(self):
        n=93;identifier='navigation-fixture'
        account=self.start_live(n,1)
        page=self.make_page(n,identifier)
        with patch.object(worker,'RUN',n):
            self.assertTrue(worker.bridge('source_id_live_init',run_id=n)['ok'])
            targets=worker.bridge('source_id_live_page',run_id=n,page=1,ids=[identifier])['targets']
            sid.live_record(worker,page,{'source_url':base.SOURCE},self.storage,{'account_key':account},1,(identifier,),targets[0])
            self.assertEqual(page.evaluate('closed'),['profile','ehr','ehr'])
            self.assertEqual(page.evaluate('downloads'),4)
            self.assertEqual(self.sql(f"SELECT processed,saved FROM import_runs WHERE id={n}"),'1\t1')
            self.assertEqual(self.sql(f"SELECT COUNT(*) FROM boghrat_patient_source_ids WHERE account_key='{account}'"),'1')
            self.assertEqual(self.sql(f"SELECT COUNT(*) FROM boghrat_appointment_identity WHERE account_key='{account}'"),'2')
            self.assertEqual(self.sql(f"SELECT status FROM import_checkpoints WHERE run_id={n}"),'complete')
            # A completed chart must never open either reader again.
            targets=worker.bridge('source_id_live_page',run_id=n,page=1,ids=[identifier])['targets']
            sid.live_record(worker,page,{'source_url':base.SOURCE},self.storage,{'account_key':account},1,(identifier,),targets[0])
            self.assertEqual(page.evaluate('closed'),['profile','ehr','ehr'])
    def test_wrong_ehr_blocks_before_write(self):
        n=94;identifier='navigation-mismatch'
        account=self.start_live(n,1)
        page=self.make_page(n,identifier,wrong_ehr=True)
        with patch.object(worker,'RUN',n):
            self.assertTrue(worker.bridge('source_id_live_init',run_id=n)['ok'])
            targets=worker.bridge('source_id_live_page',run_id=n,page=1,ids=[identifier])['targets']
            with self.assertRaises(worker.Stop) as exc:
                sid.live_record(worker,page,{'source_url':base.SOURCE},self.storage,{'account_key':account},1,(identifier,),targets[0])
            self.assertEqual(exc.exception.code,'source_id_panel_mismatch')
            self.assertEqual(self.sql(f"SELECT COUNT(*) FROM boghrat_patient_source_ids WHERE account_key='{account}'"),'0')
            self.assertEqual(self.sql(f"SELECT processed,saved FROM import_runs WHERE id={n}"),'0\t0')

    def test_form_retry_keeps_same_profile_and_ehr(self):
        n=95;identifier='navigation-form-retry'
        account=self.start_live(n,1)
        page=self.make_page(n,identifier,with_form=True)
        actual=worker._read_timeline_form
        attempts=[]
        def transient(ehr,item):
            attempts.append(1)
            if len(attempts)==1:
                ehr.locator('[data-masiha-timeline-form]:visible').click()
                raise worker.ReadinessTimeout('timeline_form')
            return actual(ehr,item)
        with patch.object(worker,'RUN',n),patch.object(worker,'wait_to_retry'),patch.object(worker,'_read_timeline_form',side_effect=transient):
            self.assertTrue(worker.bridge('source_id_live_init',run_id=n)['ok'])
            targets=worker.bridge('source_id_live_page',run_id=n,page=1,ids=[identifier])['targets']
            sid.live_record(worker,page,{'source_url':base.SOURCE},self.storage,{'account_key':account},1,(identifier,),targets[0])
            self.assertEqual(len(attempts),2)
            self.assertEqual(page.evaluate('closed'),['profile','ehr','ehr'])
            self.assertEqual(page.evaluate('downloads'),4)
            self.assertFalse(page.locator('#reader').is_visible())
            self.assertEqual(self.sql(f"SELECT status FROM import_checkpoints WHERE run_id={n}"),'complete')
            self.assertEqual(self.sql(f"SELECT COUNT(*),SUM(v.value_text='') FROM clinic_form_submission_values v JOIN clinic_form_submissions s ON s.id=v.submission_id JOIN import_records r ON r.id=s.source_record_id WHERE r.account_key='{account}' AND s.source_submitted_jalali='1405/09/06'"),"2\t1")
