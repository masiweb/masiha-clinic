"""Offline Playwright + real MariaDB integration for the V2 entry point."""
import base64
import hashlib
import re
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright

import worker
from parser import row_identity
from test_worker_media_ui import PIXEL

ROOT = Path(__file__).resolve().parents[1]
NATIVE = Path(os.environ.get("MASIHA_NATIVE_SOURCE", str(ROOT)))
SOURCE = "https://app.boghrat.com/clinic/secretary/reception/"
ACCOUNT = "a" * 64
PDF = b"%PDF-1.4\n% synthetic original fixture\n%%EOF\n"
SQL = ("schema", "therapy", "portal", "admin-v2", "billing", "import",
       "operations", "boghrat-media", "history-reconciliation", "workflow", "appointments", "visit-sections", "patient-photos")


def fixture(n, ambiguous=False, invalid=False, first_duration=""):
    national_id = f"{n:010}"
    mobile = f"091{n:08}"
    file_data = base64.b64encode(b"not a file" if invalid else PDF).decode()
    files = f"""
      <div class="ehr-records-section">
        <button aria-label="دانلود" onclick="file('image/png','{PIXEL}','original.png')">Image</button>
        <button aria-label="دانلود" onclick="file('application/pdf','{file_data}','visit.pdf')">Document</button>
      </div>"""
    explicit = "" if ambiguous else "کد نوبت: 101"
    return f"""<!doctype html><meta charset="utf-8">
    <style>md-checkbox,md-progress-linear{{display:block;height:24px}}</style>
    <ul><li role="button" class="active">1</li></ul>
    <table><tbody><tr><td>1</td><td>Synthetic {n}</td><td></td><td>{national_id}</td>
      <td>{mobile}</td><td><button id="more" aria-label="more_vert" aria-owns="menu" aria-expanded="false"
        onclick="setMenu(true)">Menu</button></td></tr></tbody></table>
    <div id="menu" role="menu" hidden><button role="menuitem" onclick="setMenu(false);personal.hidden=false;historyPanel.hidden=true;admission.hidden=true;profile.hidden=false">اطلاعات کامل بیمار</button>
      <button role="menuitem" onclick="openFile()">مشاهده پرونده</button></div>
    <div class="mt-panel" id="profile" hidden>
      <button class="mt-panel-close" onclick="profile.hidden=true;closed.push('profile')">X</button>
      <button aria-selected="true">person اطلاعات شخصی</button>
      <button onclick="personal.hidden=true;historyPanel.hidden=false;this.setAttribute('aria-selected','true')">history سوابق ویزیت و پرداخت</button>
      <button role="tab" aria-controls="admission" onclick="historyPanel.hidden=true;admission.hidden=false">assignment فرم پذیرش</button>
      <div id="personal">اطلاعات شخصی<br>کد ملی: {national_id}<br>موبایل: {mobile}</div>
      <div id="historyPanel" hidden>
        <div>1405/09/04</div><div>ساعت 11:00</div><div>کد نوبت: 101</div>
        <div>assignment_ind Synthetic Therapist</div><div>وضعیت: ویزیت شده</div>
        <div>خدمات ارائه شده: Synthetic Service (80)</div><div>کالاهای ثبت شده: 2 × Synthetic Good</div>
        <div>هزینه خدمات: 100</div><div>50</div><div>تومان کارتخوان</div>
        <div>25</div><div>تومان تخفیف</div>
        <div>درآمد خدمات: 80</div><div>درآمد کالاها: 20</div><div>پرداختی ها: 50</div>
        <div>تخفیف ها: 25</div><div>مابه التفاوت: -25</div>
      </div>
      <div id="admission" role="tabpanel" hidden><div>adjust فرم پذیرش</div><div>(ثبت: 1405/09/04)</div>
        <div>پاسخ آزمایشی؟ بله</div></div>
    </div>
    <div class="view-ehr-documents" id="ehr" hidden>
      <div class="ehr-modal-header"><button class="mt-panel-close" onclick="ehr.hidden=true;closed.push('ehr')">X</button></div>
      <div class="ehrFilterCont">
        <md-checkbox aria-checked="false" onclick="allFilter(this)"><div class="_md-label"><span>همه</span></div></md-checkbox>
        <md-checkbox><div class="_md-label"><span>عکس ها</span><b>0</b></div></md-checkbox>
        <md-checkbox><div class="_md-label"><span>مدارک</span><b>0</b></div></md-checkbox>
        <md-checkbox><div class="_md-label"><span>نوبت ها</span><b>2</b></div></md-checkbox>
      </div><md-progress-linear id="busy"></md-progress-linear>
      <section id="cards" hidden>
        <div class="ehr-date-card"><div class="date"><span class="ehr-date-card-dateLink">1405/09/04</span></div><div class="content">
          <div class="ehr-appointment-block" onclick="appointmentClicks++">کد نوبت: 101<br>ساعت 11:00{first_duration}<br>ویزیت شده</div>
          <div class="ehr-appointment-block" onclick="appointmentClicks++">کد نوبت: 102<br>ساعت 12:00 تا 12:20<br>درمانگر: Synthetic Therapist<br>غایب در مطب</div>
          {files.replace('class="ehr-records-section">','class="ehr-records-section">'+explicit)}
          <div class="ehr-records-section">کد نوبت: 102
            <button aria-label="دانلود" onclick="file('image/png','{PIXEL}','original.png')">Image</button>
          </div>
        </div></div>
        <div class="ehr-date-card"><span class="ehr-date-card-dateLink">1405/09/05</span><div class="content">
          <div class="ehr-records-section"><button aria-label="دانلود"
           onclick="file('application/pdf','{base64.b64encode(PDF).decode()}','general.pdf')">General</button></div></div></div>
      </section>
    </div>
    <script>
    const closed=[];let appointmentClicks=0;let downloads=0;
    function setMenu(open){{more.setAttribute('aria-expanded',open);menu.hidden=!open}}
    function openFile(){{if(!profile.hidden)throw Error('profile still open');setMenu(false);ehr.hidden=false}}
    function allFilter(e){{e.setAttribute('aria-checked','true');setTimeout(()=>{{busy.style.display='none';cards.hidden=false}},650)}}
    function file(mime,data,name){{
     downloads++;
     const a=document.createElement('a');
     a.href=URL.createObjectURL(new Blob([Uint8Array.from(atob(data),c=>c.charCodeAt(0))],{{type:mime}}));
     a.download=name;a.click();
    }}
    </script>"""


