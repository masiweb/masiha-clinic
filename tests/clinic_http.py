"""Start private nginx and PHP-FPM instances for the clinic HTTP suite."""
from contextlib import ExitStack
from pathlib import Path
import json
import os
import socket
import ssl
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen


def stop(process):
    if process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def run(project, root, env):
    sessions = root / "sessions"
    sessions.mkdir(mode=0o700)
    (root / "documents").mkdir(mode=0o700)
    (root / "uploads").mkdir(mode=0o700)
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    address = f"127.0.0.1:{port}"
    base = f"https://{address}"
    cert, key = root / "tls.crt", root / "tls.key"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
                    "-keyout", key, "-out", cert], stdout=subprocess.DEVNULL,
                   stderr=subprocess.PIPE, check=True)
    env = dict(env, MASIHA_TEST_HTTP=base, MASIHA_TEST_STORAGE=str(root),
               MASIHA_TEST_SESSIONS=str(sessions), MASIHA_TEST_CA=str(cert))
    fpm_socket = root / "fpm.sock"
    fpm_config = root / "fpm.conf"
    fpm_config.write_text(f"""[global]
error_log = {root}/fpm.log
[synthetic]
listen = {fpm_socket}
listen.mode = 0600
pm = static
pm.max_children = 2
env[MASIHA_CONFIG] = {env["MASIHA_CONFIG"]}
php_admin_value[session.save_path] = {sessions}
php_admin_value[upload_tmp_dir] = {root}/uploads
""")
    site = (project / "deploy/nginx.conf").read_text()
    site = (site.replace("listen 80;", f"listen {address} ssl;\n ssl_certificate {cert};\n ssl_certificate_key {key};")
            .replace("__DOMAIN__", "127.0.0.1").replace("__COOKIE_SECURE__", "1")
            .replace("/var/www/masiha-clinic/public", str(project / "public"))
            .replace("include fastcgi_params;", "include /etc/nginx/fastcgi_params;")
            .replace("/run/php/php8.3-fpm.sock", str(fpm_socket)))
    # Keep the new gateway in the isolated TLS fixture, but route PHP
    # authentication through the fixture rather than production paths.
    browser_gateway = (project / "deploy/masiha-import-browser.conf").read_text()
    browser_gateway = (browser_gateway
        .replace("/var/www/masiha-clinic/app/", str(project / "app") + "/")
        .replace("/run/php/php8.3-fpm.sock", str(fpm_socket)))
    site = site.replace(
        "include /var/www/masiha-clinic/deploy/masiha-import-browser.conf;",
        browser_gateway,
    )
    config = root / "nginx.conf"
    config.write_text(f"""worker_processes 1;
pid {root}/nginx.pid;
error_log {root}/nginx-error.log;
events {{ worker_connections 64; }}
http {{
 include /etc/nginx/mime.types;
 access_log off;
 client_body_temp_path {root}/nginx-body;
 proxy_temp_path {root}/nginx-proxy;
 fastcgi_temp_path {root}/nginx-fastcgi;
 uwsgi_temp_path {root}/nginx-uwsgi;
 scgi_temp_path {root}/nginx-scgi;
 {site}
}}
""")
    nginx = ["nginx", "-p", str(root), "-c", str(config)]
    subprocess.run([*nginx, "-t"], check=True)
    context = ssl.create_default_context(cafile=str(cert))
    with ExitStack() as stack:
        fpm = subprocess.Popen(["php-fpm8.3", "-F", "-y", str(fpm_config)])
        stack.callback(stop, fpm)
        gateway = subprocess.Popen([*nginx, "-g", "daemon off;"])
        stack.callback(stop, gateway)
        until = time.monotonic() + 10
        while fpm.poll() is None and gateway.poll() is None and time.monotonic() < until:
            try:
                with urlopen(base + "/health", context=context, timeout=1) as response:
                    if json.load(response)["ok"]:
                        break
            except (URLError, TimeoutError):
                time.sleep(.1)
        else:
            raise RuntimeError("Private nginx and PHP-FPM did not become ready")
        print("PASS private nginx and PHP-FPM startup, TLS and application health")
        subprocess.run([sys.executable, "-u", str(project / "tests/admin-v2.py")],
                       env=env, check=True)
