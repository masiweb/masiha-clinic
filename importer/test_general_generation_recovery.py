import unittest
from unittest.mock import Mock, patch
import parallel_pilot as pilot
import worker as w
import test_attachment_generation_recovery as attachment_tests

def make_rows(pages, pending=(), restart=()):
    return [{'page_no':n,'row_no':row,'source_id':f'id_{n}_{row}',
             'status':'incomplete' if n in pending and row==3 else 'complete',
             'restart': n in restart and row==3}
            for n in range(1,pages+1) for row in range(10)]

class GeneralGenerationRecovery(unittest.TestCase):
    def test_profile_photo_failure_has_durable_checkpoint(self):
        attachment_tests.AttachmentGenerationRecovery().assert_restart(
            w.Stop('profile_photo_not_ready'),'profile_photo_not_ready',
            restart='record_generation_restart',checkpoint='profile_photo_not_ready')

    def test_record_readiness_failure_is_restarted(self):
        attachment_tests.AttachmentGenerationRecovery().assert_restart(
            w.ReadinessTimeout('personal_tab',4,5),'readiness_timeout_personal_tab',
            restart='record_generation_restart',checkpoint='readiness_timeout_personal_tab')

    def test_technical_failures_recover_but_security_does_not(self):
        for reason in ('runtime_error','worker_process_exit','memory_guard','browser_transport_retry','record_generation_restart'):
            self.assertEqual(pilot.generation_retry([reason],'extract',True),reason)
        self.assertEqual(pilot.generation_retry(['profile_photo_not_ready'],'extract',True),'record_generation_restart')
        self.assertEqual(pilot.generation_retry(['record_generation_restart','source_id_list_changed'],'extract',True),'source_id_list_changed')
        for reason in ('operator_pause','total_limit','human_verification','manual_login_required','clinic_mismatch',
                       'source_id_panel_mismatch','local_storage_error','attachment_source_edits_unconfirmed',
                       'media_file_too_large','timeline_attachment_ownership_unconfirmed','unknown_error'):
            self.assertIsNone(pilot.generation_retry(['record_generation_restart',reason],'extract',True))
        self.assertIsNone(pilot.generation_retry(['record_generation_restart'],'extract',False))

    def test_pending_pages_get_all_initial_workers_not_one_record_gate(self):
        plan=pilot.recovery_plan(make_rows(19,(13,15,16,17,18,19),(16,)),0,6)
        self.assertEqual([x[0] for x in plan['plan']],[16,13,15,17,18,19])
        self.assertEqual(plan['schedule']['admitted'],190)
        self.assertEqual(plan['schedule']['admit_next'],20)
        self.assertEqual(plan['schedule']['next_page'],20)
        self.assertEqual(len(plan['expected']),19)
        self.assertEqual(len(plan['seen']),190)

    def test_pending_backlog_and_new_pages_assigned_without_skips(self):
        plan=pilot.recovery_plan(make_rows(4,(1,2,3,4),(3,)),0,2)
        self.assertEqual([x[0] for x in plan['plan']],[3,1])
        self.assertEqual([x[0] for x in plan['backlog']],[2,4])
        self.assertEqual(plan['schedule']['next_page'],5)
        plan=pilot.recovery_plan(make_rows(4,(3,),(3,)),0,3)
        self.assertEqual([x[0] for x in plan['plan']],[3,5,6])
        self.assertEqual(plan['schedule']['next_page'],7)

    def test_reject_incomplete_or_duplicate_durable_layout(self):
        rows=make_rows(3,(2,))
        self.assertIsNone(pilot.recovery_plan(rows[:15],0,6))
        self.assertIsNone(pilot.recovery_plan(rows[:10]+rows[20:],0,6))
        rows[10]['source_id']=rows[0]['source_id']
        self.assertIsNone(pilot.recovery_plan(rows,0,6))

    def test_finite_cap_does_not_admit_new_ids(self):
        plan=pilot.recovery_plan(make_rows(2,(2,)),20,6)
        self.assertEqual(plan['plan'],[(2,0,10)])
        self.assertEqual(plan['schedule']['admitted'],20)
        self.assertEqual(plan['schedule']['end_page'],2)

if __name__=='__main__':unittest.main()
