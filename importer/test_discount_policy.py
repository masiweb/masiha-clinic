"""Isolated test database: discounts independent of visits or inferred latest."""
from unittest.mock import patch
import hashlib, subprocess
import worker
import source_id_worker as sid
from test_source_id_live import LiveDB

class DiscountPolicy(LiveDB):
    def save_discount(self,n,dated,ambiguous=False):
        account=self.start_live(n,1)
        identifier='discount-fixture-'+str(n)
        canonical=sid.key(account,identifier)
        profile=dict(name='Synthetic Discount '+str(n),mobile='091'+str(n).zfill(8),national='')
        with patch.object(worker,'RUN',n):
            def op(name,**kw):return worker.bridge(name,run_id=n,**kw)
            self.assertTrue(op('source_id_live_init')['ok'])
            op('source_id_live_page',page=1,ids=[identifier])
            rowhash=hashlib.sha256(identifier.encode()).hexdigest()
            self.assertTrue(op('source_id_observe',ordinal=1,source_id=identifier,page=1,row=0,profile=profile,row_hash=rowhash)['ok'])
            worker.checkpoint('checkpoint_begin',canonical,1,0)
            identity=dict(source_key=canonical,name=profile['name'],mobile=profile['mobile'],national_id='',page=1,row=0,profile=dict(mobile=profile['mobile'],national_id=''))
            oldcode=str(n*10+1);newcode=str(n*10+2)
            event=dict(status='ویزیت شده',practitioner='Synthetic Therapist')
            appointments=[dict(event,code=oldcode,date='1405/09/04',time='09:00'),dict(event,code=newcode,date='1405/09/05' if not ambiguous else '1405/09/04',time='10:00' if not ambiguous else '09:00')]
            charge=dict(type='service_charge',amount_toman=100,date_jalali=appointments[1]['date'],appointment_code=newcode,method='')
            discount=dict(type='discount',amount_toman=25,date_jalali='1405/09/04' if dated else '',appointment_code='',method='تخفیف')
            args=dict(identity=identity,revisit=False,appointments=appointments,transactions=[charge,discount],snapshot={'difference_toman':-75,'discounts_toman':25},forms=[],files=[],source_id_proof=dict(source_id=identifier,row_hash=rowhash))
            result=op('timeline_save',**args)
            self.assertTrue(result['ok'],result)
            pid=self.sql(f"SELECT pid FROM import_records WHERE account_key='{account}'")
            if ambiguous:
                self.assertEqual(result['diagnostic'],'finance_discount_latest_ambiguous')
                self.assertEqual(self.sql(f"SELECT COUNT(*) FROM patient_account_ledger WHERE pid={pid}"),'0')
                return
            self.assertFalse(result.get('finance_pending'),result)
            worker._mark_scan(result['record_id'],'gallery','gallery',None,0,0,0,'complete','')
            worker._mark_scan(result['record_id'],'documents','documents',None,0,0,0,'complete','')
            worker.checkpoint('checkpoint_finish',canonical,1,0,new_record=bool(result.get('new_record')))
            self.assertEqual(self.sql(f"SELECT status FROM import_checkpoints WHERE run_id={n}"),'complete')
            ledger=self.sql(f"SELECT entry_date,entry_type,debit_toman,credit_toman FROM patient_account_ledger WHERE pid={pid}")
            billing=self.sql(f"SELECT m.appointment_code,b.base_toman,b.discount_toman,b.net_toman FROM episode_billing b JOIN physio_sessions s ON s.episode_id=b.episode_id JOIN boghrat_appointment_identity m ON m.session_id=s.id WHERE m.account_key='{account}'")
            if dated:
                self.assertEqual(ledger,'2026-11-25\tdiscount\t0\t25')
                self.assertEqual(billing,f'{newcode}\t100\t0\t100')
            else:
                self.assertEqual(ledger,'')
                self.assertEqual(billing,f'{newcode}\t100\t25\t75')
            self.assertEqual(self.sql(f"SELECT COUNT(*) FROM physio_payments p JOIN physio_episodes e ON e.id=p.episode_id WHERE e.pid={pid}"),'0')
            self.assertEqual(self.sql(f"SELECT COUNT(*) FROM physio_sessions s JOIN physio_episodes e ON e.id=s.episode_id WHERE e.pid={pid}"),'2')
            report=subprocess.check_output(['php','-r',"""
              require $argv[1].'/app/bootstrap.php';
              require $argv[1].'/app/patient-report.php';
              $f=['pid'=>(int)$argv[2],'from'=>'2026-11-25','to'=>'2026-11-26','mode'=>'all','discount'=>'include'];
              $a=patientReportDetails($f)['summary'];$f['discount']='exclude';
              $b=patientReportDetails($f)['summary'];
              echo json_encode([$a['discount'],$a['paid'],$a['balance'],$b['balance']]);
            """,str(self.root),pid],text=True)
            self.assertEqual(report,'[25,0,75,100]')
    def test_dated_discount_keeps_own_date(self):self.save_discount(96,True)
    def test_undated_discount_attaches_latest_appointment(self):self.save_discount(97,False)
    def test_ambiguous_latest_stays_in_review(self):self.save_discount(98,False,True)
