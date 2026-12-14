# Live engine release — main

The main branch packages the production importer source with a sanitized 106-table schema and reference defaults. No patient data, credentials, live browser profile, backups or operational sequence counters are shipped.

## Fresh Ubuntu 24.04 installation

```bash
git clone --branch main https://github.com/masiweb/masiha-clinic.git
cd masiha-clinic
sudo bash setup.sh clinic.example.com
```

The installer refuses an existing configuration or database. It generates target-local credentials, installs the complete ordered schema, report exporter, Playwright and Chromium, Xvfb, x11vnc, noVNC, Websockify, importer and SMS timers, authenticated Nginx gateway and backup job. The account-scoped Chromium supervisor starts automatically, switches profiles when the configured account changes, and retains private profiles across reboot. The importer has explicit writable private importer, document and patient-photo directories while retaining ProtectSystem=strict. No import starts without a manager's request. The importer timer checks for queued work every 10 seconds after inactivity; deliberate security blocks remain blocked.

For an IP-only test host use `sudo bash setup.sh SERVER_IP --ip-only`. The browser gateway requires HTTPS.

### Display initial administrator credentials

Run this command on the installed server to display only the initial admin username and password, without exposing other installation secrets:

```bash
sudo python3 -c 'import json; d=json.load(open("/etc/masiha-clinic/install.json")); print("Username:", d["admin_user"]); print("Password:", d["admin_password"])'
```

Keep the output private. The installation file is not updated when the administrator changes their password in the application.

1. Read the initial administrator credentials locally using the command above; never commit them.
2. Sign in over HTTPS and open /imports. Configure the actual account and exact clinic name, next case number, and enable automatic patient registration. Set a positive total limit or zero for unlimited; the initial default is 300. Hourly and disk limits still apply.
3. The browser starts automatically. After configuring the account, allow the supervisor to switch profiles; the browser button opens a new tab and connects automatically. Navigate to the official Boghrat login page and complete source login if needed. No manual systemd setup is required.
4. Start from page 1 / row 1. A new run scans the list from the beginning and skips previously verified records. Resume preserves the prior run. Reset imported data is a separate administrator-confirmed operation; it requires a stopped worker, verifies ownership, and creates private backups before deleting. It refuses ambiguous/manual/legacy records. Backup files remain private under `/var/lib/masiha-clinic/import-reset-backups`.
5. The dashboard polls progress, media and financial reviews. Missing profile photos are not errors; photo download or storage failures are recorded separately.
6. Keep VNC/CDP/Websockify loopback-only. Do not expose 5900, 6080 or 9222 publicly. The HTTPS gateway enforces an administrator session and same-origin WebSocket checks.

## Verify or repair a compatible installation

Run the installed checks:

```bash
sudo bash /var/www/masiha-clinic/deploy/check-install.sh https://clinic.example.com
```

For the matching application/schema already installed, obtain a separate clean checkout of this release and run:

```bash
sudo bash deploy/repair-runtime.sh https://clinic.example.com
```

The repair compares application code and all ordered SQL files before replacing runtime assets. It preserves configuration, certificates, clinical storage, database content, and importer timer state. It creates a private infrastructure snapshot and will not mark the release repaired until checks succeed. A partial failure requires investigation before resuming the importer. This is not a general in-place database upgrade.

The runtime checks include actual loopback listeners and CDP, RFB and WebSocket handshakes, Playwright attachment, PHP/DB access, writable data directories, PDF/XLSX Python imports, noVNC assets and unauthenticated HTTPS gateway rejection. They do not authenticate to Boghrat or transfer patients. HTTP-only staging cannot exercise the browser gateway until TLS is enabled.

Security: ports 5900, 6080 and 9222 have no public listeners; their access boundary is the dedicated trusted host plus the HTTPS administrator gateway. Do not share the machine with untrusted local users. The Playwright-compatible Chromium runs without its internal sandbox, as the non-root service account with systemd filesystem restrictions; treat the viewer as administrator-only and visit trusted source pages. Do not forward the loopback ports externally.

## Historical source catalog bootstrap

The installed source-ID worker may create an inactive historical practitioner placeholder for a verified source practitioner label when no safe existing mapping is available. It has a random password, no permissions, and cannot log in. A recognized source role is retained as appointment metadata; missing or unfamiliar role labels do not block the import. Existing explicit mappings are honored, and ambiguous or conflicting mappings are never silently overwritten. Clinic display names are descriptive metadata, not an import gate: the worker uses an existing account mapping or exact clinic match, then falls back to the existing default clinic rather than creating or renaming a clinic automatically. The worker's `MASIHA_BOOTSTRAP_SOURCE_CATALOG` setting enables this behavior only for source-ID imports; legacy callers and unset settings retain strict review behavior.

The browser and Playwright controller share an owner-only artifact directory outside the systemd private /tmp namespace. Keep `PrivateTmp=true`; the installed CI smoke test now downloads an actual synthetic file through the shared CDP driver. The CPU quota is one full logical core (100%, matching the previously deployed worker), not the entire two-core host.

A runtime-only repair does not upgrade changed importer code. Do not deploy this engine change over a running importer or replay the fresh database schema; a separate compatible code upgrade must be validated before in-place deployment.

## Boundaries

This is a code release for a new empty server, not an operational database backup. In-place upgrades are not validated. Do not run legacy upgrade scripts on production. The previous release passed clean-install CI; the current commit requires its own CI result. Unlimited traversal was tested with synthetic data; full real-source traversal and the dashboard's destructive reset have not been end-to-end validated. A fresh authorized Boghrat session and transfer must be tested manually. The production server is not modified by publishing this release.

## Appointment status and attachment handling

The fresh schema supports explicit source-specific appointment status codes. Unknown labels are catalogued without assuming clinical or billing semantics; missing status remains a review case. Verified attachment navigation is captured without leaving the chart. Record-local failures enter the review queue. The source-specific status schema migration is included for reference; in-place upgrades still require a separately validated plan.
