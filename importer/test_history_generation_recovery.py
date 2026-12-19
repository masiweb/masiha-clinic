import unittest
from unittest.mock import patch, Mock
import parallel_pilot as pilot
import worker as w

class HistoryGenerationRecovery(unittest.TestCase):
    def test_coordinated_restart_requires_clean_exit(self):
        self.assertEqual(pilot.generation_retry(['history_tab_restart'],'extract',True),'history_tab_restart')
        self.assertEqual(pilot.generation_retry(['readiness_timeout','history_tab_restart'],'extract',True),'history_tab_restart')
        self.assertEqual(pilot.generation_retry(['history_tab_restart','runtime_error'],'extract',True),'history_tab_restart')
        self.assertIsNone(pilot.generation_retry(['history_tab_restart'],'extract',False))
        self.assertIsNone(pilot.generation_retry(['history_tab_restart'],'done',True))

    def test_exact_durable_candidate_is_retried_first(self):
        target={'ordinal':15,'source_id':'b','page_no':2,'row_no':1}
        rows=[{'row_no':0,'source_id':'a'},{'row_no':1,'source_id':'b'}]
        exact={'ordinal':15,'source_id':'b','index':1,'status':'incomplete'}
        page=Mock();c={'source_url':'https://app.boghrat.com/'};storage=Mock();r={}
        with patch.object(pilot.s,'bridge_ok',side_effect=[{'target':target,'rows':rows},{'targets':[exact]}]), \
             patch.object(pilot,'page_ids_or_end',return_value=('a','b')), \
             patch.object(w,'_begin_image_capture'),patch.object(w,'_end_image_capture'), \
             patch.object(pilot.s,'live_record') as record:
            self.assertTrue(pilot.resume_history_target(page,c,storage,r))
            record.assert_called_once_with(w,page,c,storage,r,2,('a','b'),exact)

    def test_shifted_page_cannot_replay_wrong_patient(self):
        target={'ordinal':15,'source_id':'b','page_no':2,'row_no':1}
        rows=[{'row_no':0,'source_id':'a'},{'row_no':1,'source_id':'b'}]
        with patch.object(pilot.s,'bridge_ok',return_value={'target':target,'rows':rows}) as bridge, \
             patch.object(pilot,'page_ids_or_end',return_value=('a','other')), \
             patch.object(pilot.s,'live_record') as record:
            self.assertFalse(pilot.resume_history_target(Mock(),{},None,{}))
            bridge.assert_called_once()
            record.assert_not_called()

    def test_repeat_history_timeout_propagates_for_another_fresh_generation(self):
        target={'ordinal':15,'source_id':'b','page_no':2,'row_no':1}
        rows=[{'row_no':0,'source_id':'a'},{'row_no':1,'source_id':'b'}]
        exact={'ordinal':15,'source_id':'b','index':1,'status':'incomplete'}
        with patch.object(pilot.s,'bridge_ok',side_effect=[{'target':target,'rows':rows},{'targets':[exact]}]), \
             patch.object(pilot,'page_ids_or_end',return_value=('a','b')), \
             patch.object(w,'_begin_image_capture'),patch.object(w,'_end_image_capture') as cleanup, \
             patch.object(pilot.s,'live_record',side_effect=w.Stop('history_tab_restart','error')):
            with self.assertRaises(w.Stop) as error:
                pilot.resume_history_target(Mock(),{'source_url':'https://app.boghrat.com/'},None,{})
            self.assertEqual(error.exception.code,'history_tab_restart')
            cleanup.assert_called_once()

if __name__=='__main__':unittest.main()
