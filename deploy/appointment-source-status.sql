-- Retain existing status values and permit catalogued source codes.
ALTER TABLE physio_sessions MODIFY status VARCHAR(20) NOT NULL DEFAULT 'scheduled';
