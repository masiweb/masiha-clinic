-- Source dates may be unknown. Preserve attribution provenance for each occurrence.
ALTER TABLE boghrat_document_occurrences
 MODIFY COLUMN source_date DATE NULL,
 ADD COLUMN IF NOT EXISTS assignment_basis VARCHAR(40) NOT NULL DEFAULT '';
