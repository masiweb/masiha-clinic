-- Apply only after the appointment-scope ownership preflight has passed.
-- The staging installer backs up the private database before any DDL.
ALTER TABLE boghrat_appointment_identity ADD COLUMN IF NOT EXISTS pid BIGINT NULL AFTER account_key;
UPDATE boghrat_appointment_identity a JOIN import_records r ON r.id=a.record_id
 SET a.pid=r.pid WHERE a.pid IS NULL;
ALTER TABLE boghrat_appointment_identity
 MODIFY pid BIGINT NOT NULL,
 ADD COLUMN source_practitioner VARCHAR(255) NULL,
 ADD COLUMN source_practitioner_role VARCHAR(16) NULL,
 DROP PRIMARY KEY,
 ADD PRIMARY KEY (account_key,pid,appointment_code),
 ADD KEY appointment_account_code (account_key,appointment_code),
 ADD CONSTRAINT fk_boghrat_appointment_patient FOREIGN KEY (pid) REFERENCES patients(pid);
