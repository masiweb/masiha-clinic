#!/usr/bin/env bash
set -Eeuo pipefail
umask 027

[[ $EUID = 0 ]] || { echo 'Run with sudo/root'; exit 1; }

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
[[ -f /etc/masiha-clinic/config.php ]] || {
  echo 'Install Masiha Clinic first with setup.sh'
  exit 1
}

export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y   python3 python3-venv python3-pip   xvfb xauth x11vnc novnc websockify ca-certificates curl

install -d -m 755 /opt/masiha-importer
python3 -m venv /opt/masiha-importer/venv
/opt/masiha-importer/venv/bin/pip install --upgrade pip
/opt/masiha-importer/venv/bin/pip install -r "$ROOT/importer/requirements.txt"

PLAYWRIGHT_BROWSERS_PATH=/opt/masiha-importer/browsers PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT=120000 /opt/masiha-importer/venv/bin/playwright install --with-deps chromium

# Service runs as www-data. Keep importer runtime root-owned and non-writable,
# but grant the service group read/traverse/execute access to the venv and browsers.
chgrp -R www-data /opt/masiha-importer
chmod -R g+rX /opt/masiha-importer

# Deploy the tested parallel engine as an isolated runtime, sharing only
# source modules that are identical to the single-tab engine. No account,
# patient data, backup or browser profile is copied.
PARALLEL=/opt/masiha-importer/five-tab-pilot-20261207
APP=/var/www/masiha-clinic
install -d -m 755 "$PARALLEL/importer"
for file in audit.py audit_summary.py login_mode.py media.py mobile_identity.php parser.py source_id_native.php timeline_native.php timeline_v2.py; do
  install -m 644 "$APP/importer/$file" "$PARALLEL/importer/$file"
done
for file in bridge.php parallel_pilot.py source_id_worker.py worker.py; do
  install -m 644 "$APP/importer/parallel/$file" "$PARALLEL/importer/$file"
done
ln -sfn "$APP/app" "$PARALLEL/app"
for file in "$PARALLEL"/importer/*.php; do php -l "$file" >/dev/null; done
/opt/masiha-importer/venv/bin/python -m py_compile "$PARALLEL"/importer/*.py

# The fresh installer has already installed the exact live schema.
# Do not replay old ALTER migrations over this schema.
for table in import_checkpoints boghrat_source_id_runs boghrat_source_id_live_runs boghrat_source_id_live_targets boghrat_patient_source_ids boghrat_timeline_patients import_identity_reviews import_finance_reviews; do
  [[ $(mariadb -Nse "SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA='masiha_clinic' AND TABLE_NAME='$table'") == 1 ]] || {
    echo "Missing live schema table: $table"; exit 1;
  }
done

install -d -m 700 -o www-data -g www-data   /var/lib/masiha-clinic/importer   /var/lib/masiha-clinic/importer/chrome-home   /var/lib/masiha-clinic/importer/chrome-config   /var/lib/masiha-clinic/importer/chrome-cache /var/lib/masiha-clinic/patient-photos

cat > /etc/systemd/system/masiha-importer.service <<'UNIT'
[Unit]
Description=Masiha Clinic read-only Boghrat importer
After=network-online.target mariadb.service masiha-browser-display.service
Wants=network-online.target
Requires=masiha-browser-display.service

[Service]
Type=oneshot
User=www-data
Group=www-data
Environment=PLAYWRIGHT_BROWSERS_PATH=/opt/masiha-importer/browsers
Environment=HOME=/var/lib/masiha-clinic/importer/chrome-home
Environment=XDG_CONFIG_HOME=/var/lib/masiha-clinic/importer/chrome-config
Environment=XDG_CACHE_HOME=/var/lib/masiha-clinic/importer/chrome-cache
WorkingDirectory=/var/www/masiha-clinic/importer
Environment=DISPLAY=:99
Environment=MASIHA_REQUIRE_SOURCE_ID=1
ExecStart=/opt/masiha-importer/venv/bin/python /var/www/masiha-clinic/importer/worker.py
UMask=0077
NoNewPrivileges=true
PrivateTmp=false
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/masiha-clinic/importer /var/lib/masiha-clinic/patient-photos /tmp
MemoryMax=1280M
MemorySwapMax=2G
CPUQuota=100%
TimeoutStartSec=infinity
TimeoutStopSec=30

[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/masiha-importer.timer <<'UNIT'
[Unit]
Description=Check for requested Masiha imports

[Timer]
OnBootSec=5s
OnUnitInactiveSec=5s
Unit=masiha-importer.service
AccuracySec=1s

[Install]
WantedBy=timers.target
UNIT

# Package the shared display and localhost-only browser bridge.
for unit in masiha-browser-display.service masiha-browser-vnc.service masiha-browser-web.service masiha-manual-browser.service; do
  install -m 644 "$ROOT/deploy/systemd/$unit" "/etc/systemd/system/$unit"
done
systemctl daemon-reload
systemctl enable --now masiha-browser-display.service masiha-browser-vnc.service masiha-browser-web.service
# Manual browser starts only after a manager configures the account. No live session is imported.
systemctl enable --now masiha-importer.timer
install -m 644 /dev/null /opt/masiha-importer/ready

echo 'Importer installed. Configure Boghrat credentials in the admin UI before starting an import.'
