# Live engine release — main

The main branch packages the production importer source with a sanitized 106-table schema and reference defaults. No patient data, credentials, live browser profile, backups or operational sequence counters are shipped.

## Fresh Ubuntu 24.04 installation

```bash
git clone --branch main https://github.com/masiweb/masiha-clinic.git
cd masiha-clinic
sudo bash setup.sh clinic.example.com
```

The installer refuses an existing configuration or database. It generates target-local credentials, installs the schema, Playwright, shared display and ID-only timer. The importer is granted write access to the private importer and patient-photo directories while retaining ProtectSystem=strict. No import starts without a manager's request.

For an IP-only test host use `sudo bash setup.sh SERVER_IP --ip-only`. The browser gateway requires HTTPS.

1. Read the initial administrator credentials locally from `/etc/masiha-clinic/install.json`; never commit them.
2. Sign in over HTTPS and open /imports. Configure the actual account and exact clinic name, next case number, and enable automatic patient registration. Set a positive total limit or zero for unlimited; the initial default is 300. Hourly and disk limits still apply.
3. Run `sudo systemctl start masiha-manual-browser.service` after configuring the account. The browser button opens a new tab and connects automatically. Complete the source login manually.
4. Start from page 1 / row 1. A new run scans the list from the beginning and skips previously verified records. Resume preserves the prior run. Reset imported data is a separate administrator-confirmed operation; it requires a stopped worker, verifies ownership, and creates private backups before deleting. It refuses ambiguous/manual/legacy records. Backup files remain private under `/var/lib/masiha-clinic/import-reset-backups`.
5. The dashboard polls progress, media and financial reviews. Missing profile photos are not errors; photo download or storage failures are recorded separately.
6. Keep VNC/CDP/Websockify loopback-only. Do not expose 5900, 6080 or 9222 publicly. The HTTPS gateway enforces an administrator session and same-origin WebSocket checks.

## Boundaries

This is a code release for a new empty server, not an operational database backup. In-place upgrades are not validated. Do not run legacy upgrade scripts on production. The previous release passed clean-install CI; the current commit requires its own CI result. Unlimited traversal was tested with synthetic data; full real-source traversal and the dashboard's destructive reset have not been end-to-end validated. A fresh authorized Boghrat session and transfer must be tested manually. The production server is not modified by publishing this release.

## Appointment status and attachment handling

The fresh schema supports explicit source-specific appointment status codes. Unknown labels are catalogued without assuming clinical or billing semantics; missing status remains a review case. Verified attachment navigation is captured without leaving the chart. Record-local failures enter the review queue. The source-specific status schema migration is included for reference; in-place upgrades still require a separately validated plan.
