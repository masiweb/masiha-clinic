-- Boghrat patient images: resumable, per-occurrence archive and secure attachment storage.
-- All image bytes remain under the private importer storage until the patient is linked.
ALTER TABLE physio_patient_documents
  ADD COLUMN IF NOT EXISTS storage_area VARCHAR(24) NOT NULL DEFAULT 'documents' AFTER storage_name,
  ADD COLUMN IF NOT EXISTS source_system VARCHAR(32) NULL AFTER document_type_id,
  ADD COLUMN IF NOT EXISTS source_record_id BIGINT UNSIGNED NULL AFTER source_system,
  ADD COLUMN IF NOT EXISTS source_event_no INT NULL AFTER source_record_id,
  ADD COLUMN IF NOT EXISTS source_date_jalali VARCHAR(20) NULL AFTER source_event_no,
  ADD COLUMN IF NOT EXISTS source_appointment_code VARCHAR(40) NULL AFTER source_date_jalali,
  ADD COLUMN IF NOT EXISTS content_sha256 CHAR(64) NULL AFTER source_appointment_code;

ALTER TABLE physio_patient_documents
  ADD INDEX IF NOT EXISTS idx_patient_docs_source_event (pid,source_system,source_record_id,source_event_no),
  ADD UNIQUE INDEX IF NOT EXISTS uq_patient_docs_content (pid,content_sha256);

CREATE TABLE IF NOT EXISTS import_media (
  id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
  record_id BIGINT UNSIGNED NOT NULL,
  source_key CHAR(64) NOT NULL,
  source_scope VARCHAR(20) NOT NULL,
  event_no INT NULL,
  appointment_code VARCHAR(40) NOT NULL DEFAULT '',
  source_date_jalali VARCHAR(20) NOT NULL DEFAULT '',
  source_identity_hash CHAR(64) NOT NULL DEFAULT '',
  original_name VARCHAR(255) NOT NULL DEFAULT '',
  mime VARCHAR(60) NOT NULL,
  bytes INT UNSIGNED NOT NULL,
  content_sha256 CHAR(64) NOT NULL,
  storage_name VARCHAR(96) NOT NULL,
  document_id BIGINT UNSIGNED NULL,
  status VARCHAR(20) NOT NULL DEFAULT 'stored',
  error_code VARCHAR(80) NOT NULL DEFAULT '',
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_import_media_source (record_id,source_key),
  KEY idx_import_media_record_scope (record_id,source_scope,event_no),
  KEY idx_import_media_content (record_id,content_sha256),
  KEY idx_import_media_document (document_id),
  KEY idx_import_media_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS import_media_scans (
  record_id BIGINT UNSIGNED NOT NULL,
  scope_key VARCHAR(80) NOT NULL,
  source_scope VARCHAR(20) NOT NULL,
  event_no INT NULL,
  expected_count INT UNSIGNED NOT NULL DEFAULT 0,
  found_count INT UNSIGNED NOT NULL DEFAULT 0,
  saved_count INT UNSIGNED NOT NULL DEFAULT 0,
  status VARCHAR(20) NOT NULL DEFAULT 'pending',
  error_code VARCHAR(80) NOT NULL DEFAULT '',
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (record_id,scope_key),
  KEY idx_import_media_scans_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
