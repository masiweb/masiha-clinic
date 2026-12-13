"""Contract checks with real PHP IPC and private MariaDB/Nginx/FPM."""
import threading
import unittest
from unittest.mock import patch

import parallel_pilot as parallel
import source_id_worker as source_id
import staging_auth
import test_timeline_v2_integration as integration
import worker
from test_isolated_engine import FIXTURE, URL


class StagingIntegrated(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = integration.TimelineIntegration
        cls.addClassCleanup(cls.fixture.doClassCleanups)
        cls.fixture.setUpClass()

    def test_https_authorization(self):
        f = self.fixture
        f.sql("""INSERT INTO staff(id,username,name,password_hash,role,active) VALUES
          (91,'fixture-admin','Synthetic Admin','none','admin',1),
          (92,'fixture-disabled','Synthetic Disabled','none','admin',0)""")
        staging_auth.verify_auth(f.root/"authorization", f.root/"config.php",
                                 integration.ROOT/"deployment/import-browser/nginx.conf")

    def test_parallel_admission_preserves_contaminated_checkpoint(self):
        f = self.fixture
        account = "d" * 64
        source = "synthetic-parallel-id"
        canonical = source_id.key(account, source)
        f.sql(f"""INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,storage_mb,created_by)
                  VALUES(61,'{account}','paused',0,1,0,9),(62,'{account}','running',0,1,0,9);
                  INSERT INTO boghrat_source_id_runs(run_id,target_count) VALUES(62,1);""")
        context = f.browser.new_context(service_workers="block")
        self.addCleanup(context.close)
        html = FIXTURE.replace('<tr>', '<tr ng-repeat="item in patients track by item.id">') + """
          <script>window.angular={element:()=>({scope:()=>({item:{id:'synthetic-parallel-id'}})})}</script>"""
        context.route("**/*", lambda route: route.fulfill(body=html, content_type="text/html; charset=utf-8")
                      if route.request.url == URL else route.abort())
        page = context.new_page()
        page.goto(URL)
        cells = worker._row_cells(page, 0)
        raw = page.locator("tr > td").nth(1).inner_text().strip()
        legacy = worker.row_identity((cells[0], raw, *cells[2:]))[0]
        self.assertNotEqual(legacy, worker.row_identity(cells)[0])
        f.sql(f"""INSERT INTO import_checkpoints(run_id,source_key,page_no,row_no,status,counted,error_code)
                  VALUES(61,'{legacy}',1,0,'incomplete',0,'profile_identity_mismatch')""")
        ids = (source,)
        run = {"account_key": account}
        lock = threading.RLock()
        with patch.object(worker, "RUN", 62):
            self.assertTrue(worker.bridge("source_id_live_init", run_id=62)["ok"])
            expected, seen, schedule = {}, {}, parallel.initial_schedule(1, 1)
            self.assertTrue(parallel.admit_page(1, ids, expected, seen, schedule, lock, worker.require_running))
            parallel.verify_page(1, ids, expected, schedule, lock)
            target = worker.bridge("source_id_live_page", run_id=62, page=1, ids=list(ids))["targets"][0]
            with patch.object(worker, "_open_reception", return_value=True):
                source_id.live_record(worker, page, {"source_url": URL}, f.storage, run, 1, ids, target)
            self.assertTrue(worker.bridge("legacy_name_state", run_id=62, keys=[legacy])["found"])
            self.assertFalse(worker.bridge("legacy_name_state", run_id=1, keys=[legacy])["found"])
        self.assertEqual(f.sql("SELECT status,counted,error_code FROM import_checkpoints WHERE run_id=61"),
                         "incomplete\t0\tprofile_identity_mismatch")
        self.assertEqual(f.sql(f"SELECT error_code FROM import_checkpoints WHERE run_id=62 AND source_key='{canonical}'"),
                         "legacy_patient_name_key_review")
        self.assertEqual(f.sql(f"SELECT COUNT(*) FROM import_records WHERE account_key='{account}'"), "0")


    def test_conflicting_dialog_header_holds_exact_source_id_without_saving(self):
        f = self.fixture
        account = "e" * 64
        identifier = "synthetic-conflicting-profile"
        canonical = source_id.key(account, identifier)
        f.sql(f"""INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,storage_mb,created_by)
                  VALUES(63,'{account}','running',0,1,0,9);
                  INSERT INTO boghrat_source_id_runs(run_id,target_count) VALUES(63,1);""")
        context = f.browser.new_context(service_workers="block")
        self.addCleanup(context.close)
        html = ('<md-select aria-label="appClinic: Fixture">Fixture</md-select>' +
                FIXTURE.replace('<tr>', '<tr ng-repeat="item in patients track by item.id">')).replace(
            'نام بیمار: بیمار مصنوعی<br>موبایل: 09000000001',
            '<div class="gray" style="padding: 1em;">'
            '<b class="font-12x darkMustard ng-binding">خانم نام دیگر</b>'
            '<div class="infoBox">موبایل: 09000000001</div></div>')
        html += """<script>window.angular={element:node=>({scope:()=>node.matches('tr')
                   ? {item:{id:'synthetic-conflicting-profile'}} : {patient:{id:'synthetic-conflicting-profile'}}})}</script>"""
        context.route("**/*", lambda route: route.fulfill(body=html, content_type="text/html; charset=utf-8")
                      if route.request.url == URL else route.abort())
        page = context.new_page()
        page.goto(URL)
        ids = (identifier,)
        with patch.object(worker, "RUN", 63), patch.object(worker, "PERSONAL_TAB_READINESS_SECONDS", .8):
            self.assertTrue(worker.bridge("source_id_live_init", run_id=63)["ok"])
            target = worker.bridge("source_id_live_page", run_id=63, page=1, ids=list(ids))["targets"][0]
            source_id.live_record(worker, page, {"source_url": URL, "clinic_name": "Fixture"},
                                  f.storage, {"account_key": account}, 1, ids, target)
        self.assertEqual(f.sql(f"SELECT status,counted,error_code FROM import_checkpoints WHERE run_id=63 AND source_key='{canonical}'"),
                         "incomplete\t0\tprofile_name_conflict")
        self.assertEqual(f.sql(f"SELECT COUNT(*) FROM import_records WHERE account_key='{account}'"), "0")
        self.assertEqual(f.sql("SELECT processed,saved FROM import_runs WHERE id=63"), "0\t0")

    def test_spawned_parallel_coordinator(self):
        from staging_parallel import verify_parallel
        verify_parallel(self.fixture, integration.ROOT/"importer", self.fixture.chromium_executable)


if __name__ == "__main__":
    unittest.main(verbosity=2)
