CREATE TABLE IF NOT EXISTS boghrat_source_id_runs (
 run_id BIGINT UNSIGNED PRIMARY KEY,
 target_count INT UNSIGNED NOT NULL,
 created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(run_id) REFERENCES import_runs(id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS boghrat_source_id_targets (
 run_id BIGINT UNSIGNED NOT NULL,
 ordinal INT UNSIGNED NOT NULL,
 source_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 source_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 row_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
 profile_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
 PRIMARY KEY(run_id,ordinal),
 UNIQUE KEY(run_id,source_id), UNIQUE KEY(run_id,source_key),
 FOREIGN KEY(run_id) REFERENCES boghrat_source_id_runs(run_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS boghrat_patient_source_ids (
 account_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 boghrat_patient_id VARCHAR(128) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 record_id BIGINT UNSIGNED NOT NULL,
 pid BIGINT NOT NULL,
 first_seen_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 last_seen_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
 PRIMARY KEY(account_key,boghrat_patient_id),
 UNIQUE KEY(account_key,record_id),
 UNIQUE KEY(account_key,pid),
 FOREIGN KEY(record_id) REFERENCES import_records(id)
) ENGINE=InnoDB;
