CREATE TABLE IF NOT EXISTS import_identity_observations (
 account_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 page_no INT UNSIGNED NOT NULL,
 row_no INT UNSIGNED NOT NULL,
 row_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 source_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 contact_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
 canonical_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
 PRIMARY KEY (account_key,page_no,row_no),
 KEY source_lookup (account_key,source_key),
 KEY contact_lookup (account_key,contact_key),
 KEY canonical_lookup (account_key,canonical_key)
) ENGINE=InnoDB;