@unittest.skipUnless((NATIVE / "deploy/schema.sql").is_file(), "native Masiha source required")
class TimelineIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(prefix="boghrat-v2-test-")
        cls.addClassCleanup(temp.cleanup)
        cls.root = Path(temp.name)
        cls.socket = cls.root / "db.sock"
        datadir = cls.root / "db"
        subprocess.run(["mariadb-install-db", f"--datadir={datadir}", "--no-defaults",
                        "--auth-root-authentication-method=normal", "--skip-test-db"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        server = subprocess.Popen(["mariadbd", "--no-defaults", f"--datadir={datadir}",
                                   f"--socket={cls.socket}", f"--pid-file={cls.root / 'db.pid'}",
                                   *(["--user=root"] if os.getuid() == 0 else []), "--skip-networking",
                                   f"--log-error={cls.root / 'db.log'}"])
        def stop():
            server.terminate()
            server.wait(timeout=15)
        cls.addClassCleanup(stop)
        deadline = time.monotonic() + 15
        while not cls.socket.exists() and server.poll() is None and time.monotonic() < deadline:
            time.sleep(.1)
        if not cls.socket.exists():
            raise AssertionError((cls.root / "db.log").read_text())
        cls.sql("CREATE DATABASE fixture CHARACTER SET utf8mb4", database=False)
        for name in SQL:
            cls.sql((NATIVE / "deploy" / f"{name}.sql").read_text())
        cls.sql((ROOT / "deploy/checkpoints.sql").read_text())
        defaults = cls.root / "client.cnf"
        defaults.write_text(f"[client]\nuser=root\nsocket={cls.socket}\n")
        defaults.chmod(0o600)
        cls.defaults = defaults
        schema = ROOT / "deploy/timeline-v2-schema.py"
        subprocess.run(["python3", str(schema), str(defaults), "fixture", "--before"], check=True)
        migration = (ROOT / "deploy/timeline-v2.sql").read_text()
        cls.sql(migration)
        cls.sql(migration)
        subprocess.run(["python3", str(schema), str(defaults), "fixture", "--after"], check=True)
        subprocess.run(["python3", str(schema), str(defaults), "fixture", "--appointment-upgrade"], check=True)
        cls.sql((ROOT / "deploy/appointment-patient-scope.sql").read_text())
        subprocess.run(["python3", str(schema), str(defaults), "fixture", "--patient-scope"], check=True)
        column = "SELECT IS_NULLABLE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='physio_sessions' AND COLUMN_NAME='ends_at'"
        assert cls.sql(column) == "NO"
        app = cls.root / "app"
        shutil.copytree(NATIVE / "app", app)
        cls.bridge_dir = cls.root / "importer"
        cls.bridge_dir.mkdir()
        for name in ("bridge.php", "worker.py", "parser.py", "timeline_native.php", "timeline_v2.py", "media.py", "login_mode.py"):
            shutil.copyfile(NATIVE / "importer" / name, cls.bridge_dir / name)
        assets = cls.root / "public/assets"
        assets.mkdir(parents=True)
        shutil.copyfile(NATIVE / "public/assets/booking.js", assets / "booking.js")
        cls.sql((ROOT / "deploy/timeline-v2-optional-duration.sql").read_text())
        cls.sql((ROOT / "deploy/identity-review.sql").read_text())
        for name in ("import.php", "import-identity-review.php"):
            shutil.copyfile(NATIVE / "app" / name, app / name)
        cls.sql((ROOT / "deploy/incremental-identity.sql").read_text())
        cls.legacy_row = ("Legacy Mobile Fixture", "", "", "09100000061")
        legacy_account = "6" * 64
        legacy_key = row_identity(("", *cls.legacy_row))[0]
        fingerprint = worker._identity_hash(cls.legacy_row)
        revision = worker._identity_hash([fingerprint])
        cls.sql(f"""
            INSERT INTO import_identity_observations VALUES
              ('{legacy_account}',1,0,'{fingerprint}','{legacy_key}','{legacy_key}',NULL);
            INSERT INTO import_identity_reviews(account_key,source_key,revision,locations,member_count,member_keys,evidence)
            VALUES('{legacy_account}','{legacy_key}','{revision}','[[1,0]]',1,'["{legacy_key}"]','[]');
        """)
        release = os.environ.get("BOGHRAT_FINANCE_RELEASE")
        if release:
            cls.verify_finance_installer(Path(release))
        else:
            for name in ("mobile-identity.sql", "finance-review.sql"):
                cls.sql((ROOT / "deploy" / name).read_text())
            for name in ("import.php", "import-identity-review.php", "import-finance-review.php"):
                shutil.copyfile(ROOT / "app" / name, app / name)
            for name in ("bridge.php", "worker.py", "parser.py", "timeline_native.php",
                         "timeline_v2.py", "login_mode.py", "mobile_identity.php", "media.py"):
                shutil.copyfile(ROOT / "importer" / name, cls.bridge_dir / name)
        hotfix = os.environ.get("BOGHRAT_MOBILE_HOTFIX")
        if hotfix:
            cls.verify_mobile_hotfix_installer(Path(hotfix))
        else:
            cls.sql((ROOT / "deploy/mobile-parser-hotfix.sql").read_text())
        cls.sql((ROOT / "deploy/dual-mobile-service.sql").read_text())
        cls.sql((NATIVE / "deploy/appointment-source-status.sql").read_text())
        cls.sql((ROOT / "deploy/attachment-occurrences.sql").read_text())
        cls.sql((ROOT / "importer/source_id_schema.sql").read_text())
        cls.sql((ROOT / "importer/source_id_live_schema.sql").read_text())
        cls.sql((NATIVE / "deploy/import-error-diagnostics.sql").read_text())
        for name in ("source_id_native.php", "source_id_worker.py", "parallel_pilot.py"):
            shutil.copyfile(ROOT / "importer" / name, cls.bridge_dir / name)
        cls.storage = cls.root / "storage"
        cls.storage.mkdir()
        if os.environ.get("BOGHRAT_RELEASE_PACKAGE"):
            cls.verify_package(Path(os.environ["BOGHRAT_RELEASE_PACKAGE"]))
        config = cls.root / "config.php"
        config.write_text(f"<?php return ['dsn'=>'mysql:unix_socket={cls.socket};dbname=fixture;charset=utf8mb4',"
                          f"'user'=>'root','password'=>'','storage'=>'{cls.storage}','secret'=>'synthetic'];")
        cls.addClassCleanup(patch.stopall)
        patch.dict(os.environ, {"MASIHA_CONFIG": str(config)}).start()
        patch.object(worker, "BASE", cls.bridge_dir).start()
        patch.object(worker, "RUN", 1).start()
        cls.sql(f"""
            UPDATE import_connections SET clinic_name='Fixture',total_limit=100,hourly_limit=0,delay_seconds=5;
            INSERT INTO clinics(name,address) VALUES('Fixture','');
            INSERT INTO settings(`key`,value) VALUES('import_auto_register','1');
            INSERT INTO staff(id,username,name,password_hash,role) VALUES(9,'synthetic','Synthetic Therapist','none','therapist');
            INSERT INTO services(name,duration) VALUES('Synthetic Service',20);
            INSERT INTO import_source_services(id,source_name,normalized_key)
                VALUES(1,'Synthetic Service',SHA2('synthetic service',256));
            INSERT INTO import_source_service_map(source_service_id,service_id,mapping_mode)
                SELECT 1,id,'manual' FROM services WHERE name='Synthetic Service';
            INSERT INTO inventory_items(name,unit,opening_quantity) VALUES('Synthetic Good','unit',30);
            INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,storage_mb,created_by)
                VALUES(1,'{ACCOUNT}','running',0,100,0,9);
        """)
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.chromium_executable = pw.chromium.executable_path
        cls.browser = pw.chromium.launch(headless=True)
        cls.addClassCleanup(cls.browser.close)

    @classmethod
    def verify_mobile_hotfix_installer(cls, hotfix):
        """Apply the extracted hotfix to byte-identical combined v1 copies."""
        import shlex
        import tarfile

        directory = ROOT / "deploy/out"
        archive = directory / "boghrat-importer-2026-12-04-mobile-finance-review-inline-discount-v1.tar.gz"
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        assert digest == "5db10dc9318b80c65dcfbc21b097566b80eefcf83965cf9ef3e6feb297e91ae5"
        paths = {line.split()[1] for line in (hotfix / "deploy/combined-v1.sha256").read_text().splitlines()}
        with tarfile.open(archive) as combined:
            top = combined.getmembers()[0].name
            for path in paths - {"importer/media.py", "importer/login_mode.py"}:
                (cls.root / path).write_bytes(combined.extractfile(f"{top}/{path}").read())
        commands = cls.root / "hotfix-bin"
        commands.mkdir()
        calls = cls.root / "hotfix-service-probes"
        for name, body in {
            "systemctl": f'''
printf '%s\n' "$*" >> {shlex.quote(str(calls))}
case "$*" in
  'show --property=ActiveState --value masiha-importer.timer'|'show --property=ActiveState --value masiha-importer.service') printf 'inactive\n' ;;
  *) exit 99 ;;
esac
''',
            "mariadb": f'exec {shlex.quote(shutil.which("mariadb"))} --defaults-file={shlex.quote(str(cls.defaults))} "$@"',
        }.items():
            command = commands / name
            command.write_text("#!/bin/sh\n" + body)
            command.chmod(0o700)
        env = dict(os.environ, PATH=f"{commands}:{os.environ['PATH']}")
        installer = hotfix / "deploy/install-mobile-parser-hotfix.sh"

        def run(mode, rejection=None):
            result = subprocess.run(["bash", str(installer), mode, str(cls.root), "fixture"],
                                    env=env, text=True, capture_output=True)
            if rejection:
                assert result.returncode and rejection in result.stdout + result.stderr, result
            else:
                assert result.returncode == 0, result
            print(f"HOTFIX {mode}: {rejection or result.stdout.splitlines()[-1]}", flush=True)

        cls.sql("""
            INSERT INTO import_runs(id,account_key,status,page_no,row_no,processed,saved,hourly_limit,total_limit,
                                    delay_seconds,storage_mb,created_by,not_before)
            VALUES(24,REPEAT('7',64),'running',20,7,23,11,12,105,5,0,9,'2026-12-04 10:15:00');
            INSERT INTO import_checkpoints(run_id,source_key,page_no,row_no,status,counted,error_code)
            VALUES(24,REPEAT('8',64),20,7,'incomplete',1,'media_incomplete');
            INSERT INTO import_quota(account_key,window_start,attempts,next_at)
            VALUES(REPEAT('7',64),'2026-12-04 10:00:00',3,'2026-12-04 10:15:00');
            INSERT INTO patients(fname,lname,phone_cell,address,notes,created_by)
            VALUES('Installer','Synthetic Fixture','09100000770','','',9);
            SET @pid=LAST_INSERT_ID();
            INSERT INTO import_records(account_key,source_key,run_id,source_page,source_row,display_name,mobile,
              pid,payload,payload_hash,bytes,completeness)
            VALUES(REPEAT('7',64),REPEAT('8',64),24,20,7,'Installer Synthetic Fixture','09100000770',
              @pid,'{"fixture":true}',SHA2('{"fixture":true}',256),16,'tabs_saved');
            INSERT INTO import_finance_reviews(case_ref,account_key,source_key,run_id,page_no,row_no,record_id,pid,
              diagnostic,status,first_seen_at,last_failed_at)
            VALUES(REPEAT('3',32),REPEAT('7',64),REPEAT('8',64),24,20,7,LAST_INSERT_ID(),@pid,
              'fixture','retry_requested','2026-12-04 10:00:00','2026-12-04 10:15:00');
        """)
        run("--apply", "Pause the import")
        cls.sql("UPDATE import_runs SET status='paused' WHERE id=24")
        state = """SELECT * FROM import_runs WHERE id=24; SELECT * FROM import_checkpoints WHERE run_id=24;
            SELECT * FROM import_quota WHERE account_key=REPEAT('7',64);
            SELECT * FROM import_records WHERE run_id=24; SELECT * FROM import_finance_reviews WHERE run_id=24;
            SELECT * FROM patients WHERE fname='Installer';"""
        original = cls.sql(state)
        worker_file = cls.bridge_dir / "worker.py"
        baseline = worker_file.read_bytes()
        worker_file.write_bytes(baseline + b"\n# fixture checksum mismatch\n")
        run("--check", "checksum did NOT match")
        worker_file.write_bytes(baseline)
        run("--check")
        assert not cls.sql("SHOW COLUMNS FROM import_identity_observations LIKE 'parser_verified'")
        assert worker_file.read_bytes() == baseline
        assert cls.sql(state) == original

        run("--apply")
        assert cls.sql(state) == original
        assert cls.sql("SELECT parser_artifact_at IS NOT NULL FROM import_identity_reviews") == "1"
        installed = {path: ((cls.root / path).read_bytes(), (cls.root / path).stat().st_mtime_ns) for path in paths}
        run("--apply")
        assert cls.sql(state) == original
        assert installed == {path: ((cls.root / path).read_bytes(), (cls.root / path).stat().st_mtime_ns) for path in paths}
        for path, (content, _) in installed.items():
            if (hotfix / path).exists():
                assert content == (hotfix / path).read_bytes() == (ROOT / path).read_bytes()
        assert all(line.startswith("show --property=ActiveState --value ") for line in calls.read_text().splitlines())

        # Exercise the documented cursor transaction, including preserved counts.
        instructions = (hotfix / "README.md").read_text().split("<<'SQL'\n", 1)[1].split("\nSQL", 1)[0]
        before, after = cls.sql(instructions).splitlines()
        assert before.split("\t")[2:4] == ["20", "7"] and after.split("\t")[2:4] == ["1", "0"]
        assert before.split("\t")[4:] == after.split("\t")[4:]
        assert cls.sql(state).splitlines()[1:] == original.splitlines()[1:]
        print("HOTFIX REHEARSAL PASSED | guarded cursor, refusal checks, apply and repeat apply, preserved run and quota, service probes only",
              flush=True)
        cls.sql("""
            DELETE FROM import_finance_reviews WHERE run_id=24;
            DELETE FROM import_records WHERE run_id=24;
            DELETE FROM patients WHERE fname='Installer';
            DELETE FROM import_checkpoints WHERE run_id=24;
            DELETE FROM import_quota WHERE account_key=REPEAT('7',64);
            DELETE FROM import_runs WHERE id=24;
        """)

    @classmethod
    def verify_finance_installer(cls, release):
        defaults = cls.defaults
        commands = cls.root / "bin"
        commands.mkdir()
        for name, body in {
            "systemctl": "printf 'inactive\\n'",
            "mariadb": f'exec {shutil.which("mariadb")} --defaults-file="{defaults}" "$@"',
        }.items():
            command = commands / name
            command.write_text("#!/bin/sh\n" + body + "\n")
            command.chmod(0o700)
        env = dict(os.environ, PATH=f"{commands}:{os.environ['PATH']}")
        install = ["bash", str(release / "deploy/install-mobile-finance-review.sh")]
        target = [str(cls.root), "fixture"]
        cls.sql("""
            INSERT INTO import_runs(id,account_key,status,page_no,row_no,hourly_limit,total_limit,
                                    delay_seconds,storage_mb,processed,created_by)
            VALUES(70,REPEAT('7',64),'running',4,2,12,105,5,0,23,9);
            INSERT INTO import_checkpoints(run_id,source_key,page_no,row_no,status,counted,error_code)
            VALUES(70,REPEAT('8',64),4,2,'incomplete',1,'media_incomplete');
            INSERT INTO import_quota(account_key,window_start,attempts,next_at)
            VALUES(REPEAT('7',64),'2026-12-04 10:00:00',3,'2026-12-04 10:15:00');
        """)
        result = subprocess.run([*install, "--apply", *target], env=env, text=True, capture_output=True)
        assert result.returncode and "Pause the import" in result.stderr, result.stderr
        print("Installer refused a running fixture import.", flush=True)
        cls.sql("UPDATE import_runs SET status='paused' WHERE id=70")
        state = ("SELECT * FROM import_runs WHERE id=70; "
                 "SELECT * FROM import_checkpoints WHERE run_id=70; "
                 "SELECT * FROM import_quota WHERE account_key=REPEAT('7',64)")
        prior = cls.sql(state)
        worker_file = cls.bridge_dir / "worker.py"
        before = worker_file.read_bytes()
        worker_file.write_bytes(before+b"\n# mismatched copy\n")
        result = subprocess.run([*install, "--check", *target], env=env, text=True, capture_output=True)
        assert result.returncode and "checksum did NOT match" in result.stderr, result.stderr
        print("Installer refused a mismatched baseline copy.", flush=True)
        worker_file.write_bytes(before)
        subprocess.run([*install, "--check", *target], env=env, check=True)
        assert not cls.sql("SHOW COLUMNS FROM import_identity_observations LIKE 'mobile_key'")
        assert not cls.sql("SHOW TABLES LIKE 'import_finance_reviews'")
        assert worker_file.read_bytes() == before
        for _ in range(2):
            subprocess.run([*install, "--apply", *target], env=env, check=True)
            assert cls.sql(state) == prior
        print("Installer preflight, apply, and reapply preserved paused state, checkpoint, and quota.", flush=True)

    @classmethod
    def verify_package(cls, package):
        target = cls.root / "installed"
        shutil.copytree(package / "rollback", target)
        shutil.copyfile(NATIVE / "app/bootstrap.php", target / "app/bootstrap.php")
        backup_parent = cls.root / "backups"
        backup_parent.mkdir(mode=0o700)
        keyring = cls.root / "keyring"
        keyring.mkdir(mode=0o700)
        env = dict(os.environ, GNUPGHOME=str(keyring))
        # The key, database and all staged files live under this disposable test directory.
        subprocess.run(["gpg", "--batch", "--pinentry-mode", "loopback", "--passphrase", "",
                        "--quick-gen-key", "Boghrat Synthetic Fixture", "rsa2048", "encr", "1d"],
                       env=env, check=True, capture_output=True)
        keys = subprocess.check_output(["gpg", "--batch", "--with-colons", "--list-keys"],
                                       env=env, text=True)
        fingerprint = next(line.split(":")[9] for line in keys.splitlines() if line.startswith("fpr:"))
        args = [str(target), str(cls.defaults), "fixture"]
        def run(script, *arguments):
            subprocess.run(["bash", str(package / script), *arguments], env=env, check=True)
        (cls.storage / "legacy-original.pdf").write_bytes(PDF)
        run("install.sh", "--check", *args, sys.executable)
        run("backup.sh", "--apply", *args, str(cls.storage), str(backup_parent), fingerprint, "--quiesced")
        backup = next(backup_parent.iterdir())
        run("install.sh", "--apply", *args, sys.executable, str(backup), "--quiesced")
        if cls.sql("SELECT total_limit,hourly_limit,delay_seconds FROM import_connections") != "100\t0\t5":
            raise AssertionError("Pilot settings differ")
        run("rollback.sh", "--check", *args, str(backup))
        run("rollback.sh", "--apply", *args, str(backup), "--quiesced")
        if (target / "importer/timeline_native.php").exists():
            raise AssertionError("Native module survived code rollback")
        def decrypt(name):
            return subprocess.check_output(["gpg", "--batch", "--decrypt", str(backup / name)], env=env)
        cls.sql("CREATE DATABASE restored CHARACTER SET utf8mb4", database=False)
        subprocess.run(["mariadb", f"--defaults-file={cls.defaults}", "restored"],
                       input=decrypt("database.sql.gpg"), check=True)
        limits = subprocess.check_output(["mariadb", f"--defaults-file={cls.defaults}", "-N", "restored",
                                          "-e", "SELECT total_limit,hourly_limit,delay_seconds FROM import_connections"],
                                         text=True)
        if limits.strip() != "100\t2000\t1":
            raise AssertionError("Backup did not restore original connection limits")
        storage = cls.root / "restored-storage"
        storage.mkdir()
        subprocess.run(["tar", "-xz", "-C", str(storage)], input=decrypt("storage.tar.gz.gpg"), check=True)
        if (storage / "legacy-original.pdf").read_bytes() != PDF:
            raise AssertionError("Backup did not restore original file bytes")

    @classmethod
    def sql(cls, sql, database=True):
        args = ["mariadb", "--no-defaults", f"--socket={cls.socket}", "-uroot",
                "--batch", "--skip-column-names", "--default-character-set=utf8mb4"]
        if database:
            args.append("fixture")
        result = subprocess.run(args, input=sql, text=True, capture_output=True)
        if result.returncode:
            raise AssertionError(result.stderr)
        return result.stdout.strip()

    def observed_import(self, page, config):
        snapshot = worker._page_snapshot(page)
        cells = worker._row_cells(page, 0)
        rows, evidence, _ = worker._observe_page(page, config, 1, snapshot)
        fingerprint, source, _, key = rows[0]
        self.assertIsNotNone(key)
        proof = dict(row_key=source, canonical=key, row_hash=fingerprint, profile=evidence[0])
        page.evaluate("closed.length=0")
        self.assertTrue(worker.bridge("checkpoint_begin", run_id=worker.RUN, source_key=key,
                                      page=1, row=0)["ok"])
        result = worker.import_record(page, config, self.storage, 1, 0, cells, False,
                                      proof=proof, expected_page=snapshot)
        return key, result

    def browser_run(self, run_id):
        account = hashlib.sha256(f"browser-fixture-{run_id}".encode()).hexdigest()
        self.sql(f"""
            INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,
                                    delay_seconds,storage_mb,created_by)
            VALUES({run_id},'{account}','running',2000,100,1,0,9);
        """)
        self.addCleanup(self.sql, f"UPDATE import_runs SET status='paused' WHERE id={run_id}")
        return patch.object(worker, "RUN", run_id)

    def import_browser(self, n, **options):
        context = self.browser.new_context(offline=True, accept_downloads=True)
        self.addCleanup(context.close)
        page = context.new_page()
        page.route("**/*", lambda route: route.fulfill(body=fixture(n, **options),
                                                      content_type="text/html; charset=utf-8"))
        page.goto(SOURCE)
        _, result = self.observed_import(page, {"source_url": SOURCE})
        self.assertEqual(page.evaluate("closed"), ["profile", "ehr", "profile"])
        self.assertEqual(page.evaluate("appointmentClicks"), 0)
        self.assertEqual(page.evaluate("downloads"), 4)
        return result

    def incremental_fixture(self, run_id, account, pages, *, limit=105, pause_before=None):
        """Use the installed bridge and cursor with a synthetic browser/clinical writer."""
        from types import SimpleNamespace
        self.addCleanup(self.sql, f"""
          DELETE m FROM boghrat_timeline_patients m JOIN import_records ir ON ir.id=m.record_id
            WHERE ir.run_id={run_id};
          DELETE p FROM patients p JOIN import_records ir ON ir.pid=p.pid WHERE ir.run_id={run_id}
            AND NOT EXISTS (SELECT 1 FROM import_records other WHERE other.pid=p.pid AND other.run_id<>{run_id});
          DELETE FROM import_records WHERE run_id={run_id};
          DELETE FROM import_events WHERE run_id={run_id};
          DELETE FROM import_checkpoints WHERE run_id={run_id};
          DELETE FROM import_runs WHERE id={run_id};
          DELETE FROM import_identity_reviews WHERE account_key='{account}';
          DELETE FROM import_identity_observations WHERE account_key='{account}';
        """)
        self.sql(f"""INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,
                    delay_seconds,storage_mb,created_by) VALUES({run_id},'{account}','running',2000,{limit},1,0,9)
                    ON DUPLICATE KEY UPDATE status='running'""")
        events = []
        page = SimpleNamespace(number=1)

        def snapshot(_, number):
            events.append(("scan", number))
            if number == pause_before:
                self.sql(f"UPDATE import_runs SET status='paused' WHERE id={run_id}")
                raise worker.Stop("operator_pause", "paused")
            if number not in pages:
                page.number = max(pages)
                raise worker.Stop("end_of_list", "complete")
            page.number = number
            return pages[number]

        def write(_, config, storage, number, index, key, revisit, previous, expected, **kwargs):
            events.append(("extract", number, index))
            self.assertEqual(expected, pages[number])
            worker.checkpoint("checkpoint_begin", key, number, index, revisit, repair=kwargs["repair"])
            proof = kwargs["proof"]
            profile = proof["profile"]
            identity = dict(source_key=key, name=profile["name"], mobile=profile["mobile"],
                            national_id=profile["national"], page=number, row=index,
                            profile=dict(mobile=profile["mobile"], national_id=profile["national"], mobile_secondary=profile.get("mobile_secondary","")))
            result = worker.bridge("timeline_save", run_id=run_id, identity=identity, revisit=revisit,
                                   appointments=[], transactions=[], snapshot={}, forms=[], files=[],
                                   identity_observation=dict(row_hash=proof["row_hash"], source_key=proof["row_key"]))
            self.assertTrue(result["ok"], result)
            worker.checkpoint("checkpoint_finish", key, number, index, revisit)

        def check(_, snapshots, number):
            self.assertEqual(snapshots[number], pages[number])
            page.number = number

        with (patch.object(worker, "RUN", run_id),
              patch.object(worker, "_verified_snapshot", side_effect=snapshot),
              patch.object(worker, "_guard_previous_name_keys"),
              patch.object(worker, "page_number", side_effect=lambda p: p.number),
              patch.object(worker, "_check_snapshot", side_effect=check),
              patch.object(worker, "run_record", side_effect=write),
              patch.object(worker, "_validate_target", return_value=[]),
              patch.object(worker, "_observe_profile", side_effect=lambda *a:
                           worker._mobile_profile(
                               "موبایل: " + a[-1][4] + "\nکد ملی: " + a[-1][3], a[-1]))):
            with self.assertRaises(worker.Stop) as stopped:
                worker.traverse(page, {}, self.storage, worker.bridge("state", run_id=run_id)["run"])
        return stopped.exception.code, events

    def test_zzzzzz_hotfix_labeled_reception_dom_saves_verified_attachments_and_finance(self):
        n = 67
        mobile = "09100000067"
        context = self.browser.new_context(offline=True, accept_downloads=True)
        self.addCleanup(context.close)
        page = context.new_page()
        html = fixture(n).replace(
            f"<td>{n:010}</td>", "<td></td>"
        ).replace(
            f"<td>{mobile}</td>", f"<td>شماره تماس: <span>{mobile}</span><br>09100000867</td>"
        ).replace(
            f"کد ملی: {n:010}<br>موبایل: {mobile}",
            "شماره تلفن‌همراه ： <span>‎+۹۸ (۹۱۰)&nbsp;۰۰۰‑۰۰۶۷</span> (تأیید)",
        )
        html = html.replace("Synthetic Service (80)", "New Boghrat Fixture Service (80)")
        page.route("**/*", lambda route: route.fulfill(body=html, content_type="text/html; charset=utf-8"))
        page.goto(SOURCE)
        cells = worker._row_cells(page, 0)
        self.assertEqual(row_identity(cells)[-1], mobile)
        self.assertIsNone(re.fullmatch(r"09[0-9]{9}", re.sub(r"[\s()+-]", "", cells[4])))
        with self.browser_run(n):
            key, result = self.observed_import(page, {"source_url": SOURCE})
        self.assertFalse(result, result)
        self.assertEqual(page.evaluate("closed"), ["profile", "ehr", "profile"])
        self.assertEqual(page.evaluate("downloads"), 4)
        self.assertEqual(self.sql(f"SELECT mobile,COALESCE(national_id,'') FROM import_records WHERE source_key='{key}'"),
                         mobile)
        self.assertEqual(self.sql(f"SELECT p.phone_cell,p.phone_cell_secondary FROM patients p JOIN import_records ir ON ir.pid=p.pid WHERE ir.source_key='{key}'"), mobile+"\t09100000867")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM services WHERE name='New Boghrat Fixture Service' AND deleted=0"), "1")
        self.assertEqual(self.sql("SELECT s.price,s.active,ss.amount_toman FROM services s JOIN physio_session_services ss ON ss.service_id=s.id WHERE s.name='New Boghrat Fixture Service'"), "0\t0\t80")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM boghrat_document_occurrences "
                                  f"WHERE record_id=(SELECT id FROM import_records WHERE source_key='{key}')"), "4")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM boghrat_native_payments "
                                  f"WHERE record_id=(SELECT id FROM import_records WHERE source_key='{key}')"), "1")

    def test_hotfix_profile_label_variants_and_technical_contradictions(self):
        mobile = "09100000068"
        cells = ("", "Synthetic 68", "", "0000000068", f"تماس {mobile} تأیید", "")
        for value in ("شماره موبایل: ۰۰۹۸ (۹۱۰) ۰۰۰ ۰۰۶۸",
                      "تلفن‌همراه ：\n+۹۸ (۹۱۰) ۰۰۰-۰۰۶۸",
                      "نام بیمار: Synthetic 68 همراه: ۰۹۱۰‌۰۰۰۰۰۶۸ کد ملی: ۰۰۰۰۰۰۰۰۶۸",
                      "اطلاعات شخصی\nجنسیت: نامشخص"):
            with self.subTest(value=value):
                self.assertEqual(worker._mobile_profile(value, cells),
                                 dict(name="Synthetic 68", mobile=mobile, national="0000000068"))
        for value in ("موبایل: 09100000069", "همراه: 09100000068 / 09100000069",
                      "موبایل:\n09100000069", "نام بیمار: Different Name", "کد ملی : 0000000069"):
            with self.subTest(value=value):
                self.assertIsNone(worker._mobile_profile(value, cells))
        account = "8" * 64
        pages = {1: (("Ambiguous", "", "", "09100000069 / 09100000068 / 09100000070"),
                     ("Malformed", "", "", "09100000068-2"),
                     ("Contradiction A", "", "0000000068", "09100000068"),
                     ("Contradiction B", "", "0000000068", "09100000069"))}
        code, events = self.incremental_fixture(68, account, pages)
        self.assertEqual((code, events), ("identity_technical_pending", [("scan", 1), ("scan", 2)]))
        status = worker.bridge("identity_review_list", run_id=68)
        self.assertEqual((status["technical"], status["unresolved"]), (4, 0))
        self.assertEqual(self.sql(f"SELECT technical_code FROM import_identity_observations "
                                  f"WHERE account_key='{account}' ORDER BY row_no"),
                         "ambiguous_mobile\nmissing_mobile\nsource_identity_conflict\nsource_identity_conflict")
        worker.bridge("stop", run_id=68, status="complete", code="end_of_list")
        self.assertEqual(self.sql("SELECT status FROM import_runs WHERE id=68"), "blocked")
        self.assertEqual(self.sql("SELECT code FROM import_events WHERE run_id=68"), "identity_technical_pending")

    def test_dual_mobile_order_secondary_shared_primary_collision(self):
        account=hashlib.sha256(b'dual-mobile-fixture').hexdigest()
        pages={1:(("Dual Fixture A","","","09100000811\n09100000812"),
                  ("Dual Fixture B","","","09100000813\n09100000812")),
               2:(("Dual Fixture C","","","09100000811\n09100000814"),)}
        code,events=self.incremental_fixture(81,account,pages)
        self.assertEqual(code,"identity_review_pending")
        self.assertIn(("extract",1,0),events)
        self.assertIn(("extract",1,1),events)
        self.assertNotIn(("extract",2,0),events)
        self.assertEqual(self.sql("SELECT p.phone_cell,p.phone_cell_secondary FROM patients p JOIN import_records r ON r.pid=p.pid WHERE r.run_id=81 ORDER BY p.phone_cell"),"09100000811\t09100000812\n09100000813\t09100000812")
        self.assertEqual(self.sql(f"SELECT member_count FROM import_identity_reviews WHERE account_key='{account}' AND applied_at IS NULL"),"2")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM import_identity_observations WHERE account_key='{account}' AND technical_code IS NOT NULL"),"0")

    def test_hotfix_run_24_replays_stale_pages_and_supersedes_parser_artifacts(self):
        account = "2" * 64
        first = ("Hotfix 71", "", "", "تماس: 09100000071 (فعال)")
        second = ("Hotfix 72", "", "0000000072", "موبایل: 09100000072")
        third = ("Hotfix 73", "", "0000000073", "همراه: 09100000073")
        later = ("Collision 71", "", "", "۰۰۹۸ (۹۱۰) ۰۰۰-۰۰۷۱")
        pages = {1: (first, second), 2: (third,), 3: (later,)}
        keys = [row_identity(("", *row))[0] for row in (first, second, third)]
        hashes = [worker._identity_hash(row) for row in (first, second, third)]
        self.incremental_fixture(24, account, pages, pause_before=1)
        self.sql("UPDATE import_runs SET page_no=20,row_no=7,processed=11,saved=7 WHERE id=24")
        self.sql(f"""INSERT INTO import_quota(account_key,window_start,attempts,next_at)
                  VALUES('{account}',NOW(),17,DATE_ADD(NOW(),INTERVAL 1 HOUR))""")
        self.addCleanup(self.sql, f"DELETE FROM import_quota WHERE account_key='{account}'")
        self.sql(f"""INSERT INTO import_checkpoints(run_id,source_key,page_no,row_no,status,counted)
                  VALUES(24,'{keys[0]}',1,0,'complete',1)""")
        for i, (number, index) in enumerate(((1, 0), (1, 1), (2, 0))):
            contact = hashlib.sha256(f"contact:Hotfix {71+i}|091000000{71+i}".encode()).hexdigest()
            national = "NULL" if i == 0 else f"'{keys[1]}'"
            self.sql(f"""INSERT INTO import_identity_observations
                (account_key,page_no,row_no,row_hash,source_key,contact_key,national_key,mobile_observed)
                VALUES('{account}',{number},{index},'{hashes[i]}','{keys[i]}','{contact}',{national},1)""")
        singleton = worker._identity_hash(hashes[:1])
        pair = worker._identity_hash(sorted(hashes[1:]))
        self.sql(f"""INSERT INTO import_identity_reviews
           (account_key,source_key,revision,locations,member_count,member_keys,evidence)
           VALUES('{account}','{keys[0]}','{singleton}','[[1,0]]',1,'["{keys[0]}"]','[]'),
                 ('{account}','{keys[1]}','{pair}','[[1,1],[2,0]]',2,'["{keys[1]}","{keys[2]}"]','[]')""")
        self.sql((ROOT / "deploy/mobile-parser-hotfix.sql").read_text())
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM import_identity_reviews WHERE account_key='{account}' "
                                  "AND parser_artifact_at IS NOT NULL AND parser_superseded_at IS NULL"), "2")
        before = self.sql(f"SELECT * FROM import_quota WHERE account_key='{account}'")
        code, events = self.incremental_fixture(24, account, pages, pause_before=2)
        self.assertEqual((code, events), ("operator_pause", [("scan", 1), ("extract", 1, 0), ("extract", 1, 1), ("scan", 2)]))
        self.assertEqual(self.sql(f"SELECT parser_superseded_run FROM import_identity_reviews "
                                  f"WHERE source_key='{keys[0]}'"), "24")
        self.assertEqual(self.sql(f"SELECT parser_superseded_run FROM import_identity_reviews "
                                  f"WHERE source_key='{keys[1]}'"), "NULL")
        code, events = self.incremental_fixture(24, account, pages)
        self.assertEqual(code, "identity_review_pending")
        self.assertNotIn(("extract", 3, 0), events)
        self.assertEqual(self.sql("SELECT processed,saved FROM import_runs WHERE id=24"), "13\t9")
        self.assertEqual(self.sql(f"SELECT * FROM import_quota WHERE account_key='{account}'"), before)
        self.assertEqual(self.sql(f"SELECT parser_superseded_run,locations FROM import_identity_reviews "
                                  f"WHERE source_key='{keys[1]}'"), "24\t[[1,1],[2,0]]")
        status = worker.bridge("identity_review_list", run_id=24)
        self.assertEqual((status["unresolved"], status["technical"]), (1, 0))
        self.assertEqual(self.sql(f"SELECT locations FROM import_identity_reviews WHERE account_key='{account}' "
                                  "AND parser_artifact_at IS NULL"), "[[1,0],[3,0]]")
        self.assertEqual(self.sql(f"SELECT source_key FROM import_records WHERE run_id=24 AND source_row=0 "
                                  f"AND source_page=1"), keys[0])

    def test_incremental_first_page_then_quota(self):
        pages = {1: (("Synthetic 41", "", "0000000041", "09100000041"),),
                 2: (("Synthetic 42", "", "0000000042", "09100000042"),),
                 3: (("Synthetic 43", "", "0000000043", "09100000043"),)}
        code, events = self.incremental_fixture(41, "c" * 64, pages, limit=2)
        self.assertEqual(code, "total_limit")
        self.assertEqual(events, [("scan", 1), ("extract", 1, 0), ("scan", 2), ("extract", 2, 0)])
        self.assertEqual(self.sql("SELECT processed,total_limit,hourly_limit,delay_seconds FROM import_runs WHERE id=41"),
                         "2\t2\t2000\t1")
        self.assertEqual(self.incremental_fixture(41, "c" * 64, pages, limit=2), ("total_limit", []))

    def test_incremental_duplicate_on_same_page(self):
        account = "d" * 64
        duplicate = ("Synthetic 44", "", "0000000044", "09100000044")
        unknown = ("Synthetic Unknown", "", "", "")
        pages = {1: (duplicate, duplicate, ("Synthetic 45", "", "0000000045", "09100000045"), unknown)}
        code, events = self.incremental_fixture(44, account, pages)
        self.assertEqual(code, "identity_review_pending")
        self.assertEqual(events, [("scan", 1), ("extract", 1, 2), ("scan", 2)])
        self.assertEqual(self.sql(f"SELECT member_count,decision FROM import_identity_reviews "
                                  f"WHERE account_key='{account}' ORDER BY member_count"),
                         "2\tpending")
        self.assertEqual(self.sql(f"SELECT technical_code FROM import_identity_observations "
                                  f"WHERE account_key='{account}' AND technical_code IS NOT NULL"), "missing_mobile")

    def test_incremental_cross_page_collision_after_restart(self):
        account = "e" * 64
        duplicate = ("Synthetic 46", "", "0000000046", "09100000046")
        pages = {1: (duplicate,), 2: (("Synthetic 51", "", "0000000051", "09100000051"),
                                      ("Synthetic 52", "", "0000000052", "09100000052"))}
        code, events = self.incremental_fixture(46, account, pages, pause_before=3)
        self.assertEqual(code, "operator_pause")
        self.assertIn(("extract", 1, 0), events)
        prior = self.sql("SELECT id,pid,payload FROM import_records WHERE run_id=46 ORDER BY id")
        pages[3] = (("Synthetic Collision", "", "0000000099", "+۹۸ (۹۱۰) ۰۰۰-۰۰۴۶"),)
        code, events = self.incremental_fixture(46, account, pages)
        self.assertEqual(code, "identity_review_pending")
        self.assertNotIn(("scan", 1), events)
        self.assertNotIn(("extract", 3, 0), events)
        self.assertEqual(self.sql("SELECT id,pid,payload FROM import_records WHERE run_id=46 ORDER BY id"), prior)
        self.assertEqual(self.sql(f"SELECT locations FROM import_identity_reviews WHERE account_key='{account}'"),
                         "[[1,0],[3,0]]")

    def test_incremental_recovers_moved_checkpoint_backward(self):
        account = "f" * 64
        first = ("Synthetic 48", "", "0000000048", "09100000048")
        anchor = ("Synthetic 49", "", "0000000049", "09100000049")
        tail = ("Synthetic 50", "", "0000000050", "09100000050")
        self.incremental_fixture(48, account, {1: (first,), 2: (anchor,)}, pause_before=3)
        code, events = self.incremental_fixture(48, account, {1: (first, anchor, tail)})
        self.assertEqual(code, "end_of_list")
        self.assertEqual(events, [("scan", 2), ("scan", 1), ("extract", 1, 2), ("scan", 2)])
        self.assertEqual(self.sql("SELECT processed FROM import_runs WHERE id=48"), "3")

    def test_legacy_missing_national_review_is_reassessed_and_audited(self):
        account = "6" * 64
        key = row_identity(("", *self.legacy_row))[0]
        self.assertEqual(self.sql(f"SELECT legacy_missing_national FROM import_identity_reviews "
                                  f"WHERE account_key='{account}'"), "1")
        self.incremental_fixture(61, account, {1: (self.legacy_row,)}, pause_before=1)
        self.sql(f"""
          INSERT INTO patients(fname,lname,phone_cell,address,notes,created_by)
            VALUES('Legacy','Mobile Fixture','+98 (910) 000-0061','','',9);
          SET @pid=LAST_INSERT_ID();
          INSERT INTO import_records(account_key,source_key,run_id,source_page,source_row,display_name,mobile,
            pid,payload,payload_hash,bytes,completeness)
            VALUES('{account}','{key}',61,1,0,'Legacy Mobile Fixture','09100000061',
              @pid,'{{}}',SHA2('{{}}',256),0,'tabs_saved');
        """)
        code, events = self.incremental_fixture(61, account, {1: (self.legacy_row,)})
        self.assertEqual((code, events), ("end_of_list", [("scan", 1), ("extract", 1, 0), ("scan", 2)]))
        self.assertEqual(self.sql(f"SELECT decision,decision_version,mobile_reassessed_at IS NOT NULL,"
                                  f"mobile_reassessment_hash IS NOT NULL,applied_at IS NOT NULL "
                                  f"FROM import_identity_reviews WHERE account_key='{account}'"),
                         "pending\t0\t1\t1\t1")
        self.assertEqual(self.sql("SELECT source_key FROM import_records WHERE run_id=61"), key)
        code, _ = self.incremental_fixture(61, account, {1: (self.legacy_row,),
                                          2: (("Later Fixture", "", "", "0098 910 000 0061"),)})
        self.assertEqual(code, "identity_review_pending")
        self.assertEqual(self.sql(f"SELECT mobile_reassessed_at IS NOT NULL,applied_at IS NOT NULL "
                                  f"FROM import_identity_reviews WHERE account_key='{account}' AND source_key='{key}'"),
                         "1\t1")

    def test_mobile_mapping_ambiguity_and_missing_mobile_are_held(self):
        account = "5" * 64
        self.sql("""
          INSERT INTO patients(fname,lname,phone_cell,address,notes,created_by) VALUES
            ('Duplicate','Fixture','09100000062','','',9),
            ('Duplicate','Fixture','+98 910 000 0062','','',9);
        """)
        self.addCleanup(self.sql, "DELETE FROM patients WHERE fname='Duplicate' AND lname='Fixture'")
        pages = {1: (("Duplicate Fixture", "", "", "09100000062"),
                     ("Missing Fixture", "", "0000000063", ""),
                     ("Invalid Fixture", "", "0000000064", "0910000006"),
                     ("Unique Fixture", "", "", "۰۰۹۸ (۹۱۰) ۰۰۰-۰۰۶۵"))}
        code, events = self.incremental_fixture(62, account, pages)
        self.assertEqual(code, "identity_review_pending")
        self.assertEqual(events, [("scan", 1), ("extract", 1, 3), ("scan", 2)])
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM import_identity_reviews WHERE account_key='{account}'"), "1")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM import_identity_observations WHERE account_key='{account}' "
                                  f"AND technical_code='missing_mobile'"), "2")
        self.assertEqual(self.sql("SELECT p.phone_cell,p.national_id FROM import_records r JOIN patients p ON p.pid=r.pid "
                                  "WHERE r.run_id=62"), "09100000065\tNULL")
        other = "4" * 64
        code, events = self.incremental_fixture(65, other, {1: (pages[1][3],)})
        self.assertEqual(code, "end_of_list")
        self.assertIn(("extract", 1, 0), events)
        self.assertEqual(self.sql("SELECT COUNT(DISTINCT pid) FROM import_records WHERE run_id IN (62,65)"), "1")

    def test_save_rechecks_identity_and_finance_rolls_back(self):
        def admin_php(body, actor=89):
            return subprocess.check_output(["php", "-r", """
              require $argv[1].'/app/bootstrap.php';
              require $argv[1].'/app/import.php';
              require_once $argv[1].'/app/ui.php';
              require_once $argv[1].'/app/admin-views.php';
              $_SESSION['uid']=(int)$argv[2];
              $_SESSION['csrf']='synthetic-csrf';
            """ + body, str(self.root), str(actor)], text=True)

        account = admin_php("echo importAccount(importConfig());")
        run = 63
        self.incremental_fixture(run, account, {1: ()}, pause_before=1)
        self.sql("INSERT INTO staff(id,username,name,password_hash,role) VALUES(89,'fixture-admin','Fixture Admin','none','admin')")
        self.addCleanup(self.sql, "DELETE FROM staff WHERE id=89")
        self.addCleanup(self.sql, "UPDATE import_runs SET status='running' WHERE id=1")
        self.sql("UPDATE import_runs SET status='paused' WHERE id=1")
        mobile = "09100000063"
        profile = dict(name="Finance Fixture", mobile=mobile, national="")
        raw = (profile["name"], "", "", mobile)
        source = row_identity(("", *raw))[0]
        fingerprint = worker._identity_hash(raw)
        row = [fingerprint, source, source, None, mobile, profile]
        other_rows = []
        for n in range(5):
            details = (f"Finance Prefix {n}", "", "", f"0910000007{n}")
            key = row_identity(("", *details))[0]
            other_rows.append([worker._identity_hash(details), key, key, None, details[3], None])
        self.sql(f"""
          INSERT INTO import_checkpoints(run_id,source_key,page_no,row_no,status,error_code)
          VALUES({run},'{source}',1,5,'incomplete','financial_reconciliation_review');
        """)
        render = "importFinanceReviewPanel(importAccount(importConfig()));"
        self.assertIn("financial_reconciliation_review", admin_php(render))
        self.assertIn("ردیف ۶", admin_php(render))
        self.assertNotIn("financial_reconciliation_review", admin_php(render, actor=9))
        self.assertTrue(worker.bridge("finance_pending", run_id=run)["pending"])

        self.sql(f"UPDATE import_runs SET status='running' WHERE id={run}")
        observed = worker.bridge("identity_page", run_id=run, page=1, rows=[*other_rows, row])
        self.assertEqual(observed["rows"][5][3], source)
        identity = dict(source_key=source, name=profile["name"], mobile=mobile, national_id="",
                        page=1,row=5,profile=dict(mobile=mobile,national_id=""))
        request = dict(run_id=run, identity=identity, revisit=True,
                       snapshot={"difference_toman": -85}, identity_observation=dict(row_hash=fingerprint, source_key=source))
        event = dict(date="1405/09/04", status="ویزیت شده", practitioner="Synthetic Therapist")
        request["appointments"] = [dict(event, code="6301", time="09:00"), dict(event, code="6302", time="10:00")]
        tx = dict(date_jalali="1405/09/04", appointment_code="6301", method="synthetic receipt")
        request["transactions"] = [dict(tx, type="service_charge", amount_toman=100), dict(tx, type="payment", amount_toman=15)]
        request["forms"] = [dict(form_name="Finance fixture form", field_name="Verified field",
                                 field_type="text", sort_order=0, field_value="Fixture value")]
        # Bridge's attachment path is obtained from the isolated app config.
        temp = Path(admin_php("echo importMediaPaths()['tmp'];"))
        temp.mkdir(parents=True, exist_ok=True)
        def files():
            result = []
            for name, code, payload in (("general.pdf", "", PDF), ("visit.pdf", "6301", PDF+b"fixture")):
                path = temp / name
                path.write_bytes(payload)
                result.append(dict(name=name, code=code, date="1405/09/04", appointment_date="1405/09/04",
                                   sha256=hashlib.sha256(payload).hexdigest(), temp_path=str(path)))
            return result
        pid = self.sql(f"""
          INSERT INTO patients(fname,lname,phone_cell,address,notes,created_by)
             VALUES('Finance','Fixture','{mobile}','','',9);
          SET @pid=LAST_INSERT_ID();
          INSERT INTO physio_episodes(pid,diagnosis,body_region,assessment,goals,precautions,exercises,
                                      planned_sessions,status,created_by,created_at)
             VALUES(@pid,'','','','','','',1,'completed',9,'2026-11-25');
          INSERT INTO physio_payments(episode_id,amount_toman,reference,created_by,created_at)
             VALUES(LAST_INSERT_ID(),12,'fixture native payment',9,'2026-11-25');
          SELECT @pid;
        """)
        # A late guard fires after provisional billing, a receipt and its mapping.
        result = worker.bridge("timeline_save", **request, files=files())
        ref = result["case_ref"]
        self.assertRegex(ref, r"^[a-f0-9]{32}$")
        self.assertEqual(result["diagnostic"], "finance_existing_ledger")
        self.assertEqual(self.sql("SELECT status,counted,page_no,row_no FROM import_checkpoints WHERE run_id=63"),
                         "incomplete\t1\t1\t5")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM physio_payments p JOIN physio_episodes e ON e.id=p.episode_id WHERE e.pid={pid}"), "1")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM episode_billing b JOIN physio_episodes e ON e.id=b.episode_id WHERE e.pid={pid}"), "0")
        self.assertEqual(self.sql("SELECT appointment_code FROM boghrat_appointment_identity WHERE appointment_code IN ('6301','6302')"), "6302")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM boghrat_native_payments WHERE record_id IN (SELECT id FROM import_records WHERE run_id=63)"), "0")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM boghrat_timeline_patients WHERE record_id IN (SELECT id FROM import_records WHERE run_id=63)"), "0")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM physio_patient_documents WHERE pid={pid}"), "1")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM clinic_form_submissions WHERE pid={pid}"), "1")
        self.assertEqual(worker.bridge("timeline_save", **request, files=files()),
                         {"ok": False, "error": "finance_review_pending"})
        self.assertEqual(worker.bridge("finance_retry_locations", run_id=run), {"entries": []})

        worker.bridge("stop", run_id=run, status="complete", code="end_of_list")
        self.assertEqual(self.sql("SELECT status FROM import_runs WHERE id=63"), "blocked")
        def request_retry():
            self.assertIn(ref, admin_php(render))
            admin_php("""
              $case=q('SELECT id,last_failed_at FROM import_finance_reviews WHERE account_key=?',
                      [importAccount(importConfig())])->fetch();
              $_POST=['finance_review_id'=>$case['id'],'last_failed_at'=>$case['last_failed_at']];
              importAction('import_finance_retry');
            """)
            self.assertEqual(self.sql("SELECT status FROM import_finance_reviews WHERE run_id=63"), "retry_requested")
            self.assertEqual(worker.bridge("finance_retry_locations", run_id=run), {"entries": [{"page_no": 1}]})
            self.assertEqual(self.sql("SELECT status FROM import_runs WHERE id=63"), "blocked")
            self.sql("UPDATE import_runs SET status='running' WHERE id=63")

        request_retry()
        self.assertEqual(worker.bridge("timeline_save", **request, files=files())["case_ref"], ref)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM import_finance_reviews WHERE run_id=63"), "1")
        self.assertEqual(self.sql("SELECT processed FROM import_runs WHERE id=63"), "1")
        worker.bridge("stop", run_id=run, status="complete", code="end_of_list")
        request_retry()
        # Correct the authorized synthetic source to corroborate the prior native receipt.
        request["transactions"][1].update(amount_toman=12, method="fixture native payment", appointment_code="")
        request["snapshot"]["difference_toman"]=-88
        # The old native receipt is associated with its own episode, so retain it
        # and correct the fixture to a source outside its accounting window.
        request["appointments"][0]["date"]="1405/09/05"
        for item in request["transactions"]:
            item["date_jalali"]="1405/09/05"
        corrected_files=files()
        corrected_files[1].update(date="1405/09/05", appointment_date="1405/09/05")
        self.assertTrue(worker.bridge("timeline_save", **request, files=corrected_files)["ok"])
        self.assertEqual(self.sql("SELECT status FROM import_finance_reviews WHERE run_id=63"), "resolved")
        self.assertEqual(worker.bridge("finance_retry_locations", run_id=run), {"entries": []})
        self.assertFalse(worker.bridge("finance_pending", run_id=run)["pending"])
        self.assertEqual(self.sql("SELECT processed FROM import_runs WHERE id=63"), "1")
        corrected_files=files()
        corrected_files[1].update(date="1405/09/05", appointment_date="1405/09/05")
        self.assertTrue(worker.bridge("timeline_save", **request, files=corrected_files)["ok"])
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM episode_billing b JOIN physio_episodes e ON e.id=b.episode_id WHERE e.pid={pid}"), "1")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM physio_payments p JOIN physio_episodes e ON e.id=p.episode_id WHERE e.pid={pid}"), "2")
        worker.bridge("identity_page", run_id=run, page=2, rows=[row])
        self.assertEqual(worker.bridge("timeline_save", **request, files=files()),
                         {"ok": False, "error": "patient_identity_conflict"})
        # The synthetic database is disposable, but later regressions share it.
        self.sql(f"""
         DELETE FROM import_finance_reviews WHERE run_id=63;
         DELETE FROM boghrat_native_payments WHERE record_id IN (SELECT id FROM import_records WHERE run_id=63);
         DELETE FROM boghrat_document_occurrences WHERE record_id IN (SELECT id FROM import_records WHERE run_id=63);
         DELETE sd FROM physio_session_documents sd JOIN physio_patient_documents d ON d.id=sd.document_id WHERE d.pid={pid};
         DELETE FROM physio_patient_documents WHERE pid={pid};
         DELETE FROM boghrat_appointment_identity WHERE account_key='{account}';
         DELETE v FROM clinic_form_submission_values v JOIN clinic_form_submissions s ON s.id=v.submission_id WHERE s.pid={pid};
         DELETE FROM clinic_form_submissions WHERE pid={pid};
         DELETE b FROM episode_billing b JOIN physio_episodes e ON e.id=b.episode_id WHERE e.pid={pid};
         DELETE p FROM physio_payments p JOIN physio_episodes e ON e.id=p.episode_id WHERE e.pid={pid};
         DELETE s FROM physio_sessions s JOIN physio_episodes e ON e.id=s.episode_id WHERE e.pid={pid};
         DELETE FROM physio_episodes WHERE pid={pid};
        """)

    def test_native_transaction_and_repeat(self):
        key = row_identity(["1", "Synthetic 1", "", "0000000001", "", ""])[0]
        pid = self.sql(f"""
          INSERT INTO patients(fname,lname,national_id,phone_cell,address,notes,created_by)
          VALUES('Synthetic','1','0000000001','+98 (910) 000-0001','Native address','keep',9);
          SET @pid=LAST_INSERT_ID();
          INSERT INTO import_records(account_key,source_key,run_id,source_page,source_row,display_name,pid,payload,
             payload_hash,bytes,completeness)
          VALUES('{ACCOUNT}','{key}',1,1,0,'Synthetic 1',@pid,'{{"legacy":1}}',SHA2('{{"legacy":1}}',256),12,'tabs_saved');
          SET @record=LAST_INSERT_ID();
          INSERT INTO import_financial_transactions(record_id,event_no,tx_no,tx_type,amount_toman,method,
            date_jalali,tx_date,appointment_code,is_snapshot,payload)
          VALUES(@record,0,0,'payment',50,'کارتخوان','1405/09/04','2026-11-25','101',0,'{{}}'),
                (@record,0,1,'discount',25,'تخفیف','1405/09/04','2026-11-25','101',0,'{{}}');
          SELECT @pid;
        """)
        sessions = f"SELECT s.id FROM physio_sessions s JOIN physio_episodes e ON e.id=s.episode_id WHERE e.pid={pid}"
        episode = f"SELECT id FROM physio_episodes WHERE pid={pid}"
        record = f"SELECT id FROM import_records WHERE account_key='{ACCOUNT}' AND source_key='{key}'"
        get_ends = f"SELECT ends_at FROM physio_sessions WHERE id IN ({sessions}) ORDER BY starts_at"
        self.assertEqual(self.import_browser(1), "")
        self.assertEqual(self.sql(get_ends), "NULL\n2026-11-25 12:20:00")
        duration_cell = subprocess.check_output(["php", "-r", """
          require $argv[1].'/app/bootstrap.php';
          require_once $argv[1].'/app/permissions.php';
          require $argv[1].'/app/appointment-views.php';
          $session=q('SELECT s.* FROM physio_sessions s JOIN physio_episodes e ON e.id=s.episode_id WHERE s.ends_at IS NULL AND e.pid=?',[(int)$argv[2]])->fetch();
          appointmentCell('time',$session,['clinical'=>['diagnoses'=>['visible'=>false],'programs'=>['visible'=>false]]]);
        """, str(self.root), pid], text=True)
        self.assertIn('<small class="reception-duration"></small>', duration_cell)
        self.assertEqual(self.import_browser(1, first_duration="<br>مدت نوبت: ۲۵ دقیقه"), "")
        verified = "2026-11-25 11:25:00\n2026-11-25 12:20:00"
        self.assertEqual(self.sql(get_ends), verified)
        self.assertEqual(self.import_browser(1), "")
        self.assertEqual(self.sql(get_ends), verified)
        self.assertEqual(self.sql(f"SELECT status FROM physio_sessions WHERE id IN ({sessions}) ORDER BY starts_at"), "done\nabsent")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM boghrat_appointment_identity WHERE record_id IN ({record})"), "2")
        self.assertEqual(self.sql(f"SELECT amount_toman,reference FROM physio_payments WHERE episode_id IN ({episode})"), "50\tکارتخوان")
        self.assertEqual(self.sql(f"SELECT base_toman,discount_toman,net_toman FROM episode_billing WHERE episode_id IN ({episode})"), "100\t25\t75")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM physio_session_services WHERE session_id IN ({sessions})"), "1")
        self.assertEqual(self.sql(f"SELECT quantity_delta,affects_stock FROM inventory_movements WHERE pid={pid}"), "-2.000\t0")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM physio_patient_documents WHERE pid={pid}"), "2")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM physio_session_documents WHERE session_id IN ({sessions})"), "3")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM boghrat_document_occurrences WHERE session_id IS NULL AND record_id IN ({record})"), "1")
        self.assertEqual(self.sql(f"SELECT v.value_text FROM clinic_form_submission_values v JOIN clinic_form_submissions s ON s.id=v.submission_id WHERE s.pid={pid}"), "بله")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM sms_outbox"), "0")
        self.assertEqual(self.sql(f"SELECT payload FROM import_records WHERE id IN ({record})"), '{"legacy":1}')
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM import_financial_transactions WHERE record_id IN ({record})"), "2")
        report = subprocess.check_output(["php", "-r", """
          require $argv[1].'/app/bootstrap.php';
          require $argv[1].'/app/patient-report.php';
          $v=patientReportDetails(['pid'=>(int)$argv[2],'from'=>'2026-11-25','to'=>'2026-11-25','mode'=>'all','discount'=>'exclude']);
          echo json_encode([$v['summary']['discount'],$v['summary']['paid'],$v['summary']['balance'],count($v['importPays'])]);
        """, str(self.root), pid], text=True)
        self.assertEqual(report, "[25,50,50,0]")
        self.assertEqual(self.sql(f"SELECT address,notes FROM patients WHERE pid={pid}"), "Native address\tkeep")
        paths = self.storage / "importer/media/attached"
        self.assertEqual({(paths/name).read_bytes() for name in self.sql(f"SELECT storage_name FROM physio_patient_documents WHERE pid={pid}").splitlines()}, {PDF, base64.b64decode(PIXEL)})

    def test_zz_navigated_attachments_restore_patient_and_timeline(self):
        n = 5
        html = fixture(n).replace("101", "501").replace("102", "502")
        html = html.replace("<table>", """
          <md-select style="display:block" aria-label="appClinic: Fixture">Fixture</md-select>
          <table>""")
        html = html.replace('id="cards" hidden', 'id="cards" hidden style="height:100px;overflow:auto"')
        html = html.replace("downloads++;", """
          downloads++;
          if (name==='original.png' && !sessionStorage.left) {
           sessionStorage.left='1';
           window.onbeforeunload=e=>{e.preventDefault();e.returnValue=''};
           location.href='/original.png';
           return;
          }
          if (name==='visit.pdf') {
           window.open('/visit.pdf','_blank');return;
          }""")
        context = self.browser.new_context(offline=True, accept_downloads=True)
        self.addCleanup(context.close)
        page = context.new_page()
        def intercept(route):
            if route.request.url.endswith("/original.png"):
                route.fulfill(body=base64.b64decode(PIXEL), content_type="image/png")
            elif route.request.url.endswith("/visit.pdf"):
                route.fulfill(body=PDF, content_type="application/pdf")
            else:
                route.fulfill(body=html, content_type="text/html; charset=utf-8")
        context.route("**/*", intercept)
        page.goto(SOURCE)
        with (self.browser_run(n), patch.object(worker, "_restore_attachment_position",
                          wraps=worker._restore_attachment_position) as restore,
              patch.object(worker, "_capture_attachment_navigation",
                           side_effect=lambda page, src, route, captured, errors: route.fallback())):
            key, result = self.observed_import(page, {"source_url": SOURCE, "clinic_name": "Fixture"})
            self.assertEqual(result, "")
        restore.assert_called_once()
        self.assertEqual(page.url, SOURCE)
        self.assertEqual(context.pages, [page])
        self.assertEqual(page.evaluate("closed"), ["profile", "ehr", "profile"])
        self.assertEqual(page.evaluate("downloads"), 3)
        occurrences = self.sql(f"""
          SELECT COALESCE(a.appointment_code,'general'),d.mime,o.source_date
          FROM boghrat_document_occurrences o JOIN import_records r ON r.id=o.record_id
          JOIN physio_patient_documents d ON d.id=o.document_id AND d.pid=r.pid
          LEFT JOIN boghrat_appointment_identity a ON a.session_id=o.session_id
          WHERE r.source_key='{key}'
        """)
        self.assertCountEqual(occurrences.splitlines(), [
            "general\tapplication/pdf\t2026-11-26",
            "501\tapplication/pdf\t2026-11-25",
            "501\timage/png\t2026-11-25",
            "502\timage/png\t2026-11-25",
        ])

    def test_quick_view_form_stored_in_native_patient_record(self):
        n=84
        context=self.browser.new_context(offline=True,accept_downloads=True)
        self.addCleanup(context.close)
        page=context.new_page()
        html=fixture(n).replace("101","841").replace("102","842")
        form='<div class="ehr-records-section"><li class="ehr-form-card"><div class="formCont hidesOnSummary"><div class="smallBtnGroup"><p>فرم مشاهده‌ای تست</p><button ng-click="quickViewForm(1)" aria-label="مشاهده" onclick="reader.style.display=\'block\'">مشاهده</button></div></div></li></div>'
        html=html.replace('<section id="cards" hidden>', '<section id="cards" hidden><div class="ehr-date-card"><span class="ehr-date-card-dateLink">1405/09/06</span><div class="content">'+form+'</div></div>')
        sidebar="""<div class="raven-sidebar show" id="reader" style="display:none"><div class="raven-sidebarContent" style="height:40px;overflow:auto"><span class="raven-sidebar-close" onclick="reader.style.display='none'">X</span><form-fill><h3>فرم مشاهده‌ای تست</h3><div class="frmOnlyAnsweredCheckbox"><md-checkbox style="display:block" aria-checked="false">All</md-checkbox></div><div class="formGen-items-cont"><div><b class="darkMustard">پرسش اول؟</b><span class="pipe">-</span></div><div><b class="darkMustard">پرسش دوم؟</b><span class="pipe">پاسخ آزمایشی</span></div></div></form-fill></div></div>"""
        html+=sidebar
        page.route("**/*",lambda route:route.fulfill(body=html,content_type="text/html; charset=utf-8"))
        page.goto(SOURCE)
        with self.browser_run(n):
            key,result=self.observed_import(page,{"source_url":SOURCE})
            self.assertEqual(result,"")
            page.reload()
            key,result=self.observed_import(page,{"source_url":SOURCE})
            self.assertEqual(result,"")
        self.assertFalse(page.locator('#reader').is_visible())
        self.assertEqual(self.sql(f"""SELECT COUNT(*) FROM clinic_form_submissions s JOIN import_records r ON r.id=s.source_record_id WHERE r.source_key='{key}' AND s.source_submitted_jalali='1405/09/06'"""),"1")
        self.assertEqual(self.sql(f"""SELECT COUNT(*),SUM(v.value_text='') FROM clinic_form_submission_values v JOIN clinic_form_submissions s ON s.id=v.submission_id JOIN import_records r ON r.id=s.source_record_id WHERE r.source_key='{key}' AND s.source_submitted_jalali='1405/09/06'"""),"2\t1")

    def test_last_appointment_fallback_stores_original_date_and_avoids_duplicate(self):
        n=83
        context=self.browser.new_context(offline=True,accept_downloads=True)
        self.addCleanup(context.close)
        page=context.new_page()
        html=fixture(n,ambiguous=True).replace("101","831").replace("102","832")
        page.route("**/*",lambda route:route.fulfill(body=html,content_type="text/html; charset=utf-8"))
        page.goto(SOURCE)
        with self.browser_run(n):
            key,result=self.observed_import(page,{"source_url":SOURCE})
        self.assertEqual(result,"")
        self.assertEqual(page.evaluate("downloads"),4)
        occurrences=self.sql(f"""
           SELECT COALESCE(a.appointment_code,'general'),d.mime,o.source_date
           FROM boghrat_document_occurrences o JOIN import_records r ON r.id=o.record_id
           JOIN physio_patient_documents d ON d.id=o.document_id AND d.pid=r.pid
           LEFT JOIN boghrat_appointment_identity a ON a.session_id=o.session_id
           WHERE r.source_key='{key}'""")
        self.assertCountEqual(occurrences.splitlines(),[
          "832\tapplication/pdf\t2026-11-25","832\timage/png\t2026-11-25","general\tapplication/pdf\t2026-11-26"])
 
    def test_ownership_and_transaction_rollback(self):
        before = self.sql("SELECT COUNT(*) FROM patients")
        count = self.sql("SELECT COUNT(*) FROM physio_sessions")
        paths = self.storage / "importer/media/attached"
        old = set(paths.glob("*"))
        with patch(__name__ + ".fixture", side_effect=lambda *a, **k: original(*a, **k).replace('class="ehr-records-section">','class="ehr-records-section">کد نوبت: 999',1)):
            with self.browser_run(2), self.assertRaises(worker.Stop) as ambiguous:
                self.import_browser(2, ambiguous=True)
        self.assertEqual(ambiguous.exception.code, "timeline_attachment_ownership_unconfirmed")
        # Give this fictitious patient source codes independent of the preceding test.
        with patch(__name__ + ".fixture", side_effect=lambda *a, **k: original(*a, **k).replace("101", "201").replace("102", "202")):
            with self.browser_run(3), self.assertRaises(worker.Stop) as invalid:
                self.import_browser(3, invalid=True)
        self.assertEqual(invalid.exception.code, "attachment_format_unconfirmed")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM patients"), before)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM physio_sessions"), count)
        self.assertEqual(set(paths.glob("*")), old)

    def test_reuses_authenticated_context(self):
        context = self.browser.new_context(offline=True)
        self.addCleanup(context.close)
        page = context.new_page()
        def intercept(route):
            self.assertEqual(route.request.url, SOURCE)
            self.assertIn("synthetic_session=valid", route.request.header_value("cookie") or "")
            route.fulfill(body="<p>Reception</p>", content_type="text/html")
        context.add_cookies([{"name": "synthetic_session", "value": "valid", "url": SOURCE}])
        page.route("**/*", intercept)
        with patch.object(worker, "_open_reception", side_effect=lambda p, c, **kw: bool(p.goto(c["source_url"]).ok)):
            worker.sign_in(page, {"source_url": SOURCE}, reuse_session=True)


    def test_readiness_stop_records_location_without_finishing_checkpoint(self):
        key = "b" * 64
        self.addCleanup(self.sql, "DELETE FROM import_events WHERE run_id=22; "
                                  "DELETE FROM import_checkpoints WHERE run_id=22; "
                                  "DELETE FROM import_runs WHERE id=22;")
        self.sql("INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,storage_mb,created_by) "
                 "SELECT 22,account_key,'running',hourly_limit,total_limit,storage_mb,created_by FROM import_runs WHERE id=1;")
        self.assertTrue(worker.bridge("checkpoint_begin", run_id=22, source_key=key,
                                      page=3, row=4)["ok"])
        self.assertTrue(worker.bridge("stop", run_id=22, status="blocked", code="readiness_timeout",
                                      stage="patient_list_pagination", page=4, row=0)["ok"])
        self.assertEqual(self.sql("SELECT status,page_no,row_no FROM import_checkpoints WHERE run_id=22"),
                         "pending\t3\t4")
        self.assertEqual(self.sql("SELECT status,page_no,row_no FROM import_runs WHERE id=22"),
                         "blocked\t3\t4")
        self.assertIn("stage=patient_list_pagination page=4 row=1",
                      self.sql("SELECT message FROM import_runs WHERE id=22"))
        self.assertEqual(self.sql("SELECT code,page_no,row_no FROM import_events WHERE run_id=22"),
                         "readiness_timeout\t4\t0")

    def test_automatic_readiness_retry_guard_and_checkpoint(self):
        key="a"*64
        self.addCleanup(self.sql,"DELETE FROM import_events WHERE run_id=82; DELETE FROM import_checkpoints WHERE run_id=82; DELETE FROM import_runs WHERE id=82;")
        self.sql("INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,storage_mb,created_by) SELECT 82,account_key,'running',hourly_limit,total_limit,storage_mb,created_by FROM import_runs WHERE id=1;")
        worker.bridge("checkpoint_begin",run_id=82,source_key=key,page=2,row=2)
        args=dict(run_id=82,status="blocked",code="readiness_timeout",stage="profile_forms_tab",page=2,row=2,auto_retry=True)
        for _ in range(3):
            self.assertTrue(worker.bridge("stop",**args).get("retry"))
            self.assertEqual(self.sql("SELECT status,page_no,row_no FROM import_runs WHERE id=82"),"running\t2\t2")
        self.assertFalse(worker.bridge("stop",**args).get("retry",False))
        self.assertEqual(self.sql("SELECT status FROM import_runs WHERE id=82"),"blocked")
        self.assertEqual(self.sql("SELECT status,page_no,row_no FROM import_checkpoints WHERE run_id=82"),"pending\t2\t2")
        self.sql("UPDATE import_runs SET status='paused' WHERE id=82")
        self.assertTrue(worker.bridge("stop",**args).get("stop"))
        self.assertEqual(self.sql("SELECT status FROM import_runs WHERE id=82"),"paused")

    def test_human_identity_decision_survives_collision(self):
        account = "9" * 64
        mobile = "09100000025"
        raw = ("Synthetic 25", "", "", mobile)
        key = row_identity(("", *raw))[0]
        pages = {1: (raw,)}
        self.incremental_fixture(25, account, pages, pause_before=1)
        revision = worker._identity_hash([worker._identity_hash(raw)])
        self.sql(f"""
            INSERT INTO import_identity_reviews(account_key,source_key,revision,locations,member_count,
              member_keys,decision,evidence,decision_version,decided_by,decided_at,legacy_missing_national)
            VALUES('{account}','{key}','{revision}','[[1,0]]',1,'["{key}"]','same','["synthetic"]',1,9,NOW(),1)
        """)
        code, events = self.incremental_fixture(25, account, {1: (raw, ("Other Name", "", "0000000026", mobile))})
        self.assertEqual(code, "identity_review_pending")
        self.assertEqual(events, [("scan", 1), ("scan", 2)])
        self.assertEqual(self.sql(f"SELECT decision,decision_version,evidence,applied_at FROM import_identity_reviews "
                                  f"WHERE account_key='{account}' AND source_key='{key}'"),
                         'same\t1\t["synthetic"]\tNULL')
        self.assertEqual(self.sql("SELECT COUNT(*) FROM import_records WHERE run_id=25"), "0")

    def test_identity_queue_persists_and_blocks_completion(self):
        account = "c" * 64
        mobile = "09100000023"
        key = hashlib.sha256(f"mobile:{mobile}".encode()).hexdigest()
        self.incremental_fixture(23, account, {1: ()}, pause_before=1)
        self.sql("UPDATE import_runs SET status='running' WHERE id=23")
        self.assertTrue(worker.bridge("checkpoint_begin", run_id=23, source_key="a" * 64,
                                      page=2, row=6)["ok"])

        def sighting(name):
            raw = (name, "", "", mobile)
            source = row_identity(("", *raw))[0]
            return [worker._identity_hash(raw), source, source, None, mobile,
                    dict(name=name, mobile=mobile, national="")]

        rows = [sighting("Queue Fixture A"), sighting("Queue Fixture B")]
        for _ in range(2):
            worker.bridge("identity_page", run_id=23, page=2, rows=rows)
        original, = worker.bridge("identity_cases", run_id=23)["cases"]
        worker.bridge("stop", run_id=23, status="complete", code="end_of_list")
        self.assertEqual(self.sql("SELECT status,page_no,row_no FROM import_checkpoints WHERE run_id=23"),
                         "pending\t2\t6")
        self.assertEqual(self.sql("SELECT status FROM import_runs WHERE id=23"), "blocked")
        pending = worker.bridge("identity_review_list", run_id=23)
        self.assertEqual((pending["cases"], pending["unresolved"], pending["technical"]), ([key], 1, 0))

        self.sql(f"""UPDATE import_runs SET status='running' WHERE id=23;
            UPDATE import_identity_reviews SET decision='same',evidence='["{key}"]',
                decision_version=1,decided_by=9,decided_at=NOW() WHERE source_key='{key}'""")
        worker.bridge("identity_page", run_id=23, page=3, rows=[rows[0]])
        worker.bridge("identity_page", run_id=23, page=2, rows=[rows[1]])
        case, = worker.bridge("identity_cases", run_id=23)["cases"]
        self.assertEqual((case["decision"], case["version"], case["evidence"]), ("same", 1, [key]))
        self.assertEqual((case["locations"], case["revision"]), (original["locations"], original["revision"]))

    def test_run_21_waits_on_the_database_clock(self):
        account = self.sql("SELECT SHA2(CONCAT(username,'|',source_url,'|',clinic_name),256) "
                           "FROM import_connections WHERE id=1")
        self.addCleanup(self.sql, "DELETE FROM import_runs WHERE id=21; "
                                  "UPDATE import_runs SET status='running' WHERE id=1;")
        self.sql(f"""
            SET SESSION time_zone='+03:30';
            UPDATE import_runs SET status='paused' WHERE id=1;
            INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,delay_seconds,
                                    storage_mb,created_by,not_before)
            VALUES(21,'{account}','running',0,100,5,0,9,NOW()+INTERVAL 1 HOUR);
        """)
        with patch.dict(os.environ, {"TZ": "UTC"}):
            self.assertEqual(worker.bridge("config"), {"active": False})
            self.sql("SET SESSION time_zone='+03:30'; "
                     "UPDATE import_runs SET not_before=NOW()-INTERVAL 1 SECOND WHERE id=21")
            config = worker.bridge("config")
        self.assertTrue(config["active"])
        self.assertEqual(config["run"]["id"], 21)
        self.assertIsNone(config["connection"]["password"])
        self.assertEqual(self.sql("SELECT total_limit,hourly_limit,delay_seconds FROM import_runs "
                                  "WHERE id=21"), "100\t0\t5")

    def test_default_otp_mode_and_login_challenges_are_distinguished(self):
        context = self.browser.new_context(offline=True)
        self.addCleanup(context.close)
        page = context.new_page()
        login = "https://account.boghrat.com/auth/sso"
        page.route("**/*", lambda route: route.fulfill(body="<p>Fixture</p>", content_type="text/html"))
        page.goto(login)
        page.set_content("""<input autocomplete="one-time-code">
            <button onclick="this.hidden=true; document.querySelector('input').remove();
              document.body.insertAdjacentHTML('beforeend', '<input type=text><input type=password>')">
              ورود با رمز عبور
            </button>""")
        fields = worker.password_form(page, lambda p: worker.visible_block(
            p, signing_in=True, allow_default_otp=True))
        self.assertIsNotNone(fields)
        page.set_content("<input autocomplete='one-time-code'>")
        with self.assertRaises(worker.Stop) as otp:
            worker.visible_block(page, signing_in=True)
        self.assertEqual((otp.exception.status, otp.exception.code), ("blocked", "verification_required"))
        with patch.object(worker, "_open_reception") as reception:
            with self.assertRaises(worker.Stop) as parked:
                worker.sign_in(page, {"source_url": SOURCE}, reuse_session=True)
            reception.assert_not_called()
        self.assertEqual((parked.exception.status, parked.exception.code), ("blocked", "verification_required"))
        self.assertEqual(page.url, login)
        self.assertTrue(page.locator("input[autocomplete='one-time-code']").is_visible())
        page.goto("https://app.boghrat.com/login")
        with self.assertRaises(worker.Stop) as expired:
            worker.visible_block(page)
        self.assertEqual((expired.exception.status, expired.exception.code), ("blocked", "session_expired"))

    def test_z_empty_patient_writes_metadata_only(self):
        def empty(n, **options):
            result = original(n, **options)
            result = re.sub(r'(<div id="historyPanel" hidden>).*?(</div>\s*<div id="admission")',
                            r'\1موردی یافت نشد\2', result, flags=re.S)
            result = re.sub(r'(<section id="cards" hidden>).*?</section>', r'\1موردی یافت نشد</section>', result, flags=re.S)
            return result.replace("<b>2</b>", "<b>0</b>")
        n = 4
        context = self.browser.new_context(offline=True)
        self.addCleanup(context.close)
        page = context.new_page()
        page.route("**/*", lambda route: route.fulfill(body=empty(n), content_type="text/html; charset=utf-8"))
        page.goto(SOURCE)
        with self.browser_run(n):
            key, result = self.observed_import(page, {"source_url": SOURCE})
        self.assertEqual(result, "")
        self.assertEqual(self.sql(f"SELECT payload,bytes,completeness FROM import_records WHERE source_key='{key}'"),
                         "{}\t0\tnative")
        self.assertEqual(self.sql(f"SELECT COUNT(*) FROM physio_episodes e JOIN import_records r ON r.pid=e.pid WHERE r.source_key='{key}'"), "0")
        self.assertEqual(page.evaluate("downloads"), 0)


    def test_zzzz_streams_real_pages_and_stops_at_quota(self):
        account = "b" * 64
        run_id = 54
        self.sql(f"""INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,
                      delay_seconds,storage_mb,created_by) VALUES({run_id},'{account}','running',2000,2,1,0,9)""")
        html = fixture(54).replace("</ul>", """
            <li role="button" class="disabled" onclick="showPage(1)">keyboard_arrow_right</li>
            <li role="button" onclick="showPage(2)">keyboard_arrow_left</li></ul>""")
        html = re.sub(r'(<div id="historyPanel" hidden>).*?(</div>\s*<div id="admission")',
                      r'\1موردی یافت نشد\2', html, flags=re.S)
        html = re.sub(r'(<section id="cards" hidden>).*?</section>',
                      r'\1موردی یافت نشد</section>', html, flags=re.S).replace("<b>2</b>", "<b>0</b>")
        html += """<script>
            window.visited=[1];
            function showPage(number) {
              window.visited.push(number);
              const [active,back,next]=document.querySelectorAll('li[role=button]');
              active.textContent=number;
              back.className=number===1?'disabled':'';
              next.className=number===2?'disabled':'';
              setTimeout(()=>{
                const n=number===1?54:55;
                const row=document.querySelector('tbody tr');
                row.cells[0].textContent=number;
                row.cells[1].textContent='Synthetic '+n;
                row.cells[3].textContent=String(n).padStart(10,'0');
                row.cells[4].textContent='091'+String(n).padStart(8,'0');
                personal.textContent='اطلاعات شخصی\\nکد ملی: '+String(n).padStart(10,'0')+'\\nموبایل: '+row.cells[4].textContent;
              },100);
            }
            menu.querySelector('button').onclick=()=>{
              personal.hidden=false; historyPanel.hidden=true; admission.hidden=true;
              setMenu(false); profile.hidden=false;
            };
        </script>"""
        context = self.browser.new_context(offline=True)
        self.addCleanup(context.close)
        page = context.new_page()
        page.route("**/*", lambda route: route.fulfill(body=html, content_type="text/html; charset=utf-8"))
        page.goto(SOURCE)
        extract = worker.import_record
        calls = []

        def check_order(*args, **kwargs):
            number = args[3]
            if number == 1:
                self.assertEqual(page.evaluate("visited"), [1])
            else:
                self.assertEqual(self.sql("SELECT processed FROM import_runs WHERE id=54"), "1")
            calls.append(number)
            return extract(*args, **kwargs)

        with patch.object(worker, "RUN", run_id), patch.object(worker, "import_record", side_effect=check_order):
            with self.assertRaisesRegex(worker.Stop, "total_limit"):
                worker.traverse(page, {"source_url": SOURCE}, self.storage, {"page_no": 1, "row_no": 0})
        self.assertEqual(calls, [1, 2])
        self.assertEqual(self.sql("SELECT processed FROM import_runs WHERE id=54"), "2")
        self.assertEqual(self.sql(f"SELECT attempts FROM import_quota WHERE account_key='{account}'"), "2")
        self.assertEqual(self.sql("SELECT COUNT(*) FROM import_checkpoints WHERE run_id=54 AND status='complete'"), "2")

    def test_zzzzz_source_history_reconciles_discount_through_native_save(self):
        for run, discount, payment, settled in (
            (81, 750000, 0, 750000),
            (82, 250000, 500000, 750000),
            (83, 750000, 0, 800000),
            (84, 750000, 0, 750000),
            (85, 750000, 0, 750000),
        ):
            with self.subTest(run=run):
                details = f"<div>({discount:,} تومان تخفیف)</div>"
                if run in (84, 85):
                    card = "<div>1405/09/04</div>"
                    if run == 85:
                        card += "<div>کد نوبت: 101</div>"
                    details = card + details
                if payment:
                    details += f"<div>{payment:,}</div><div>تومان کارتخوان</div>"
                finance = f"""<div>هزینه خدمات: ۷۵۰٬۰۰۰</div>
                    <div>مجموع پرداختی: {payment:,} تومان مجموع تسویه حساب: {settled:,} تومان</div>
                    {details}<div>درآمد خدمات: 750,000</div><div>درآمد کالاها: 0</div>
                    <div>پرداختی ها: {payment:,}</div><div>تخفیف ها: {discount:,}</div>
                    <div>مابه التفاوت: 0</div>"""
                html = re.sub(r'<div>خدمات ارائه شده:.*?(?=</div>\s*<div id="admission")',
                              finance, fixture(run+100), flags=re.S)
                context = self.browser.new_context(offline=True, accept_downloads=True)
                self.addCleanup(context.close)
                page = context.new_page()
                page.route("**/*", lambda route: route.fulfill(body=html, content_type="text/html; charset=utf-8"))
                page.goto(SOURCE)
                with self.browser_run(run+100):
                    key, result = self.observed_import(page, {"source_url": SOURCE})
                    expected = "finance_review_pending" if run == 83 else ""
                    self.assertEqual(result, expected)
                    if not expected:
                        page.goto(SOURCE)
                        self.assertEqual(self.observed_import(page, {"source_url": SOURCE}), (key, ""))
                pid = self.sql(f"SELECT pid FROM import_records WHERE run_id={run+100}")
                billing = self.sql(f"""
                    SELECT base_toman,discount_toman,net_toman,fee_toman FROM episode_billing b
                    JOIN physio_episodes e ON e.id=b.episode_id WHERE e.pid={pid}
                """)
                payments = self.sql(f"""
                    SELECT amount_toman,reference FROM physio_payments p
                    JOIN physio_episodes e ON e.id=p.episode_id WHERE e.pid={pid}
                """)
                native = self.sql(f"""
                    SELECT COUNT(*) FROM boghrat_timeline_patients t
                    JOIN import_records r ON r.id=t.record_id WHERE r.run_id={run+100}
                """)
                if expected:
                    self.assertEqual((billing, payments, native), ("", "", "0"))
                    self.assertEqual(self.sql(f"SELECT status,diagnostic FROM import_finance_reviews WHERE run_id={run+100}"),
                                     "pending\tfinance_history_reconciliation")
                    continue
                net = 750000 - discount
                if run==84:
                    self.assertEqual(billing, "750000\t0\t750000\t750000")
                    self.assertEqual(self.sql(f"SELECT entry_date,entry_type,credit_toman FROM patient_account_ledger WHERE pid={pid}"), f"2026-11-25\tdiscount\t{discount}")
                else:
                    self.assertEqual(billing, f"750000\t{discount}\t{net}\t{net}")
                self.assertEqual(payments, f"{payment}\tکارتخوان" if payment else "")
                self.assertEqual(native, "1")
                self.assertEqual(self.sql(f"SELECT COUNT(*) FROM import_finance_reviews WHERE run_id={run+100}"), "0")
                report = subprocess.check_output(["php", "-r", """
                    require $argv[1].'/app/bootstrap.php';
                    require $argv[1].'/app/patient-report.php';
                    $v=patientReportDetails(['pid'=>(int)$argv[2],'from'=>'2026-11-25',
                       'to'=>'2026-11-25','mode'=>'all','discount'=>'include']);
                    echo json_encode([$v['summary']['discount'],$v['summary']['paid'],$v['summary']['balance']]);
                """, str(self.root), pid], text=True)
                self.assertEqual(report, f"[{discount},{payment},0]")


original = fixture

if __name__ == "__main__":
    unittest.main()
