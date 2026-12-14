#!/usr/bin/env bash
set -Eeuo pipefail
ROOT=/var/www/masiha-clinic
[[ $EUID = 0 ]] || { echo 'Run with sudo/root'; exit 1; }
for unit in nginx mariadb php8.3-fpm cron masiha-browser-display.service masiha-manual-browser.service masiha-browser-vnc.service masiha-browser-web.service; do
  systemctl is-active --quiet "$unit"
  systemctl is-enabled --quiet "$unit"
  echo "PASS: $unit active and enabled"
done
for unit in masiha-importer.timer masiha-sms-worker.timer; do
  systemctl cat "$unit" >/dev/null
  if systemctl is-active --quiet "$unit" && systemctl is-enabled --quiet "$unit"; then
    echo "PASS: $unit active and enabled"
  elif [[ ${MASIHA_ALLOW_PAUSED_TIMERS:-0} == 1 ]]; then
    echo "NOTE: $unit installed but intentionally not active/enabled"
  else
    echo "FAIL: $unit is not active and enabled" >&2; exit 1
  fi
done
for file in /usr/share/novnc/core/rfb.js "$ROOT/deploy/masiha-import-browser.conf" /usr/local/sbin/masiha-backup /etc/cron.d/masiha-clinic; do
  test -s "$file"
done
nginx -t
runuser -u www-data -- /opt/masiha-clinic-report/.venv/bin/python -c 'import weasyprint,xlsxwriter;assert weasyprint.__version__=="66.0";assert xlsxwriter.__version__=="3.2.9"'
runuser -u www-data -- /usr/bin/php -r 'require "/var/www/masiha-clinic/app/bootstrap.php"; require "/var/www/masiha-clinic/app/import.php"; foreach(["patients","import_connections","import_runs","import_checkpoints","boghrat_patient_source_ids","boghrat_source_id_live_targets","patient_profile_photos","import_media","physio_patient_documents"] as $t) q("SELECT 1 FROM ".$t." LIMIT 0"); if(!importConfig()) exit(1); echo "PASS: database and importer schema\n";'
for path in importer patient-photos documents; do
  runuser -u www-data -- test -w "/var/lib/masiha-clinic/$path"
done
python3 "$ROOT/deploy/check-runtime.py"
runuser -u www-data -- env PLAYWRIGHT_BROWSERS_PATH=/opt/masiha-importer/browsers /opt/masiha-importer/venv/bin/python -c 'from playwright.sync_api import sync_playwright; p=sync_playwright().start(); b=p.chromium.connect_over_cdp("http://127.0.0.1:9222"); assert len(b.contexts)==1; p.stop(); print("PASS: Playwright attaches to shared Chromium")'
if [[ -n ${1:-} ]]; then
  URL=$1
  if [[ $URL == https://* ]]; then
    curl -fsS --max-time 15 "$URL/health" | python3 -c 'import json,sys; assert json.load(sys.stdin)["ok"] is True'
    curl -fsS --max-time 15 "$URL/imports/browser/core/rfb.js" >/dev/null
    status=$(curl -sS --max-time 15 -o /dev/null -w '%{http_code}' -H "Origin: $URL" -H 'Connection: Upgrade' -H 'Upgrade: websocket' "$URL/imports/browser/socket")
    [[ $status == 403 ]] || { echo "Anonymous browser gateway returned $status, expected 403"; exit 1; }
    echo 'PASS: HTTPS health, noVNC assets and anonymous gateway rejection'
  else
    curl -fsS --max-time 15 "$URL/health" | python3 -c 'import json,sys; assert json.load(sys.stdin)["ok"] is True'
    echo 'PASS: HTTP health; HTTPS browser gateway not tested (TLS required)'
  fi
fi
echo 'PASS: installed runtime (real-source login and transfer require separate acceptance testing)'
