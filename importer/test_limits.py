"""Run the PHP bridge with a synthetic bootstrap and disposable media."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


BOOTSTRAP = r"""<?php
$fixture=json_decode(getenv('LIMIT_FIXTURE'),true);
$config=['storage'=>$fixture['storage']];
$db=new class {
    private bool $active=false;
    function beginTransaction(){ $this->active=true; }
    function commit(){ $this->active=false; }
    function rollBack(){ $this->active=false; }
    function inTransaction(){ return $this->active; }
    function lastInsertId(){ return 1; }
};
class MasihaOtp { static function digits($value){ return $value; } }
function setting($key,$default){ return $key==='import_auto_register'?'1':$default; }
function q($sql,$args=[]){
    global $fixture;
    $value=match(true){
        str_starts_with($sql,'SELECT * FROM import_runs') => $fixture['run'],
        str_starts_with($sql,'SELECT * FROM import_connections') => $fixture['connection'],
        str_starts_with($sql,'SELECT COUNT(*) n') => ['n'=>0,'bytes'=>0,'verified'=>0,'linked'=>0,'images'=>0],
        str_contains($sql,'SUM(m.status=') => ['staged'=>0,'errors'=>0],
        str_contains($sql,"SUM(status='pending')") => ['pending'=>0,'retrying'=>0,'resolved'=>0],
        str_contains($sql,"TABLE_NAME='boghrat_source_id_runs'") => 1,
        str_starts_with($sql,'SELECT target_count FROM boghrat_source_id_runs') => 0,
        str_starts_with($sql,'SELECT id FROM import_records WHERE run_id') => $fixture['counted'],
        str_starts_with($sql,'SELECT counted') => $fixture['counted'],
        str_starts_with($sql,'SELECT id,counted,status') =>
            ['id'=>1,'counted'=>$fixture['counted'],'status'=>'pending'],
        str_contains($sql,' wait_seconds,') => $fixture['quota'],
        str_starts_with($sql,'SELECT (SELECT COALESCE(SUM(bytes)') => $fixture['used'],
        str_starts_with($sql,'SELECT id,pid,source_key') => ['id'=>1,'pid'=>0],
        str_starts_with($sql,'SELECT document_id,status') => ['document_id'=>null,'status'=>'stored'],
        default => false,
    };
    if(str_contains($sql,'attempts=attempts+1') && $args[0]!==5)
        throw new RuntimeException('unexpected_delay');
    if(str_starts_with($sql,'UPDATE import_connections SET login_url'))
        echo json_encode(array_slice($args,4,4));
    if(str_starts_with($sql,"UPDATE import_runs SET status='running',not_before=NOW(),hourly_limit"))
        echo json_encode(array_slice($args,0,4));
    return new class($value) {
        function __construct(private mixed $value){}
        function fetch(){ return $this->value; }
        function fetchAll(){ return []; }
        function fetchColumn(){ return $this->value; }
    };
}
"""


APP_FIXTURE = r"""<?php
namespace Synthetic;
use \DomainException;
function is_file($path){ return $path==='/opt/masiha-importer/ready' || \is_file($path); }
function user(){ return ['id'=>1,'role'=>'admin']; }
function num($key,$min,$max=PHP_INT_MAX){
    $value=$GLOBALS['fixture']['connection'][$key]??1;
    if($value<$min || $value>$max) throw new DomainException($key);
    return (int)$value;
}
function val($key,...$args){ return $GLOBALS['fixture']['connection'][$key]??''; }
function go($path){ exit; }
function setsetting(...$args){}
function selectfield(...$args){}
function audit(...$args){}
function flash(...$args){}
function e($value){ return htmlspecialchars((string)$value); }
function fa($value){ return (string)$value; }
function field($name,$label,$value,$type,$hint,$required=false,$unused=false,$attrs=''){
    echo '<input name="'.e($name).'" value="'.e($value).'" type="'.e($type).'" '.$attrs.'>';
}
function layout(...$args){}
function endLayout(...$args){}
function sectiontitle(...$args){}
function formstart(...$args){}
function formend(...$args){}
function check(...$args){}
function hidden(...$args){}
require __DIR__.'/bootstrap.php';
require __DIR__.'/synthetic-import.php';
try {
    $action=$argv[1];
    if($action==='view') importsView();
    else importAction($action);
} catch(DomainException $ex) {
    echo 'rejected';
}
"""


class ImportLimitsTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        repo = Path(__file__).resolve().parents[1]
        for name in ("app/import.php", "app/import-identity-review.php", "app/import-finance-review.php",
                     "app/import-dashboard.php", "app/import-reset.php", "importer/source_id_native.php",
                     "importer/bridge.php", "importer/mobile_identity.php", "importer/timeline_native.php"):
            target = self.root / name
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(repo / name, target)
        (self.root / "app/bootstrap.php").write_text(BOOTSTRAP)
        (self.root / "app/actions.php").write_text(APP_FIXTURE)
        for module in ("import", "import-identity-review", "import-finance-review", "import-dashboard", "import-reset"):
            source = (self.root / f"app/{module}.php").read_text()
            namespaced = source.replace("<?php", r"<?php namespace Synthetic; use \DomainException; use \MasihaOtp;", 1)
            for dependency in ("import-identity-review", "import-finance-review", "import-dashboard", "import-reset"):
                namespaced = namespaced.replace(f"'/{dependency}.php'", f"'/synthetic-{dependency}.php'")
            (self.root / f"app/synthetic-{module}.php").write_text(namespaced)
        self.key = "a" * 64
        self.fixture = {
            "storage": str(self.root),
            "run": dict(status="running", processed=10, total_limit="0",
                        hourly_limit="0", storage_mb="0", account_key="synthetic", delay_seconds=5),
            "connection": dict(username="synthetic", password_cipher="placeholder", clinic_name="fixture",
                               login_url="https://account.boghrat.com/",
                               source_url="https://app.boghrat.com/clinic/secretary/reception",
                               total_limit="0", hourly_limit="0", storage_mb="0", delay_seconds=5),
            "counted": False, "used": 2 * 1048576,
            "quota": dict(attempts=1000, elapsed=20, wait_seconds=0),
        }

    def bridge(self, op, **args):
        return subprocess.run(
            ["php", str(self.root / "importer/bridge.php")],
            input=json.dumps(dict(op=op, run_id=1, **args)), text=True, capture_output=True,
            env={**os.environ, "LIMIT_FIXTURE": json.dumps(self.fixture)}, check=False,
        )

    def result(self, op, **args):
        result = self.bridge(op, **args)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def test_reserve_zero_limits_preserves_delay(self):
        self.assertEqual(self.result("reserve"), {"ok": True})
        self.fixture["quota"]["wait_seconds"] = 5
        self.assertEqual(self.result("reserve"), {"ok": False, "wait": 5})

    def test_positive_caps_and_counted_retry(self):
        self.fixture["run"]["total_limit"] = "10"
        self.assertEqual(self.result("reserve"), {"ok": False, "limit": True})
        self.fixture["counted"] = True
        self.assertTrue(self.result("reserve")["ok"])
        self.fixture["run"]["hourly_limit"] = "1000"
        self.assertEqual(self.result("reserve"), {"ok": False, "wait": 3580})
        self.fixture["run"]["hourly_limit"] = "1001"
        self.assertTrue(self.result("reserve")["ok"])
        self.fixture["run"]["storage_mb"] = "2"
        self.assertEqual(self.result("reserve"), {"ok": False, "stop": True})

    def test_disk_guard_and_manual_stop_with_zero(self):
        self.fixture["storage"] = "/proc"
        self.assertEqual(self.result("reserve"), {"ok": False, "stop": True})
        self.fixture["storage"] = str(self.root)
        self.fixture["run"]["status"] = "paused"
        self.assertEqual(self.result("reserve"), {"ok": False, "stop": True})

    def test_save_zero_and_positive_caps(self):
        record = dict(source_key=self.key, page=1, row=0)
        self.assertTrue(self.result("save", record=record)["ok"])
        self.fixture["run"]["total_limit"] = "10"
        self.assertEqual(self.result("save", record=record), {"ok": False, "stop": True})
        self.fixture["counted"] = True
        self.assertTrue(self.result("save", record=record)["ok"])
        self.fixture["run"]["storage_mb"] = "2"
        self.assertEqual(self.result("save", record=record), {"ok": False, "stop": True})
        self.fixture["run"]["storage_mb"] = "3"
        self.assertTrue(self.result("save", record=record)["ok"])
        self.assertNotEqual(self.bridge("save", record={**record, "personal": "x" * 1048576}).returncode, 0)

    def test_media_zero_and_positive_caps_and_file_guard(self):
        directory = self.root / "importer/media/tmp"
        directory.mkdir(parents=True)
        path = directory / "synthetic.pdf"
        data = b"%PDF-1.4\n%%EOF\n"
        args = dict(record_id=1, source_scope="gallery", source_key=self.key,
                    content_sha256=hashlib.sha256(data).hexdigest(),
                    temp_path=str(path), original_name=path.name)
        path.write_bytes(data)
        self.assertTrue(self.result("media_save", **args)["ok"])
        self.fixture["run"]["storage_mb"] = "2"
        path.write_bytes(data)
        self.assertEqual(self.result("media_save", **args)["error"], "media_storage_limit")
        self.fixture["run"]["storage_mb"] = "0"
        with path.open("wb") as file:
            file.truncate(10 * 1048576 + 1)
        self.assertNotEqual(self.bridge("media_save", **args).returncode, 0)
        self.assertFalse(path.exists())


    def app(self, action):
        self.fixture["run"].update(id=1, status="paused", message="", saved=0, duplicates=0,
                                   page_no=1, row_no=0, not_before=None,
                                   account_key=hashlib.sha256(
                                       b"synthetic|https://app.boghrat.com/clinic/secretary/reception|fixture"
                                   ).hexdigest())
        result = subprocess.run(
            ["php", str(self.root / "app/actions.php"), action], text=True, capture_output=True,
            env={**os.environ, "LIMIT_FIXTURE": json.dumps(self.fixture)}, check=True,
        )
        self.assertEqual(result.stderr, "")
        return result.stdout

    def test_settings_and_resume_zero_and_positive_limits(self):
        self.assertEqual(json.loads(self.app("import_settings")), [0, 5, 0, 0])
        self.assertEqual(json.loads(self.app("import_resume")), ["0", 5, 0, "0"])
        self.fixture["connection"].update(total_limit="10", hourly_limit="20", storage_mb="16")
        self.assertEqual(json.loads(self.app("import_settings")), [20, 5, 10, 16])
        self.fixture["connection"]["total_limit"] = "9"
        self.assertEqual(self.app("import_resume"), "rejected")
        self.fixture["connection"]["total_limit"] = "10"
        self.assertEqual(json.loads(self.app("import_resume")), ["20", 5, 10, "16"])
        self.fixture["connection"]["storage_mb"] = "15"
        self.assertEqual(self.app("import_settings"), "rejected")

    def test_progress_and_number_input_bounds(self):
        html = self.app("view")
        for field in ("total_limit", "hourly_limit", "storage_mb"):
            self.assertIn(f'name="{field}" value="0" type="number" min="0"', html)
        self.assertIn("10 از بدون سقف", html)
        self.assertIn("نامحدود", html)
        self.assertNotIn("<progress", html)
        self.fixture["run"].update(total_limit="20", hourly_limit="30", storage_mb="50")
        html = self.app("view")
        self.assertIn("10 از 20", html)
        self.assertIn('value="50"', html)
        self.assertIn('<progress max="100" value="50">', html)
