#!/usr/bin/env python3
"""Release package and disposable-install invariants. No production data is used."""
import argparse
import pathlib
import re
import subprocess

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "deploy/live-schema.sql"

def require(condition, message):
    if not condition:
        raise SystemExit(message)

def query(sql):
    return subprocess.check_output(["mariadb", "--batch", "--skip-column-names", "masiha_clinic", "-e", sql], text=True).strip()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--installed", action="store_true")
    args = parser.parse_args()
    sql = SCHEMA.read_text()
    require(not re.search(r"(?im)^\s*(INSERT|REPLACE|UPDATE|DELETE|LOAD DATA|DROP|ALTER|GRANT|CALL)\b", sql), "Unexpected data or modification statements in schema")
    require(not re.search(r"\bAUTO_INCREMENT=\d+", sql), "Operational sequence counter found")
    tables = set(re.findall(r"(?m)^CREATE TABLE `([^`]+)`", sql))
    require(len(tables) == 106, "Unexpected live schema table count")
    required = {"import_checkpoints", "boghrat_source_id_runs", "boghrat_source_id_targets", "boghrat_source_id_live_runs", "boghrat_source_id_live_targets", "boghrat_patient_source_ids", "boghrat_timeline_patients", "import_identity_reviews", "import_finance_reviews"}
    require(required <= tables, "Missing live engine tables")
    if args.installed:
        installed = set(query("SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()").splitlines())
        require(tables == installed, "Installed schema differs from release")
        for table in sorted(required | {"patients", "physio_sessions", "import_runs", "import_records", "import_media", "physio_patient_documents", "clinic_form_submissions", "import_financial_transactions"}):
            require(query(f"SELECT COUNT(*) FROM `{table}`") == "0", f"Fresh install must have no operational rows: {table}")
        require(query("SELECT COUNT(*) FROM import_connections WHERE id=1 AND total_limit=300 AND COALESCE(username,'')=''") == "1", "Unexpected initial connection configuration")
        require(query("SELECT COUNT(*) FROM staff WHERE role='admin'") == "1", "Expected exactly one initial administrator")
    print("Live release invariants passed")

if __name__ == "__main__":
    main()
