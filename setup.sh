#!/usr/bin/env bash
set -Eeuo pipefail
umask 027

[[ $EUID = 0 ]] || { echo 'Run with sudo/root'; exit 1; }

[[ ! -e /etc/masiha-clinic/config.php && ! -e /etc/masiha-clinic/install.json ]] || {
  echo 'Existing configuration: use the matching runtime repair or validated upgrade, never fresh setup.'
  exit 1
}
source /etc/os-release
[[ ${ID:-} = ubuntu && ${VERSION_ID:-} = 24.04 ]] || {
  echo 'Ubuntu 24.04 is required'
  exit 1
}

TARGET=${1:-}
MODE=${2:-}

usage() {
  cat <<USAGE
Usage:
  sudo bash setup.sh clinic.example.com
  sudo bash setup.sh clinic.example.com --skip-ssl
  sudo bash setup.sh 203.0.113.10 --ip-only
USAGE
  exit 1
}

[[ -n $TARGET ]] || usage

is_domain() {
  [[ $1 =~ ^[a-zA-Z0-9]([a-zA-Z0-9.-]*[a-zA-Z0-9])?\.[a-zA-Z]{2,}$ ]]
}

is_ip() {
  python3 - "$1" <<'PY'
import ipaddress,sys
try:
    ipaddress.ip_address(sys.argv[1])
except ValueError:
    raise SystemExit(1)
PY
}

case "$MODE" in
  --ip-only)
    is_ip "$TARGET" || usage
    COOKIE_SECURE=0
    USE_SSL=0
    ;;
  --skip-ssl)
    is_domain "$TARGET" || usage
    COOKIE_SECURE=0
    USE_SSL=0
    ;;
  "")
    is_domain "$TARGET" || usage
    COOKIE_SECURE=1
    USE_SSL=1
    ;;
  *)
    usage
    ;;
esac

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
APP=/var/www/masiha-clinic
export DEBIAN_FRONTEND=noninteractive

echo '[1/9] Installing OS packages...'
apt-get update
export MASIHA_APT_UPDATED=1
apt-get install -y   ca-certificates curl git jq rsync unzip zip openssl cron   nginx mariadb-server   php8.3-fpm php8.3-cli php8.3-mysql php8.3-mbstring php8.3-intl   php8.3-curl php8.3-gd php8.3-xml php8.3-zip   python3 python3-venv python3-pip python3-requests   xvfb xauth   certbot python3-certbot-nginx

systemctl enable --now mariadb php8.3-fpm nginx cron
[[ -z $(mariadb -Nse "SELECT SCHEMA_NAME FROM information_schema.SCHEMATA WHERE SCHEMA_NAME='masiha_clinic'") ]] || {
  echo 'Existing clinic database: fresh setup refuses to overwrite it.'
  exit 1
}

echo '[2/9] Initializing database and private configuration...'
python3 "$ROOT/deploy/init.py"

echo '[3/9] Deploying application...'
install -d -m 755 "$APP"
for dir in app public deploy importer; do
  install -d -m 755 "$APP/$dir"
  rsync -a --delete     --exclude '__pycache__/' --exclude '*.pyc' --exclude '*.bak*'     "$ROOT/$dir/" "$APP/$dir/"
done
install -m 755 "$ROOT/setup.sh" "$APP/setup.sh"
# Runtime application code must not remain writable by the checkout owner.
chown -R root:root "$APP"
chmod -R a+rX,go-w "$APP"
release_commit=$(git -C "$ROOT" rev-parse --verify HEAD 2>/dev/null || true)

find "$APP/app" "$APP/public" -type d -exec chmod 755 {} +
find "$APP/app" "$APP/public" -type f -exec chmod 644 {} +
find "$APP/importer" -type d -exec chmod 755 {} +
find "$APP/importer" -type f -exec chmod 644 {} +

echo '[4/9] Configuring PHP...'
cat > /etc/php/8.3/fpm/conf.d/99-masiha.ini <<'INI'
date.timezone=Asia/Tehran
memory_limit=256M
upload_max_filesize=10M
post_max_size=12M
max_execution_time=60
session.cookie_httponly=1
session.cookie_samesite=Lax
expose_php=Off
display_errors=Off
log_errors=On
INI

