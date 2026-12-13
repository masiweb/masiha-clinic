CREATE TABLE IF NOT EXISTS import_identity_reviews (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 account_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 source_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 revision CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 locations LONGTEXT NOT NULL,
 member_count INT UNSIGNED NOT NULL,
 member_keys LONGTEXT NOT NULL,
 decision ENUM('pending','separate','same') NOT NULL DEFAULT 'pending',
 evidence LONGTEXT NOT NULL,
 decision_version BIGINT UNSIGNED NOT NULL DEFAULT 0,
 decided_by BIGINT UNSIGNED NULL,
 decided_at DATETIME NULL,
 applied_at DATETIME NULL,
 UNIQUE KEY account_source (account_key,source_key),
 KEY account_applied (account_key,applied_at)
) ENGINE=InnoDB;
