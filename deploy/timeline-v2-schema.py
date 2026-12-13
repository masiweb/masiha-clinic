#!/usr/bin/env python3
"""Read-only preflight against the native schema contract."""
import subprocess
import sys

BASE = {
    "patients": "pid national_id phone_cell fname lname",
    "clinics": "id name",
    "staff": "id name role deleted",
    "services": "id name duration deleted",
    "import_connections": "id clinic_name total_limit hourly_limit delay_seconds",
    "import_runs": "id status account_key created_by total_limit hourly_limit delay_seconds processed",
    "import_checkpoints": "id source_key run_id status counted error_code",
    "import_records": "id pid account_key source_key completeness payload payload_hash bytes",
    "import_versions": "bytes",
    "import_patient_events": "record_id event_date appointment_code",
    "import_media": "id record_id document_id appointment_code source_date_jalali content_sha256 bytes",
    "import_financial_transactions": "record_id tx_date tx_type method is_snapshot amount_toman",
    "import_source_services": "id normalized_key",
    "import_source_service_map": "source_service_id service_id mapping_mode",
    "import_source_practitioners": "id normalized_key",
    "import_source_practitioner_map": "source_practitioner_id staff_id",
    "visit_history_links": "source_hash pid decision session_id",
    "physio_episodes": "id pid diagnosis body_region assessment goals precautions exercises planned_sessions "
                       "status created_by created_at fee_toman",
    "physio_sessions": "id episode_id therapist_id starts_at ends_at status clinic_id service_id price_snapshot",
    "physio_payments": "id episode_id amount_toman reference created_by created_at voided",
    "physio_patient_documents": "id pid title storage_name mime bytes created_at storage_area source_system "
                                 "source_record_id source_date_jalali source_appointment_code content_sha256",
    "episode_billing": "episode_id mode base_toman discount_name discount_kind discount_value discount_toman net_toman",
    "patient_account_ledger": "id pid entry_type debit_toman credit_toman source_system source_record_id entry_key voided",
    "inventory_items": "id name",
    "inventory_movements": "id item_id pid session_id request_key source_record_id appointment_code movement_type "
                           "quantity_delta total_toman occurred_on affects_stock",
    "clinic_form_submissions": "id template_id pid source_system source_record_id source_submitted_jalali source_submitted_date",
    "clinic_form_templates": "id source_system source_name title",
    "clinic_form_template_fields": "id template_id field_key label field_type sort_order source_field_name",
    "clinic_form_submission_values": "submission_id field_id value_text",
}
ADDITIONS = {
    "boghrat_timeline_clinics": "account_key clinic_id",
    "boghrat_timeline_patients": "record_id pid items_hash finance_hash imported_at",
    "boghrat_appointment_identity": "account_key appointment_code record_id session_id source_date",
    "boghrat_document_occurrences": "record_id occurrence_key document_id session_id source_date original_name",
    "physio_session_documents": "session_id document_id",
    "physio_session_services": "session_id item_key service_id amount_toman",
    "boghrat_native_payments": "record_id transaction_key payment_id",
}
UNIQUE = {
    "import_records": [("account_key", "source_key")],
    "import_checkpoints": [("run_id", "source_key")],
    "physio_patient_documents": [("pid", "content_sha256")],
    "inventory_movements": [("request_key",)],
    "clinic_form_submissions": [("source_system", "source_record_id", "template_id")],
    "clinic_form_template_fields": [("template_id", "field_key")],
    "clinic_form_submission_values": [("submission_id", "field_id")],
    "patient_account_ledger": [("entry_key",)],
    "boghrat_timeline_patients": [("record_id",)],
    "boghrat_appointment_identity": [("account_key", "appointment_code"), ("session_id",)],
    "physio_session_documents": [("session_id", "document_id")],
    "physio_session_services": [("session_id", "item_key")],
    "boghrat_native_payments": [("record_id", "transaction_key"), ("payment_id",)],
}


