#!/usr/bin/env python3
"""Exercise the release schema and backup/restore on a private synthetic server."""
import argparse
from pathlib import Path
import os
import json
import secrets
import subprocess
import sys
import tempfile
import time
import clinic_http
import scope_upgrade

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "deploy"))
from schema_plan import apply_empty, steps


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clean-room", action="store_true")
    parser.add_argument("--legacy-importer", action="store_true")
    parser.add_argument("--scope-upgrade", action="store_true")
    parser.add_argument("--clinic-http", action="store_true")
    args = parser.parse_args()
    plan = list(steps())
    print(f"Ordered schema: {len(plan)} checked files", flush=True)
    if not args.clean_room:
        return
    with tempfile.TemporaryDirectory(prefix="schema-") as work:
        root = Path(work)
        socket = root / "db.sock"
        datadir = root / "db"
        subprocess.run(["mariadb-install-db", "--no-defaults", f"--datadir={datadir}",
                        "--auth-root-authentication-method=normal", "--skip-test-db"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        server = subprocess.Popen(["mariadbd", "--no-defaults", "--skip-networking",
                                   f"--datadir={datadir}", f"--socket={socket}",
                                   f"--pid-file={root / 'db.pid'}", f"--log-error={root / 'db.log'}",
                                   *(["--user=root"] if os.getuid() == 0 else [])])
        flags = ["--no-defaults", f"--socket={socket}", "-uroot"]
        client = ["mariadb", *flags]

        def query(database, sql):
            return subprocess.check_output([*client, "-NB", *([database] if database else []), "-e", sql],
                                           text=True).strip()

        try:
            until = time.monotonic() + 20
            while not socket.exists() and server.poll() is None and time.monotonic() < until:
                time.sleep(.1)
            assert socket.exists() and query(None, "SELECT @@skip_networking") == "1"
            for db in ("synthetic", "restored"):
                query(None, f"CREATE DATABASE {db} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
            apply_empty(client, "synthetic", query, subprocess.run)
            try:
                apply_empty(client, "synthetic", query, subprocess.run)
            except RuntimeError as err:
                assert "empty database" in str(err)
            else:
                raise AssertionError("Reinitialization accepted a non-empty schema")
            required = ("patients", "physio_sessions", "import_runs", "import_records", "import_media",
                        "physio_patient_documents", "clinic_form_submissions", "import_financial_transactions",
                        "boghrat_patient_source_ids", "boghrat_source_id_live_targets", "import_checkpoints")
            for table in required:
                assert query("synthetic", f"SELECT COUNT(*) FROM {table}") == "0", table
            assert query("synthetic", "SELECT GROUP_CONCAT(COLUMN_NAME ORDER BY SEQ_IN_INDEX) "
                         "FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE() "
                         "AND TABLE_NAME='boghrat_appointment_identity' AND INDEX_NAME='PRIMARY'") == "account_key,pid,appointment_code"
            query("synthetic", "INSERT INTO settings(`key`,value) VALUES('synthetic_backup_probe','آزمایشی')")
            dump = ["mariadb-dump", *flags, "--single-transaction", "--skip-comments",
                    "--skip-dump-date", "--order-by-primary"]
            backup = subprocess.check_output([*dump, "synthetic"])
            subprocess.run([*client, "restored"], input=backup, check=True)
            assert subprocess.check_output([*dump, "restored"]) == backup
            print("Passed empty initialization, repeat rejection, scoped identity key and byte-identical SQL backup/restore")
            config = root / "config.php"
            values = dict(dsn=f"mysql:unix_socket={socket};dbname=synthetic;charset=utf8mb4",
                          user="root", password="", secret=secrets.token_hex(32), storage=work)
            token = secrets.token_urlsafe(24)
            config.write_text(subprocess.check_output(["php", "-r",
                'echo "<?php return ".var_export(json_decode(stream_get_contents(STDIN),true),true).";";'],
                input=json.dumps(values), text=True))
            config.chmod(0o600)
            env = dict(os.environ, MASIHA_CONFIG=str(config), MASIHA_TEST_SOCKET=str(socket))
            subprocess.run(["php", str(ROOT / "deploy/seed.php")],
                           input=json.dumps(dict(admin_user="synthetic_admin", admin_password=token)),
                           env=env, text=True, check=True)
            assert query("synthetic", "SELECT COUNT(*) FROM staff WHERE role='admin'") == "1"
            output = subprocess.check_output(["php", "-r",
                '$_SERVER["REQUEST_URI"]="/health";require "public/index.php";'], cwd=ROOT, env=env, text=True)
            assert json.loads(output)["ok"] is True
            print("Passed synthetic credential seeding and application health")
            query("synthetic", """INSERT INTO staff(id,username,name,password_hash,role) VALUES
                (91,'synthetic_therapist_a','Synthetic Therapist A','no-login','therapist'),
                (92,'synthetic_therapist_b','Synthetic Therapist B','no-login','therapist'),
                (93,'synthetic_finance','Synthetic Finance','no-login','finance');
                INSERT INTO patients(pid,fname,lname,address,notes,providerID,created_by) VALUES
                (91,'Synthetic','A','','',91,91), (92,'Synthetic','B','','',92,92)""")
            for actor, expected in ((1,[True,True]),(91,[True,False]),(92,[False,True]),(93,[False,False])):
                output = subprocess.check_output(["php", "-r",
                    'require "app/bootstrap.php"; $_SESSION=["uid"=>(int)$argv[1]]; '
                    'echo json_encode([patientAllowed(91),patientAllowed(92)]);', str(actor)],
                    cwd=ROOT, env=env, text=True)
                assert json.loads(output) == expected, actor
            print("Passed synthetic patient-scope isolation for two therapists, admin, and finance")

            subprocess.run(["php", str(ROOT / "tests/otp.php")], env=env, check=True)

            if args.scope_upgrade:
                scope_upgrade.verify(client, query, plan, dump)

            if args.clinic_http:
                clinic_http.run(ROOT, root, env)

            if args.legacy_importer:
                subprocess.run([sys.executable, str(ROOT / "tests/importer.py")], env=env, check=True)

        finally:
            server.terminate()
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    main()
