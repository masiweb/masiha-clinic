ALTER TABLE boghrat_source_id_targets ADD COLUMN IF NOT EXISTS verified_name VARCHAR(255) NULL;
ALTER TABLE import_checkpoints ADD COLUMN IF NOT EXISTS error_detail TEXT NULL;
ALTER TABLE import_events ADD COLUMN IF NOT EXISTS target_ordinal INT UNSIGNED NULL, ADD COLUMN IF NOT EXISTS error_detail TEXT NULL;
