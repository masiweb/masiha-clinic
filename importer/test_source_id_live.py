"""Synthetic isolated tests: live row movements, identity gates, quotas."""
import hashlib
import unittest
from unittest.mock import patch, Mock
import worker
import source_id_worker as sid
from test_source_id_integration import SourceIdIntegration
from test_timeline_v2_integration import ROOT, SOURCE

class LiveDB(SourceIdIntegration):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.sql((ROOT/'importer/source_id_live_schema.sql').read_text())
    def start_live(self,n,count):
        account=hashlib.sha256(f"live-fixture-{n}".encode()).hexdigest()
        self.sql(f"INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,storage_mb,created_by) VALUES({n},'{account}','running',0,{count},0,9)")
        self.sql(f"INSERT INTO boghrat_source_id_runs(run_id,target_count) VALUES({n},{count})")
        self.addCleanup(self.sql,f"UPDATE import_runs SET status='paused' WHERE id={n}")
        return account
    def test_move_preserve_complete_and_reject_wrong_location(self):
        n=91;account=self.start_live(n,3)
        def op(name,**kw):return worker.bridge(name,run_id=n,**kw)
        profile=dict(name='Synthetic Twins',mobile='09100000091',national='')
        with patch.object(worker,'RUN',n):
            self.assertTrue(op('source_id_snapshot',ids=['a','b','c'])['ok'])
            self.assertTrue(self.write_fixture(n,account,1,'a',profile)['ok'])
            self.assertTrue(op('source_id_live_init')['ok'])
            self.assertEqual(int(op('source_id_live_progress')['progress']['captured']),1)
            rows=op('source_id_live_page',page=1,ids=['new','a','b'])['targets']
            self.assertEqual([x['source_id'] for x in rows],['new','a','b'])
            self.assertEqual(rows[1]['status'],'complete')
            self.assertEqual(int(rows[1]['index']),1)
            self.assertEqual(int(op('source_id_live_progress')['progress']['captured']),3)
            self.assertEqual(len(op('source_id_live_page',page=2,ids=['c','b'])['targets']),1)
            target=op('source_id_live_page',page=3,ids=['b','c'])['targets'][0]
            self.assertEqual(target['source_id'],'b')
            loc=dict(ordinal=int(target['ordinal']),source_id='b',page=3,row=0)
            rowhash=hashlib.sha256(b'b').hexdigest()
            self.assertEqual(op('source_id_observe',**dict(loc,page=2),profile=profile,row_hash=rowhash)['error'],'source_id_list_changed')
            self.assertTrue(op('source_id_observe',**loc,profile=profile,row_hash=rowhash)['ok'])
            key=sid.key(account,'b')
            worker.checkpoint('checkpoint_begin',key,3,0)
            identity=dict(source_key=key,name=profile['name'],mobile=profile['mobile'],national_id='',page=3,row=0,profile=dict(mobile=profile['mobile'],national_id=''))
            args=dict(revisit=False,appointments=[],transactions=[],snapshot={},forms=[],files=[],source_id_proof=dict(source_id='b',row_hash=rowhash))
            bad=op('timeline_save',identity=dict(identity,page=2),**args)
            self.assertEqual(bad['error'],'source_id_unconfirmed')
            good=op('timeline_save',identity=identity,**args)
            self.assertTrue(good['ok'],good)
            self.complete_empty_media_scans(None,good['record_id'],key,SOURCE,self.storage)
            worker.checkpoint('checkpoint_finish',key,3,0,new_record=bool(good.get('new_record')))
            self.assertEqual(self.sql(f"SELECT COUNT(DISTINCT pid) FROM boghrat_patient_source_ids WHERE account_key='{account}'"),'2')
            self.assertEqual(int(op('source_id_live_progress')['progress']['completed']),2)
            self.assertEqual(int(op('source_id_live_progress')['progress']['captured']),3)
            self.assertEqual(self.sql(f"SELECT COUNT(*) FROM boghrat_source_id_targets WHERE run_id={n}"),'4')
            # Repeated appearances do not increment the counters.
            self.assertEqual(op('source_id_live_page',page=4,ids=['a','b'])['targets'][1]['status'],'complete')
            self.assertEqual(self.sql(f"SELECT processed,saved FROM import_runs WHERE id={n}"),'2\t2')
    def test_live_queue_and_cross_page_overlap(self):
        n=92;self.start_live(n,3)
        def op(name,**kw):return worker.bridge(name,run_id=n,**kw)
        self.assertTrue(op('source_id_live_init')['ok'])
        a=op('source_id_live_page',page=1,ids=['x','y'])['targets'][0]
        self.assertTrue(op('source_id_hold',ordinal=a['ordinal'],source_id='x',page=1,row=0,error_code='readiness_timeout_history_balance_filter')['ok'])
        r=op('source_id_live_page',page=2,ids=['x','z','extra'])
        self.assertEqual([t['source_id'] for t in r['targets']],['x','z'])
        self.assertEqual(r['targets'][0]['status'],'incomplete')
        self.assertEqual(int(op('source_id_live_progress')['progress']['held']),1)
        self.assertEqual(int(op('source_id_live_progress')['progress']['captured']),3)

class LiveTraversal(unittest.TestCase):
    def test_rescan_moved_page_without_duplication(self):
        w=Mock(wraps=worker);w.RUN=99;w.Stop=worker.Stop;w.ReadinessTimeout=worker.ReadinessTimeout
        w.require_running=Mock();w._open_reception=Mock(return_value=True)
        targets={};events=[]
        pages={1:('a','b'),2:('c','d')}
        count=4
        def bridge(op,**kw):
            if op=='source_id_live_init':return {'ok':True,'count':count}
            if op=='source_id_live_progress':
                return {'ok':True,'progress':{'captured':len(targets),'completed':sum(t['status']=='complete' for t in targets.values())}}
            if op=='source_id_live_page':
                n=kw['page'];events.append(('page',n));rows=[]
                for idx,x in enumerate(kw['ids']):
                    if x not in targets:
                        if len(targets)>=count:continue
                        targets[x]={'source_id':x,'status':None}
                    rows.append(dict(targets[x],index=idx))
                return {'ok':True,'targets':rows,'captured':len(targets)}
            raise AssertionError(op)
        w.bridge=Mock(side_effect=bridge)
        moved=False
        def record(w,p,c,storage,r,n,ids,target):
            nonlocal moved
            x=target['source_id']
            if x=='b' and not moved:
                moved=True;pages[1]=('new','a');pages[2]=('b','c');pages[3]=('d',)
                raise worker.Stop('source_id_list_changed','blocked')
            self.assertEqual(pages[n][target['index']],x)
            targets[x]['status']='complete';events.append(('saved',x))
        with patch.object(sid,'live_list',side_effect=lambda w,p,n:pages.get(n,('d',))),patch.object(sid,'live_record',side_effect=record):
            with self.assertRaises(worker.Stop) as exc:sid.run(w,Mock(),{},None,{'total_limit':count})
        self.assertEqual(exc.exception.code,'source_id_target_complete')
        self.assertEqual({x for kind,x in events if kind=='saved'},{'a','b','new','c'})
        self.assertEqual(sum(kind=='saved' for kind,x in events),4)
        self.assertLess(events.index(('saved','new')),events.index(('page',2)))
