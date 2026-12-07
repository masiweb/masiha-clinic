CREATE TABLE IF NOT EXISTS boghrat_source_id_live_runs (
 run_id BIGINT UNSIGNED PRIMARY KEY,
 created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(run_id) REFERENCES boghrat_source_id_runs(run_id)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS boghrat_source_id_live_targets (
 run_id BIGINT UNSIGNED NOT NULL,
 ordinal INT UNSIGNED NOT NULL,
 page_no INT UNSIGNED NOT NULL,
 row_no INT UNSIGNED NOT NULL,
 PRIMARY KEY(run_id,ordinal),
 FOREIGN KEY(run_id,ordinal) REFERENCES boghrat_source_id_targets(run_id,ordinal),
 FOREIGN KEY(run_id) REFERENCES boghrat_source_id_live_runs(run_id)
) ENGINE=InnoDB;
