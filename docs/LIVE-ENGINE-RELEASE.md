# Live engine release candidate

Fresh-install candidate based on the production source observed on 2026-12-07. The 106-table schema contains definitions only, with production sequence counters removed. No patient rows, credentials, live profile, backups or historical run IDs are shipped.

## Fresh Ubuntu 24.04 installation (pending isolated verification)

```bash
git clone --branch release/live-engine-candidate https://github.com/masiweb/masiha-clinic.git
cd masiha-clinic
sudo bash setup.sh clinic.example.com
```

The installer refuses an existing application configuration or database. It generates new credentials on the target host, initializes the empty live schema and reference defaults, installs the pinned Playwright runtime and shared display, and starts the identifier-only timer. No transfer starts until a manager explicitly requests it. For a test host without a domain use `sudo bash setup.sh SERVER_IP --ip-only`; the browser WebSocket intentionally requires HTTPS.

1. Read initial administrator credentials locally from `/etc/masiha-clinic/install.json`; never share them in Git.
2. Sign in over HTTPS, open /imports and configure the actual account, exact clinic name, transfer parameters (300 targets) and the auto-registration policy.
3. Run `sudo systemctl start masiha-manual-browser.service`, open the admin browser viewer and complete login manually. This creates an account-specific local profile on the new host. Do not copy the production profile.
4. Request a new import from page 1 / row 1. Historical runs are not shipped. If the account changes, stop the import and restart the manual browser only when idle.
5. Keep VNC/CDP/Websockify loopback-only. Do not open ports 5900, 6080 or 9222 publicly. The Nginx gateway enforces HTTPS, same-origin WebSocket and administrator session checks.

## Boundaries

This is not a backup of operational data. It is a code release for a new empty server. In-place upgrades from older schemas have not been validated; do not run the legacy upgrade script on production. Full clean-install CI, including package install and service checks, is required before promoting this branch to main. A real Boghrat login and transfer can only be tested manually with authorized credentials. The production server has not been changed.
