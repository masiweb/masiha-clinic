-- Additive. Existing importer payloads, native rows and checkpoints are retained.
CREATE TABLE IF NOT EXISTS boghrat_timeline_clinics (
 account_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 clinic_id BIGINT UNSIGNED NOT NULL,
 FOREIGN KEY (clinic_id) REFERENCES clinics(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS boghrat_timeline_patients (
 record_id BIGINT UNSIGNED PRIMARY KEY,
 pid BIGINT NOT NULL,
 items_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 finance_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 imported_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY (record_id) REFERENCES import_records(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS boghrat_appointment_identity (
 account_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 appointment_code VARCHAR(40) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 record_id BIGINT UNSIGNED NOT NULL,
 session_id BIGINT UNSIGNED NOT NULL,
 source_date DATE NOT NULL,
 PRIMARY KEY (account_key, appointment_code),
 UNIQUE KEY (session_id),
 FOREIGN KEY (record_id) REFERENCES import_records(id),
 FOREIGN KEY (session_id) REFERENCES physio_sessions(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS physio_session_documents (
 session_id BIGINT UNSIGNED NOT NULL,
 document_id BIGINT UNSIGNED NOT NULL,
 PRIMARY KEY (session_id, document_id),
 FOREIGN KEY (session_id) REFERENCES physio_sessions(id) ON DELETE CASCADE,
 FOREIGN KEY (document_id) REFERENCES physio_patient_documents(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS boghrat_document_occurrences (
 record_id BIGINT UNSIGNED NOT NULL,
 occurrence_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 document_id BIGINT UNSIGNED NOT NULL,
 session_id BIGINT UNSIGNED NULL,
 source_date DATE NOT NULL,
 original_name VARCHAR(255) NOT NULL,
 PRIMARY KEY (record_id, occurrence_key),
 FOREIGN KEY (record_id) REFERENCES import_records(id),
 FOREIGN KEY (document_id) REFERENCES physio_patient_documents(id) ON DELETE CASCADE,
 FOREIGN KEY (session_id) REFERENCES physio_sessions(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS boghrat_native_payments (
 record_id BIGINT UNSIGNED NOT NULL,
 transaction_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 payment_id BIGINT UNSIGNED NOT NULL,
 PRIMARY KEY (record_id, transaction_key),
 UNIQUE KEY (payment_id),
 FOREIGN KEY (record_id) REFERENCES import_records(id),
 FOREIGN KEY (payment_id) REFERENCES physio_payments(id)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS physio_session_services (
 session_id BIGINT UNSIGNED NOT NULL,
 item_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 service_id BIGINT UNSIGNED NOT NULL,
 amount_toman BIGINT NULL,
 PRIMARY KEY (session_id, item_key),
 FOREIGN KEY (session_id) REFERENCES physio_sessions(id) ON DELETE CASCADE
) ENGINE=InnoDB;