echo '[5/9] Configuring Nginx...'
sed   -e "s/__DOMAIN__/$TARGET/g"   -e "s/__COOKIE_SECURE__/$COOKIE_SECURE/g"   "$ROOT/deploy/nginx.conf" > /etc/nginx/sites-available/masiha-clinic
ln -sfn /etc/nginx/sites-available/masiha-clinic /etc/nginx/sites-enabled/masiha-clinic
rm -f /etc/nginx/sites-enabled/default
nginx -t
systemctl reload php8.3-fpm nginx

echo '[6/9] Installing Boghrat importer, shared browser and SMS worker...'
bash "$ROOT/deploy/install-importer.sh"
bash "$ROOT/deploy/install-sms-worker.sh"

echo '[7/9] Installing backup job...'
install -m 700 "$ROOT/deploy/backup.sh" /usr/local/sbin/masiha-backup
printf '23 2 * * * root /usr/local/sbin/masiha-backup\n' > /etc/cron.d/masiha-clinic
chmod 644 /etc/cron.d/masiha-clinic

if (( USE_SSL )); then
  echo '[8/9] Requesting TLS certificate...'
  certbot --nginx -d "$TARGET" --non-interactive --agree-tos     --register-unsafely-without-email --redirect
  CHECK_URL="https://$TARGET/health"
  CHECK_ARGS=()
else
  echo '[8/9] TLS disabled for this test installation.'
  CHECK_URL='http://127.0.0.1/health'
  CHECK_ARGS=(-H "Host: $TARGET")
fi

echo '[9/9] Running health and service checks...'
curl -fsS --max-time 15 "${CHECK_ARGS[@]}" "$CHECK_URL"
echo
systemctl is-active mariadb
systemctl is-active php8.3-fpm
systemctl is-active nginx
systemctl is-active masiha-importer.timer
if (( USE_SSL )); then
  bash "$APP/deploy/check-install.sh" "https://$TARGET"
else
  bash "$APP/deploy/check-install.sh"
  echo 'Browser access through the panel is unavailable until HTTPS is configured.'
fi

echo
echo 'Boghrat outbound-network preflight:'
if [[ ${MASIHA_SKIP_SOURCE_PREFLIGHT:-0} != 1 ]]; then
  bash "$ROOT/deploy/check-boghrat-network.sh" 1 || true
fi

# Publish the release marker only after installation and health checks pass.
# PHP-FPM runs as www-data, so the marker must be world-readable.
if [[ $release_commit =~ ^[0-9a-f]{40}$ ]]; then
  printf '{"commit":"%s"}\n' "$release_commit" > "$APP/deploy/release.json"
  chmod 644 "$APP/deploy/release.json"
  runuser -u www-data -- test -r "$APP/deploy/release.json"
  if (( USE_SSL )); then
    curl -fsS --max-time 15 "$CHECK_URL" |
      python3 -c 'import json,sys; data=json.load(sys.stdin); assert data["ok"] is True and data["release"] == sys.argv[1]' "$release_commit"
  else
    curl -fsS --max-time 15 -H "Host: $TARGET" "$CHECK_URL" |
      python3 -c 'import json,sys; data=json.load(sys.stdin); assert data["ok"] is True and data["release"] == sys.argv[1]' "$release_commit"
  fi
fi

cat <<OUT

Masiha Clinic installation complete.

Application: /var/www/masiha-clinic
Private config: /etc/masiha-clinic/config.php
Initial admin credentials: /etc/masiha-clinic/install.json
Private storage: /var/lib/masiha-clinic
Importer service: masiha-importer.service
Importer timer: masiha-importer.timer

Application URL:
  $CHECK_URL (health endpoint)

Logs:
  journalctl -fu masiha-importer.service -o cat

To switch this installation to a real domain later:
  sudo bash /var/www/masiha-clinic/deploy/enable-domain.sh clinic.example.com

OUT
