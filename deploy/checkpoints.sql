CREATE TABLE IF NOT EXISTS import_checkpoints (
  id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  run_id BIGINT UNSIGNED NOT NULL,
  source_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  page_no INT UNSIGNED NOT NULL,
  row_no INT UNSIGNED NOT NULL,
  status ENUM('pending','incomplete','complete') NOT NULL DEFAULT 'pending',
  counted TINYINT NOT NULL DEFAULT 0,
  revisited TINYINT NOT NULL DEFAULT 0,
  error_code VARCHAR(80) NOT NULL DEFAULT '',
  UNIQUE KEY (run_id,source_key),
  KEY (run_id,status,revisited,id)
) ENGINE=InnoDB;