def verify(defaults, database, mode):
    def select(sql):
        args = ["mariadb", f"--defaults-file={defaults}", "--batch", "--skip-column-names",
                f"--database={database}", "-e", sql]
        return [line.split("\t") for line in subprocess.check_output(args, text=True).splitlines()]

    tables = dict(select("SELECT TABLE_NAME,COALESCE(ENGINE,'') FROM information_schema.TABLES "
                         "WHERE TABLE_SCHEMA=DATABASE()"))
    columns = {(table, name): sql_type for table, name, sql_type in select(
        "SELECT TABLE_NAME,COLUMN_NAME,COLUMN_TYPE FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE()"
    )}
    indexes = {}
    for table, index, col in select("SELECT TABLE_NAME,INDEX_NAME,COLUMN_NAME FROM information_schema.STATISTICS "
                                    "WHERE TABLE_SCHEMA=DATABASE() AND NON_UNIQUE=0 AND SUB_PART IS NULL "
                                    "ORDER BY SEQ_IN_INDEX"):
        indexes.setdefault((table, index), []).append(col)
    expected = BASE | ({name: fields for name, fields in ADDITIONS.items() if name in tables}
                       if mode == "--before" else ADDITIONS)
    errors = []
    for table, fields in expected.items():
        if tables.get(table, "").lower() != "innodb":
            errors.append(f"{table} must be InnoDB")
        for field in fields.split():
            if (table, field) not in columns:
                errors.append(f"Missing {table}.{field}")
        actual = {tuple(keys) for (name, _), keys in indexes.items() if name == table}
        for key in UNIQUE.get(table, []):
            if mode == "--patient-scope" and table == "boghrat_appointment_identity" and key == ("account_key", "appointment_code"):
                continue
            if key not in actual:
                errors.append(f"Missing unique key {table}({', '.join(key)})")
    if mode == "--patient-scope":
        for name in ("source_practitioner", "source_practitioner_role"):
            if ("boghrat_appointment_identity", name) not in columns:
                errors.append(f"Missing appointment {name}")
        index = select("SELECT COLUMN_NAME FROM information_schema.STATISTICS WHERE TABLE_SCHEMA=DATABASE() "
                       "AND TABLE_NAME='boghrat_appointment_identity' AND INDEX_NAME='appointment_account_code' "
                       "AND NON_UNIQUE=1 ORDER BY SEQ_IN_INDEX")
        if index != [["account_key"], ["appointment_code"]]:
            errors.append("Missing nonunique account/code evidence lookup index")
        fk = select("SELECT 1 FROM information_schema.KEY_COLUMN_USAGE WHERE TABLE_SCHEMA=DATABASE() "
                    "AND TABLE_NAME='boghrat_appointment_identity' AND COLUMN_NAME='pid' "
                    "AND REFERENCED_TABLE_NAME='patients' AND REFERENCED_COLUMN_NAME='pid'")
        if fk != [["1"]]:
            errors.append("Missing appointment patient foreign key")
        if columns.get(("boghrat_appointment_identity", "pid")) not in {"bigint", "bigint(20)"}:
            errors.append("Missing signed appointment patient ID")
        if tuple(indexes.get(("boghrat_appointment_identity", "PRIMARY"), ())) != (
                "account_key", "pid", "appointment_code"):
            errors.append("Missing patient-scoped appointment primary key")
        if ("account_key", "appointment_code") in {
            tuple(keys) for (table, _), keys in indexes.items() if table == "boghrat_appointment_identity"
        }:
            errors.append("Obsolete account-wide appointment key")
    elif mode == "--appointment-upgrade":
        if tuple(indexes.get(("boghrat_appointment_identity", "PRIMARY"), ())) != ("account_key", "appointment_code"):
            errors.append("Unexpected predecessor appointment primary key")
        if ("boghrat_appointment_identity", "pid") in columns:
            errors.append("Unexpected or partially migrated appointment patient ID")
    if mode in {"--patient-scope", "--appointment-upgrade"}:
        scope = " OR a.pid IS NULL OR a.pid<>r.pid" if mode == "--patient-scope" else ""
        if select("SELECT 1 FROM boghrat_appointment_identity a "
                  "LEFT JOIN import_records r ON r.id=a.record_id "
                  "LEFT JOIN patients p ON p.pid=r.pid "
                  "LEFT JOIN physio_sessions s ON s.id=a.session_id "
                  "LEFT JOIN physio_episodes e ON e.id=s.episode_id "
                  "WHERE p.pid IS NULL OR e.pid IS NULL OR e.pid<>r.pid "
                  "OR r.account_key<>a.account_key OR DATE(s.starts_at)<>a.source_date" + scope + " LIMIT 1"):
            errors.append("Appointment migration ownership or date mismatch")
    status = columns.get(("physio_sessions", "status"), "")
    labels = ("scheduled", "done", "cancelled", "absent")
    enum_ok = status.startswith("enum(") and all(f"'{label}'" in status for label in labels)
    # appointment-source-status.sql deliberately replaces the core enum.
    # Require the declared width, nullability and default of that schema.
    catalog_ok = status == "varchar(20)" and select(
        "SELECT IS_NULLABLE,COLUMN_DEFAULT FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='physio_sessions' AND COLUMN_NAME='status'"
    ) == [["NO", "'scheduled'"]]
    if not (enum_ok or catalog_ok):
        errors.append("Unexpected native appointment statuses")
    if errors:
        raise SystemExit("\n".join(errors))
    print("Timeline V2 schema preflight passed")


if __name__ == "__main__":
    verify(*sys.argv[1:])
