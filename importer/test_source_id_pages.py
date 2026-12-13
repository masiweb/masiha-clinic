import unittest
from unittest.mock import patch,Mock
import worker
import source_id_worker as sid
from test_source_id_integration import SourceIdIntegration
from parser import extract_history_summary

class PageRegistration(SourceIdIntegration):
    def test_page_registration_atomic_and_incremental(self):
        n=89
        self.sql(f"INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,storage_mb,created_by) VALUES({n},SHA2('page-fixture',256),'running',0,12,0,9)")
        self.sql(f"INSERT INTO boghrat_source_id_runs(run_id,target_count) VALUES({n},12)")
        self.addCleanup(self.sql,f"UPDATE import_runs SET status='paused' WHERE id={n}")
        def op(name,**kw):return worker.bridge(name,run_id=n,**kw)
        first=[f'p{i}' for i in range(10)]
        self.assertEqual(op('source_id_page',page=2,ids=['x','y'])['error'],'source_id_page_gap')
        self.assertTrue(op('source_id_page',page=1,ids=first)['ok'])
        self.assertTrue(op('source_id_page',page=1,ids=first)['existing'])
        self.assertEqual(op('source_id_page',page=1,ids=list(reversed(first)))['error'],'source_id_list_changed')
        self.assertEqual(int(op('source_id_progress')['progress']['captured']),10)
        self.assertEqual(op('source_id_page',page=2,ids=['p0','y'])['error'],'source_id_duplicate_across_pages')
        self.assertEqual(int(op('source_id_progress')['progress']['captured']),10)
        self.assertTrue(op('source_id_hold',ordinal=1,source_id='p0',error_code='readiness_timeout_history_balance_filter')['ok'])
        self.assertTrue(op('source_id_page',page=2,ids=['x','y'])['ok'])
        self.assertEqual(len(op('source_id_targets',page=2)['targets']),2)
        stats=op('source_id_progress')['progress']
        self.assertEqual((int(stats['captured']),int(stats['held']),int(stats['first_open'])),(12,1,1))

class RecordQueue(unittest.TestCase):
    def test_held_record_does_not_stop_next_page(self):
        count=20;targets={};events=[]
        w=Mock(wraps=worker)
        w.RUN=99;w.Stop=worker.Stop;w.ReadinessTimeout=worker.ReadinessTimeout
        w.require_running=Mock();w._open_reception=Mock(return_value=True)
        w._page_snapshot=Mock(return_value=tuple(('row',) for i in range(10)))
        w._row_cells=Mock(return_value=['1','sample','x','y','z',''])
        w.patient_rows=Mock();w._read_profile_tabs=Mock(return_value=(Mock(),'fixture',[]))
        w._mobile_profile=Mock(return_value={'name':'Fixture','mobile':'09100000000','national':''})
        w._close_verified_profile=Mock();w.row_identity=Mock(return_value=('rowkey',))
        w.checkpoint=Mock();w.wait_to_retry=Mock();w._guard_previous_name_keys=Mock()
        def ids(n):return tuple('id%d'%i for i in range((n-1)*10+1,n*10+1))
        def bridge(op,**kw):
            if op=='source_id_progress':
                return {'ok':True,'count':count,'progress':{'captured':len(targets),'completed':sum(t['status']=='complete' for t in targets.values()),'first_open':next((i for i,t in targets.items() if t['status']!='complete'),None)}}
            if op=='source_id_page':
                n=kw['page'];events.append(('page',n))
                for i,x in enumerate(kw['ids'],(n-1)*10+1):targets[i]={'ordinal':i,'source_id':x,'source_key':sid.key('a'*64,x),'status':None,'record_id':None,'finance_status':None,'error_code':None}
            elif op=='source_id_targets':
                n=kw['page'];return {'ok':True,'targets':[t for i,t in targets.items() if (i-1)//10+1==n]}
            elif op=='source_id_hold':
                targets[kw['ordinal']]['status']='incomplete';events.append(('hold',kw['ordinal']))
            return {'ok':True}
        w.bridge=Mock(side_effect=bridge)
        def save(page,c,storage,n,index,*args,**kw):
            ordinal=(n-1)*10+index+1
            if ordinal==5:raise worker.ReadinessTimeout('history_balance_filter')
            targets[ordinal].update(status='complete',record_id=ordinal);events.append(('saved',ordinal))
            return ''
        w.import_record=Mock(side_effect=save)
        with patch.object(sid,'list_page',side_effect=lambda w,p,n,*a:ids(n)),patch.object(sid,'check_panel'),patch.object(sid,'check_row'):
            with self.assertRaises(worker.Stop) as exc:sid.run_fixed(w,Mock(),{},None,{'account_key':'a'*64,'total_limit':count})
        self.assertEqual(exc.exception.code,'source_id_review_pending')
        self.assertLess(events.index(('saved',1)),events.index(('page',2)))
        self.assertLess(events.index(('hold',5)),events.index(('saved',6)))
        self.assertEqual(sum(t['status']=='complete' for t in targets.values()),19)
        self.assertEqual(w.wait_to_retry.call_count,3)

    def test_zero_snapshot_requires_real_evidence(self):
        fields={k:0 for k in worker._ZERO_FINANCE_FIELDS}
        def summary(s):return {'events':[],'transactions':[],'financial_summary':s}
        with patch('parser.extract_history_summary',return_value=summary(fields)):
            self.assertTrue(worker._history_verified_empty('fixture'))
        with patch('parser.extract_history_summary',return_value=summary({'difference_toman':0})):
            self.assertFalse(worker._history_verified_empty('fixture'))
        with patch('parser.extract_history_summary',return_value=summary(dict(fields,payments_toman=5))):
            self.assertFalse(worker._history_verified_empty('fixture'))
        self.assertTrue(sid.record_timeout(worker.ReadinessTimeout('history_balance_filter')))
        self.assertFalse(sid.record_timeout(worker.ReadinessTimeout('reception_page')))
