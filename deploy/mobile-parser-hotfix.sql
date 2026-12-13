ALTER TABLE import_identity_observations
 ADD COLUMN IF NOT EXISTS parser_verified TINYINT NOT NULL DEFAULT 0,
 ADD COLUMN IF NOT EXISTS technical_code VARCHAR(32) CHARACTER SET ascii COLLATE ascii_bin NULL;
ALTER TABLE import_identity_reviews
 ADD COLUMN IF NOT EXISTS parser_artifact_at DATETIME NULL,
 ADD COLUMN IF NOT EXISTS parser_superseded_at DATETIME NULL,
 ADD COLUMN IF NOT EXISTS parser_superseded_run BIGINT UNSIGNED NULL;

-- Only an untouched automatic hold whose original evidence is still intact
-- and entirely lacks normalized mobile/profile evidence is eligible.
UPDATE import_identity_reviews c
 JOIN (
  SELECT old.id
  FROM import_identity_reviews old
  JOIN JSON_TABLE(old.locations, '$[*]' COLUMNS(
    page_no INT PATH '$[0]', row_no INT PATH '$[1]')) loc
  LEFT JOIN import_identity_observations o ON o.account_key=old.account_key
    AND o.page_no=loc.page_no AND o.row_no=loc.row_no
    AND o.parser_verified=0 AND o.mobile_key IS NULL AND o.profile_hash IS NULL
    AND (o.source_key=old.source_key OR o.contact_key=old.source_key OR
         o.national_key=old.source_key OR o.canonical_key=old.source_key OR
         JSON_CONTAINS(old.member_keys,JSON_QUOTE(o.source_key)))
  WHERE old.parser_artifact_at IS NULL AND old.decision='pending' AND old.decision_version=0
    AND old.decided_by IS NULL AND old.decided_at IS NULL AND old.applied_at IS NULL
    AND old.member_count>0
  GROUP BY old.id,old.member_count,old.revision
  HAVING COUNT(*)=old.member_count AND COUNT(o.row_hash)=old.member_count
   AND old.revision=CONVERT(SHA2(CONCAT('[',GROUP_CONCAT(JSON_QUOTE(o.row_hash) ORDER BY o.row_hash SEPARATOR ','),']'),256) USING ascii) COLLATE ascii_bin
 ) artifact ON artifact.id=c.id
 SET c.parser_artifact_at=NOW();
