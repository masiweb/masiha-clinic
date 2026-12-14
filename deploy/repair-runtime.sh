#!/usr/bin/env bash
# Repair a deployment with identical application code and schema; not a DB upgrade.
set -Eeuo pipefail
umask 077
[[ $EUID = 0 ]] || { echo 'Run with sudo/root'; exit 1; }
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
APP=/var/www/masiha-clinic
SITE=/etc/nginx/sites-available/masiha-clinic
[[ $ROOT != "$APP" && -f /etc/masiha-clinic/config.php && -f "$SITE" ]] || {
  echo 'Use a separate clean Git checkout for an installed clinic'; exit 1;
}
commit=$(git -C "$ROOT" rev-parse --verify HEAD)
[[ -z $(git -C "$ROOT" status --porcelain) ]] || { echo 'Checkout is not clean'; exit 1; }
# Refuse an application/schema upgrade; only runtime repair is validated here.
for dir in app public importer; do
  diff -qr --exclude=__pycache__ --exclude='*.pyc' "$ROOT/$dir" "$APP/$dir" || {
    echo 'Application code differs; a separately validated upgrade is required'; exit 1;
  }
done
cmp "$ROOT/deploy/schema-order.txt" "$APP/deploy/schema-order.txt"
while IFS= read -r file; do
  [[ $file =~ ^(deploy|importer)/[a-z0-9_-]+\.sql$ ]] || exit 1
  cmp "$ROOT/$file" "$APP/$file"
done < "$ROOT/deploy/schema-order.txt"
if systemctl is-active --quiet masiha-importer.service || systemctl is-active --quiet masiha-sms-worker.service; then
  echo 'Finish or pause active workers before maintenance'; exit 1
fi
[[ $(mariadb -Nse "SELECT COUNT(*) FROM masiha_clinic.import_runs WHERE status='running'") == 0 ]] || {
  echo 'Pause queued imports before maintenance'; exit 1;
}
# Snapshot the installed code and infrastructure settings, not the clinical data.
# Existing clinical storage/config are left untouched by this repair.
install -d -m 700 /var/backups/masiha-clinic
BACKUP=$(mktemp -d /var/backups/masiha-clinic/runtime-repair-XXXXXXXX)
cp -a "$SITE" "$BACKUP/nginx-site"
cp -a "$APP/deploy" "$BACKUP/deploy"
cp -a "$APP/setup.sh" "$BACKUP/setup.sh"
install -d -m 700 "$BACKUP/systemd"
for unit in /etc/systemd/system/masiha-*; do
  if [[ -f $unit ]]; then cp -a "$unit" "$BACKUP/systemd/"; fi
done
echo "Private runtime snapshot: $BACKUP"
trap 'rc=$?; if ((rc)); then echo "Repair incomplete; do not use as a validated release. Snapshot: $BACKUP" >&2; fi' EXIT
apt-get update
export MASIHA_APT_UPDATED=1
# Deploy only tracked runtime assets. Keep release marker until health passes.
rsync -a --chown=root:root --exclude release.json --exclude __pycache__/ --exclude '*.pyc' "$ROOT/deploy/" "$APP/deploy/"
install -m 755 "$ROOT/setup.sh" "$APP/setup.sh"
chmod -R a+rX,go-w "$APP/deploy"
bash "$APP/deploy/install-report-exporter.sh"
bash "$APP/deploy/install-importer.sh" --preserve-timer
if ! systemctl cat masiha-sms-worker.timer >/dev/null 2>&1; then
  bash "$APP/deploy/install-sms-worker.sh"
fi
# Insert the shipped, same-origin authenticated browser gateway without
# replacing the existing domain, TLS certificate or custom server settings.
python3 - "$SITE" <<'PY'
from pathlib import Path
import sys
p = Path(sys.argv[1])
s = p.read_text()
include = " include /var/www/masiha-clinic/deploy/masiha-import-browser.conf;"
anchor = r" location ~ \.php$ { return 404; }"
if include.strip() not in s:
    if s.count(anchor) != 1:
        raise SystemExit("Unrecognized Nginx site; no automatic change made")
    p.write_text(s.replace(anchor, include + "\n" + anchor))
PY
if ! nginx -t; then
  cp -a "$BACKUP/nginx-site" "$SITE"
  nginx -t
  exit 1
fi
systemctl reload nginx
install -m 700 "$APP/deploy/backup.sh" /usr/local/sbin/masiha-backup
if [[ ! -e /etc/cron.d/masiha-clinic ]]; then
  printf '23 2 * * * root /usr/local/sbin/masiha-backup\n' > /etc/cron.d/masiha-clinic
  chmod 644 /etc/cron.d/masiha-clinic
fi
MASIHA_ALLOW_PAUSED_TIMERS=1 bash "$APP/deploy/check-install.sh" "$@"
printf '{"commit":"%s"}\n' "$commit" > "$APP/deploy/release.json"
chmod 644 "$APP/deploy/release.json"
echo "Runtime repair complete from commit $commit; no clinical data or credentials changed."
