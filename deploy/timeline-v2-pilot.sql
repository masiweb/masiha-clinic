-- Apply only while the importer is stopped. This sets limits and creates no run.
UPDATE import_connections
SET total_limit=100, hourly_limit=0, delay_seconds=5
WHERE id=1 AND NOT EXISTS (SELECT 1 FROM import_runs WHERE status='running');
