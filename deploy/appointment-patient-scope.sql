-- Reject unresolved or inconsistent ownership before the first implicit DDL commit.
DELIMITER //
BEGIN NOT ATOMIC
 IF EXISTS (
  SELECT 1
  FROM boghrat_appointment_identity a
  JOIN import_records r ON r.id=a.record_id
  JOIN physio_sessions s ON s.id=a.session_id
  JOIN physio_episodes e ON e.id=s.episode_id
  LEFT JOIN patients p ON p.pid=r.pid
  WHERE p.pid IS NULL OR r.pid<>e.pid OR BINARY r.account_key<>a.account_key
 ) THEN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Appointment scope migration rejected inconsistent ownership';
 END IF;
END//
DELIMITER ;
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
