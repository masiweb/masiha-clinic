ALTER TABLE import_identity_observations
 ADD COLUMN IF NOT EXISTS mobile_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
 ADD COLUMN IF NOT EXISTS national_key CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
 ADD COLUMN IF NOT EXISTS profile_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
 ADD COLUMN IF NOT EXISTS mobile_observed TINYINT NOT NULL DEFAULT 0,
 ADD INDEX IF NOT EXISTS mobile_lookup (account_key,mobile_key),
 ADD INDEX IF NOT EXISTS national_lookup (account_key,national_key);
ALTER TABLE import_identity_reviews
 ADD COLUMN IF NOT EXISTS mobile_reassessed_at DATETIME NULL,
 ADD COLUMN IF NOT EXISTS mobile_reassessment_hash CHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
 ADD COLUMN IF NOT EXISTS legacy_missing_national TINYINT NOT NULL DEFAULT 0;
UPDATE import_identity_reviews c
 JOIN import_identity_observations o ON o.account_key=c.account_key
  AND o.source_key=c.source_key AND o.source_key=o.contact_key
  AND o.canonical_key IS NULL AND o.mobile_observed=0
 SET c.legacy_missing_national=1
 WHERE c.member_count=1 AND c.decision='pending' AND c.decision_version=0
  AND c.decided_by IS NULL AND c.decided_at IS NULL AND c.applied_at IS NULL
  AND c.locations=CONCAT('[[',o.page_no,',',o.row_no,']]')
  AND c.revision=CONVERT(SHA2(CONCAT('["',o.row_hash,'"]'),256) USING ascii) COLLATE ascii_bin;
