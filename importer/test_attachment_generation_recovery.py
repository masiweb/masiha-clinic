import unittest
from unittest.mock import patch, MagicMock, Mock
import parallel_pilot as pilot
import source_id_worker as sid
import worker as w

class AttachmentGenerationRecovery(unittest.TestCase):
    def assert_restart(self, fault, reason, restart='attachment_download_restart', checkpoint='timeline_download_unconfirmed'):
        account='test-account'; identifier='synthetic-id'; n=4; index=5; ordinal=36
        target={'index':index,'ordinal':ordinal,'source_id':identifier,
                'status':'pending','source_key':sid.key(account,identifier),
                'finance_status':'none','error_code':''}
        ids=tuple('row%d'%i for i in range(index))+(identifier,)
        fake=MagicMock()
        fake.Stop=w.Stop; fake.ReadinessTimeout=w.ReadinessTimeout; fake.RUN=3
        fake.page_number.return_value=n
        fake._ready_rows.return_value=True
        fake._page_snapshot.return_value=[['x'] for _ in ids]
        fake._row_cells.return_value=['x']
        fake.patient_rows.return_value.and_.return_value.count.return_value=1
        fake.patient_rows.return_value.nth.return_value.and_.return_value.count.return_value=1
        fake.uuid.uuid4.return_value.hex='marker'
        fake.time.monotonic.return_value=0
        fake._read_profile_tabs.return_value=(Mock(),Mock(),None)
        fake._mobile_profile.return_value={'name':'synthetic'}
        fake.row_identity.return_value=('row_key',)
        fake.bridge.return_value={'ok':True}
        fake.import_record.side_effect=fault
        def bridge(_w,op,**kw):
            return {'targets':[target]} if op=='source_id_live_page' else {'ok':True}
        with patch.object(sid,'row_ids',return_value=ids), \
             patch.object(sid,'bridge_ok',side_effect=bridge) as call, \
             patch.object(sid,'check_panel'),patch.object(sid,'check_row'):
            with self.assertRaises(w.Stop) as exc:
                sid.live_record(fake,MagicMock(),{},None,{'account_key':account},n,ids,target)
        self.assertEqual(exc.exception.code,restart)
        fake.import_record.assert_called_once()
        fake._open_reception.assert_not_called()
        holds=[c.kwargs for c in call.call_args_list if c.args[1]=='source_id_hold']
        self.assertEqual(len(holds),1)
        self.assertEqual((holds[0]['ordinal'],holds[0]['source_id'],holds[0]['page'],holds[0]['row']),(ordinal,identifier,n,index))
        self.assertEqual(holds[0]['error_code'],checkpoint)
        self.assertEqual(holds[0]['detail']['reason'],reason)
        self.assertEqual(holds[0]['detail']['section'],'coordinated_restart')

    def test_blocked_download_is_restarted(self):
        self.assert_restart(w.Stop('timeline_download_unconfirmed','blocked',{'reason':'multiple_download_signals'}),'multiple_download_signals')

    def test_ordinary_download_error_is_restarted(self):
        self.assert_restart(w.Stop('timeline_download_unconfirmed',detail={'reason':'download_event_timeout'}),'download_event_timeout')

    def test_local_retry_exhausted_is_restarted(self):
        fault=w.ReadinessTimeout('attachment_download_exhausted',4,5)
        fault.local_retry_exhausted=True
        self.assert_restart(fault,'local_retries_exhausted')

    def test_generation_requires_safe_clean_exit(self):
        for codes in (['attachment_download_restart'],['readiness_timeout','attachment_download_restart']):
            self.assertEqual(pilot.generation_retry(codes,'extract',True),'attachment_download_restart')
        for other in ('operator_pause','source_id_panel_mismatch','local_storage_error','attachment_source_edits_unconfirmed','media_file_too_large'):
            self.assertIsNone(pilot.generation_retry(['attachment_download_restart',other],'extract',True))
        self.assertIsNone(pilot.generation_retry(['attachment_download_restart'],'extract',False))
        self.assertIsNone(pilot.generation_retry(['attachment_download_restart'],'done',True))

    def test_exact_attachment_is_retried_first_and_repeated_failure_propagates(self):
        target={'ordinal':36,'source_id':'b','page_no':4,'row_no':1,'error_code':'timeline_download_unconfirmed'}
        rows=[{'row_no':0,'source_id':'a'},{'row_no':1,'source_id':'b'}]
        exact={'ordinal':36,'source_id':'b','index':1,'status':'incomplete'}
        page=Mock(); c={'source_url':'https://app.boghrat.com/'}; storage=Mock()
        with patch.object(pilot.s,'bridge_ok',side_effect=[{'target':target,'rows':rows},{'targets':[exact]}]), \
             patch.object(pilot,'page_ids_or_end',return_value=('a','b')), \
             patch.object(w,'_begin_image_capture'),patch.object(w,'_end_image_capture') as cleanup, \
             patch.object(pilot.s,'live_record',side_effect=w.Stop('attachment_download_restart')) as record:
            with self.assertRaises(w.Stop) as exc:
                pilot.resume_history_target(page,c,storage,{})
            self.assertEqual(exc.exception.code,'attachment_download_restart')
            record.assert_called_once_with(w,page,c,storage,{},4,('a','b'),exact)
            cleanup.assert_called_once()

if __name__=='__main__':unittest.main()
