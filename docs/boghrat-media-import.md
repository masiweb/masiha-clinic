# Boghrat patient image import

## Source navigation

The importer opens **مشاهده پرونده** from the existing patient row menu. This is an in-page patient-file overlay; it must not create a new browser tab or window.

Two independent image sources are processed for every patient:

1. **عکس‌ها** — the patient-level gallery. The visible badge count is checked against the images discovered in the gallery before the scan is marked complete.
2. **نوبت‌ها** — each source appointment is selected and its **مدارک و فرم‌ها** section is inspected. Appointments are matched using their source appointment code where available, otherwise the visible date, time and practitioner. Ambiguous matches stop the run rather than assigning an image to the wrong visit.

A patient row is checkpointed as complete only after both scans finish. The worker keeps the current row cursor while media is being processed, so an interrupted media scan retries the same patient. Re-saving an identical patient payload does not increment the processed/duplicate counters.

## File handling

- Images are downloaded one at a time from the authenticated browser session.
- Accepted formats: JPEG, PNG and WebP; maximum size: 10 MiB per file.
- MIME is verified from the file signature, not trusted from the filename or response header.
- SHA-256 is used for idempotency and patient-level duplicate detection.
- Source dates and appointment codes are retained. Appointment scan keys prefer the source appointment code over list position, so a reordered visit list does not change the scan identity.
- Signed URL query strings are never stored. Only a hash of the stable URL origin/path is retained.
- Only HTTPS URLs on Boghrat subdomains, Amazon S3 and CloudFront are accepted. Unknown origins, non-image responses, count mismatches and ambiguous appointment selections stop the scan.
- A short 250 ms pause is applied between image transfers; the existing per-patient hourly limit and archive-size limit remain in force.

## Private storage and patient linking

Files move through private storage below the configured application storage root:

- `importer/media/tmp` — temporary bytes handed from the Python worker to the local PHP bridge.
- `importer/media/staged` — validated image archive awaiting patient linkage.
- `importer/media/attached` — images attached to a patient record.

The `import_media` table tracks each gallery/appointment occurrence and its document link. `import_media_scans` records completion state for each source scope. When an archive record is linked to a patient, the PHP importer moves the image into the attached area and creates a `physio_patient_documents` row with its source date and appointment code. The normal `/document` authorization path serves the attached file; the patient view groups appointment images by appointment code and shows the remaining gallery images separately.

Media bytes count toward the configured archive quota. The regular backup includes the configured storage tree, including staged and attached media.

## Deployment and verification

`deploy/install-importer.sh` applies `deploy/boghrat-media.sql` after the existing importer schema. This migration adds source metadata to patient documents and creates the media/scan tables.

Checks:

```bash
php -l app/import.php
php -l importer/bridge.php
php -l app/views.php
php -l public/index.php
python3 -m unittest -v importer/test_media.py
python3 importer/test_worker_media_ui.py
```

The browser selector tests use a synthetic DOM. A real-source pilot is still required to confirm the current Boghrat account's live tab/card markup before the worker is deployed to the active importer.
