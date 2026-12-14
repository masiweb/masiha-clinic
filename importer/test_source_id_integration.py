"""Isolated synthetic MariaDB integration, no connection to real patients."""
import hashlib
import os
import shutil
import unittest
from unittest.mock import patch
from pathlib import Path
import worker
from source_id_worker import key,check_panel,check_row
import test_timeline_v2_integration as base

class SourceIdIntegration(base.TimelineIntegration):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for name in ('source_id_native.php','source_id_worker.py'):
            shutil.copyfile(base.ROOT/'importer'/name,cls.bridge_dir/name)
        cls.sql((base.ROOT/'importer/source_id_schema.sql').read_text())
        cls.sql((base.NATIVE/'deploy/import-error-diagnostics.sql').read_text())
    def start_fixture(self,n,ids):
        account=hashlib.sha256(f"browser-fixture-{n}".encode()).hexdigest()
        self.sql(f"INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,storage_mb,created_by) VALUES({n},'{account}','running',0,100,0,9)")
        self.sql(f"INSERT INTO boghrat_source_id_runs(run_id,target_count) VALUES({n},{len(ids)})")
        self.addCleanup(self.sql,f"UPDATE import_runs SET status='paused' WHERE id={n}")
        self.assertTrue(worker.bridge('source_id_snapshot',run_id=n,ids=ids)['ok'])
        return account
    def complete_empty_media_scans(self,page,record_id,record_source_key,source_url,storage):
        worker._mark_scan(record_id,'gallery','gallery',None,0,0,0,'complete','')
        worker._mark_scan(record_id,'documents','documents',None,0,0,0,'complete','')
        return {'gallery':{'expected':0,'saved':0},'documents':{'expected':0,'saved':0}}

    def write_fixture(self,n,account,ordinal,identifier,profile,forged=None):
        canonical=key(account,identifier)
        rowhash=hashlib.sha256(identifier.encode()).hexdigest()
        self.assertTrue(worker.bridge('source_id_observe',run_id=n,ordinal=ordinal,source_id=identifier,profile=profile,row_hash=rowhash)['ok'])
        worker.checkpoint('checkpoint_begin',canonical,1,ordinal-1)
        identity=dict(source_key=canonical,name=profile['name'],mobile=profile['mobile'],national_id=profile['national'],page=1,row=ordinal-1,profile=dict(mobile=profile['mobile'],national_id=profile['national']))
        result=worker.bridge('timeline_save',run_id=n,identity=identity,revisit=False,appointments=[],transactions=[],snapshot={},forms=[],files=[],source_id_proof=dict(source_id=forged or identifier,row_hash=rowhash))
        if result.get('ok') and not result.get('finance_pending'):
            self.complete_empty_media_scans(None,result['record_id'],canonical,base.SOURCE,self.storage)
            worker.checkpoint('checkpoint_finish',canonical,1,ordinal-1,new_record=bool(result.get('new_record')))
        return result
    def test_independent_source_ids(self):
        n=85;ids=['fixture-source-a','fixture-source-b']
        with patch.object(worker,'RUN',n):
            account=self.start_fixture(n,ids)
            profile=dict(name='Synthetic Twins',mobile='09100000085',national='')
            bad=self.write_fixture(n,account,1,ids[0],profile,forged=ids[1])
            self.assertEqual(bad['error'],'source_id_unconfirmed')
            for ordinal,identifier in enumerate(ids,1):
                result=self.write_fixture(n,account,ordinal,identifier,profile)
                self.assertTrue(result['ok'],result)
            self.assertEqual(self.sql(f"SELECT COUNT(*),COUNT(DISTINCT pid),COUNT(DISTINCT record_id) FROM boghrat_patient_source_ids WHERE account_key='{account}'"),'2\t2\t2')
            self.assertEqual(self.sql(f"SELECT COUNT(*) FROM import_checkpoints WHERE run_id={n} AND status='complete'"),'2')
            self.assertEqual(self.sql(f"SELECT processed,saved FROM import_runs WHERE id={n}"),'2\t2')
    def test_legacy_replay_preserves_native_chart(self):
        n=87;identifier='fixture-legacy-panel'
        context=self.browser.new_context(offline=True,accept_downloads=True)
        self.addCleanup(context.close)
        page=context.new_page()
        html=base.fixture(n).replace('<tr><td>1','<tr ng-repeat="item in patients track by item.id"><td>1')
        html=html.replace('کد نوبت: 101','کد نوبت: 871').replace('کد نوبت: 102','کد نوبت: 872')
        html+='<script>window.angular={element:e=>({scope:()=>e.matches("tr")?{item:{id:"fixture-legacy-panel"}}:{patient:{id:"fixture-legacy-panel"}}})};</script>'
        page.route('**/*',lambda route:route.fulfill(body=html,content_type='text/html; charset=utf-8'))
        page.goto(base.SOURCE)
        account=hashlib.sha256(f"browser-fixture-{n}".encode()).hexdigest()
        with self.browser_run(n):
            oldkey,result=self.observed_import(page,{'source_url':base.SOURCE})
            self.assertEqual(result,'')
            worker.checkpoint('checkpoint_finish',oldkey,1,0)
        oldrecord=self.sql(f"SELECT id,pid FROM import_records WHERE account_key='{account}'")
        next_run=88
        self.sql(f"UPDATE import_runs SET status='paused' WHERE id={n}; INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,storage_mb,created_by) VALUES({next_run},'{account}','running',0,100,0,9); INSERT INTO boghrat_source_id_runs VALUES({next_run},1,NOW())")
        self.addCleanup(self.sql,f"UPDATE import_runs SET status='paused' WHERE id={next_run}")
        page.reload()
        with patch.object(worker,'RUN',next_run), patch.object(worker,'scan_patient_media',side_effect=self.complete_empty_media_scans):
            self.assertTrue(worker.bridge('source_id_snapshot',run_id=next_run,ids=[identifier])['ok'])
            snapshot=worker._page_snapshot(page)
            cells=worker._row_cells(page,0)
            p,personal,_=worker._read_profile_tabs(page,0,cells,open_history=False,complete_menu=True)
            profile=worker._mobile_profile(personal,cells)
            check_panel(worker,p,identifier)
            worker._close_verified_profile(page,p,0,cells)
            canonical=key(account,identifier);rowhash=worker._identity_hash([identifier,*snapshot[0]])
            proof=dict(source_id=identifier,page_ids=(identifier,),canonical=canonical,row_hash=rowhash,row_key=base.row_identity(cells)[0],profile=profile)
            self.assertTrue(worker.bridge('source_id_observe',run_id=next_run,ordinal=1,source_id=identifier,profile=profile,row_hash=rowhash)['ok'])
            worker.checkpoint('checkpoint_begin',canonical,1,0)
            self.assertEqual(worker.import_record(page,{'source_url':base.SOURCE},self.storage,1,0,cells,False,proof=proof,expected_page=snapshot),'')
            self.assertEqual(self.sql(f"SELECT record_id,pid FROM boghrat_patient_source_ids WHERE account_key='{account}'"),oldrecord)
            self.assertEqual(self.sql(f"SELECT id,pid FROM import_records WHERE account_key='{account}'"),oldrecord)
            self.assertEqual(self.sql(f"SELECT processed,saved,duplicates FROM import_runs WHERE id={next_run}"),'1\t0\t1')
            self.assertEqual(self.sql(f"SELECT COUNT(*) FROM boghrat_appointment_identity WHERE account_key='{account}'"),'2')

    def test_source_practitioner_role_and_clinic_are_not_import_gates(self):
        n=89
        identifier='fixture-source-role-clinic'
        context=self.browser.new_context(offline=True,accept_downloads=True)
        self.addCleanup(context.close)
        page=context.new_page()
        html=base.fixture(n).replace('<tr><td>1','<tr ng-repeat="item in patients track by item.id"><td>1')
        html=html.replace('assignment_ind Synthetic Therapist','assignment_ind Imported Clinician')
        html=html.replace('درمانگر: Synthetic Therapist','پزشک: Imported Doctor')
        html+='<script>window.angular={element:e=>({scope:()=>e.matches("tr")?{item:{id:"fixture-source-role-clinic"}}:{patient:{id:"fixture-source-role-clinic"}}})};</script>'
        page.route('**/*',lambda route:route.fulfill(body=html,content_type='text/html; charset=utf-8'))
        page.goto(base.SOURCE)
        self.addCleanup(self.sql,"UPDATE import_connections SET clinic_name='Fixture' WHERE id=1")
        self.sql("UPDATE import_connections SET clinic_name='Unmapped Source Clinic' WHERE id=1")
        with (patch.object(worker,'RUN',n),
              patch.object(worker,'scan_patient_media',side_effect=self.complete_empty_media_scans),
              patch.dict(os.environ,{'MASIHA_BOOTSTRAP_SOURCE_CATALOG':'1'})):
            account=self.start_fixture(n,[identifier])
            snapshot=worker._page_snapshot(page)
            cells=worker._row_cells(page,0)
            profile_panel,personal,_=worker._read_profile_tabs(page,0,cells,open_history=False,complete_menu=True)
            profile=worker._mobile_profile(personal,cells)
            check_panel(worker,profile_panel,identifier)
            worker._close_verified_profile(page,profile_panel,0,cells)
            canonical=key(account,identifier)
            rowhash=worker._identity_hash([identifier,*snapshot[0]])
            proof=dict(source_id=identifier,page_ids=(identifier,),canonical=canonical,row_hash=rowhash,
                       row_key=base.row_identity(cells)[0],profile=profile)
            self.assertTrue(worker.bridge('source_id_observe',run_id=n,ordinal=1,source_id=identifier,
                                          profile=profile,row_hash=rowhash)['ok'])
            worker.checkpoint('checkpoint_begin',canonical,1,0)
            clinic_count_before=self.sql("SELECT COUNT(*) FROM clinics")
            result=worker.import_record(page,{'source_url':base.SOURCE},self.storage,1,0,cells,False,
                                        proof=proof,expected_page=snapshot)
            self.assertEqual(result,'')
            self.assertEqual(self.sql("SELECT COUNT(*) FROM clinics"),clinic_count_before)
            self.assertEqual(self.sql(f"SELECT COUNT(DISTINCT s.clinic_id) FROM physio_sessions s JOIN boghrat_appointment_identity a ON a.session_id=s.id WHERE a.account_key='{account}'"),'1')
            self.assertEqual(self.sql(f"SELECT MIN(s.clinic_id) FROM physio_sessions s JOIN boghrat_appointment_identity a ON a.session_id=s.id WHERE a.account_key='{account}'"),'1')
            self.assertEqual(self.sql("SELECT COUNT(*) FROM staff WHERE name IN ('Imported Clinician','Imported Doctor') AND role='therapist' AND active=0 AND deleted=0"),'2')
            self.assertEqual(self.sql(f"SELECT GROUP_CONCAT(CONCAT(appointment_code,':',COALESCE(source_practitioner_role,'')) ORDER BY appointment_code SEPARATOR '|') FROM boghrat_appointment_identity WHERE account_key='{account}'"),'101:|102:doctor')
            self.assertEqual(self.sql(f"SELECT status FROM import_checkpoints WHERE run_id={n} AND source_key='{canonical}'"),'complete')

    def test_verified_browser_import(self):
        n=86;identifier='fixture-source-panel'
        context=self.browser.new_context(offline=True,accept_downloads=True)
        self.addCleanup(context.close)
        page=context.new_page()
        html=base.fixture(n).replace('<tr><td>1','<tr ng-repeat="item in patients track by item.id"><td>1')
        html=html.replace('کد نوبت: 101','کد نوبت: 861').replace('کد نوبت: 102','کد نوبت: 862')
        html+='<script>window.angular={element:e=>({scope:()=>e.matches("tr")?{item:{id:"fixture-source-panel"}}:{patient:{id:"fixture-source-panel"}}})};</script>'
        page.route('**/*',lambda route:route.fulfill(body=html,content_type='text/html; charset=utf-8'))
        page.goto(base.SOURCE)
        with patch.object(worker,'RUN',n), patch.object(worker,'scan_patient_media',side_effect=self.complete_empty_media_scans):
            account=self.start_fixture(n,[identifier])
            snapshot=worker._page_snapshot(page)
            cells=worker._row_cells(page,0)
            p,personal,_=worker._read_profile_tabs(page,0,cells,open_history=False,complete_menu=True)
            profile=worker._mobile_profile(personal,cells)
            check_panel(worker,p,identifier)
            with self.assertRaises(worker.Stop):check_panel(worker,p,'another-fixture')
            worker._close_verified_profile(page,p,0,cells)
            canonical=key(account,identifier);rowhash=worker._identity_hash([identifier,*snapshot[0]])
            proof=dict(source_id=identifier,page_ids=(identifier,),canonical=canonical,row_hash=rowhash,row_key=base.row_identity(cells)[0],profile=profile)
            check_row(worker,page,0,proof)
            self.assertTrue(worker.bridge('source_id_observe',run_id=n,ordinal=1,source_id=identifier,profile=profile,row_hash=rowhash)['ok'])
            worker.checkpoint('checkpoint_begin',canonical,1,0)
            result=worker.import_record(page,{'source_url':base.SOURCE},self.storage,1,0,cells,False,proof=proof,expected_page=snapshot)
            self.assertEqual(result,'')
            self.assertEqual(self.sql(f"SELECT COUNT(*) FROM boghrat_patient_source_ids WHERE account_key='{account}'"),'1')
            self.assertEqual(self.sql(f"SELECT status FROM import_checkpoints WHERE run_id={n}"),'complete')
            self.assertEqual(self.sql(f"SELECT COUNT(*) FROM boghrat_appointment_identity WHERE account_key='{account}'"),'2')
