#!/usr/bin/env bash
set -Eeuo pipefail
umask 027
[[ $EUID = 0 ]] || { echo 'Run with sudo/root'; exit 1; }
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
[[ -f /etc/masiha-clinic/config.php ]] || { echo 'Install Masiha Clinic first with setup.sh'; exit 1; }
[[ -f /var/www/masiha-clinic/deploy/browser-supervisor.py ]] || { echo 'Deploy the complete checkout first'; exit 1; }
# Never interrupt a running import. Stop scheduling before replacing runtime units.
if systemctl is-active --quiet masiha-importer.service; then
  echo 'Pause and finish the active importer before maintenance'; exit 1
fi
timer_was_active=0
timer_was_enabled=0
systemctl is-active --quiet masiha-importer.timer && timer_was_active=1
systemctl is-enabled --quiet masiha-importer.timer && timer_was_enabled=1
if systemctl cat masiha-importer.timer >/dev/null 2>&1; then
  systemctl stop masiha-importer.timer
fi
if systemctl is-active --quiet masiha-importer.service; then
  if (( timer_was_active )); then systemctl start masiha-importer.timer; fi
  echo 'An importer started during preflight; retry after pausing it'; exit 1
fi
if [[ $(mariadb -Nse "SELECT COUNT(*) FROM masiha_clinic.import_runs WHERE status='running'") != 0 ]]; then
  if (( timer_was_active )); then systemctl start masiha-importer.timer; fi
  echo 'Pause queued imports before maintenance'; exit 1
fi
trap 'rc=$?; if ((rc)); then echo "Importer installation failed; check errors before resuming the timer" >&2; fi' EXIT
rm -f /opt/masiha-importer/ready
for unit in masiha-browser-web.service masiha-browser-vnc.service masiha-manual-browser.service masiha-browser-display.service; do
  if systemctl cat "$unit" >/dev/null 2>&1; then systemctl stop "$unit"; fi
done
export DEBIAN_FRONTEND=noninteractive
if [[ ! -v MASIHA_APT_UPDATED ]]; then
  apt-get update
elif [[ $MASIHA_APT_UPDATED != 1 ]]; then
  apt-get update
fi
apt-get install -y sudo python3 python3-venv python3-pip xvfb xauth x11-utils x11vnc novnc websockify ca-certificates curl iproute2 \
  fonts-noto-color-emoji fonts-unifont libfontconfig1 libfreetype6 xfonts-cyrillic xfonts-scalable \
  fonts-liberation fonts-ipafont-gothic fonts-wqy-zenhei fonts-tlwg-loma-otf fonts-freefont-ttf \
  libasound2t64 libatk-bridge2.0-0t64 libatk1.0-0t64 libatspi2.0-0t64 libcairo2 libcups2t64 \
  libdbus-1-3 libdrm2 libgbm1 libglib2.0-0t64 libgtk-3-0t64 libnspr4 libnss3 libpango-1.0-0 \
  libx11-6 libx11-xcb1 libxcb1 libxcomposite1 libxdamage1 libxext6 libxfixes3 libxkbcommon0 libxrandr2
install -d -m 755 /opt/masiha-importer
python3 -m venv /opt/masiha-importer/venv
/opt/masiha-importer/venv/bin/pip install --disable-pip-version-check -r "$ROOT/importer/requirements.txt"
PLAYWRIGHT_BROWSERS_PATH=/opt/masiha-importer/browsers PLAYWRIGHT_DOWNLOAD_CONNECTION_TIMEOUT=120000 /opt/masiha-importer/venv/bin/playwright install chromium
chgrp -R www-data /opt/masiha-importer
chmod -R g+rX /opt/masiha-importer
# The fresh schema is initialized once by init.py. Do not replay old schema
# fragments against an existing clinical database.
install -d -m 700 -o www-data -g www-data /var/lib/masiha-clinic/importer /var/lib/masiha-clinic/importer/chrome-home /var/lib/masiha-clinic/importer/chrome-config /var/lib/masiha-clinic/importer/chrome-cache /var/lib/masiha-clinic/importer/chrome-tmp /var/lib/masiha-clinic/importer/controller-tmp /var/lib/masiha-clinic/patient-photos /var/lib/masiha-clinic/documents
for unit in masiha-browser-display.service masiha-manual-browser.service masiha-browser-vnc.service masiha-browser-web.service masiha-importer.service masiha-importer.timer; do
  install -m 644 "$ROOT/deploy/systemd/$unit" "/etc/systemd/system/$unit"
done
# Allow the clinic admin UI to enable exactly the importer timer, without a password.
timer_sudoers=$(mktemp)
printf '%s\n' 'www-data ALL=(root) NOPASSWD: /usr/bin/systemctl enable --now masiha-importer.timer' > "$timer_sudoers"
/usr/sbin/visudo -cf "$timer_sudoers"
install -o root -g root -m 0440 "$timer_sudoers" /etc/sudoers.d/masiha-importer-timer
rm -f "$timer_sudoers"
systemctl daemon-reload
systemctl enable --now masiha-browser-display.service masiha-manual-browser.service masiha-browser-vnc.service masiha-browser-web.service
python3 "$ROOT/deploy/check-runtime.py"
install -m 644 /dev/null /opt/masiha-importer/ready
if [[ ${1:-} == --preserve-timer ]]; then
  if (( timer_was_enabled )); then systemctl enable masiha-importer.timer; fi
  if (( timer_was_active )); then systemctl start masiha-importer.timer; fi
else
  systemctl enable --now masiha-importer.timer
fi
echo 'Importer browser and timer installed. Configure the authorized Boghrat account in the admin UI.'
