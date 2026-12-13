ALTER TABLE patients ADD COLUMN IF NOT EXISTS phone_cell_secondary VARCHAR(20) NULL AFTER phone_cell;
