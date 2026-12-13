"""Loopback HTTPS Nginx/FPM integration using synthetic PHP sessions."""
from contextlib import ExitStack
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import http.client
import json
import shutil
import socket
import ssl
import subprocess
import time


def verify_auth(root, config, migration_source):
    root = Path(root)
    root.mkdir()
    sessions = root / "sessions"
    sessions.mkdir()
    for name, uid, age in (("admin", 91, 0), ("staff", 9, 0), ("expired", 91, 7200), ("disabled", 92, 0)):
        (sessions / ("sess_" + name)).write_text(f"uid|i:{uid};last_seen|i:{int(time.time()) - age};")
    observed = []

    class Backend(BaseHTTPRequestHandler):
        def do_GET(self):
            observed.append((self.path, self.headers.get("Cookie"), self.headers.get("Authorization")))
            self.send_response(418)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_):
            pass

    with ExitStack() as stack:
        backend = stack.enter_context(HTTPServer(("127.0.0.1", 0), Backend))
        pool = ThreadPoolExecutor(1)
        future = pool.submit(backend.serve_forever)
        stack.callback(pool.shutdown)
        stack.callback(backend.shutdown)
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=localhost", "-keyout", str(root/"key"), "-out", str(root/"cert")],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with socket.socket() as selector:
            selector.bind(("127.0.0.1", 0))
            port = selector.getsockname()[1]
        fpm = root / "fpm.ini"
        fpm.write_text(f"""[global]
daemonize=no
error_log={root}/fpm.log
[fixture]
user=nobody
group=nogroup
listen={root}/fpm.sock
pm=static
pm.max_children=2
clear_env=yes
env[MASIHA_CONFIG]={config}
php_admin_value[session.save_path]={sessions}
""")
        nginx = root / "nginx.conf"
        location = migration_source.read_text().replace("/var/www/masiha-clinic/app/", str(root.parent/"app") + "/")
        location = location.replace("unix:/run/php/php8.3-fpm.sock", "unix:" + str(root/"fpm.sock"))
        location = location.replace("127.0.0.1:6080", "127.0.0.1:" + str(backend.server_port))
        nginx.write_text(f"""pid {root}/nginx.pid;
error_log {root}/nginx.log;
events {{}}
http {{
access_log off;
client_body_temp_path {root}/body;
fastcgi_temp_path {root}/fastcgi;
proxy_temp_path {root}/proxy;
uwsgi_temp_path {root}/uwsgi;
scgi_temp_path {root}/scgi;
server {{
listen 127.0.0.1:{port} ssl;
ssl_certificate {root}/cert;
ssl_certificate_key {root}/key;
{location}
}}
}}
""")
        def stop(process):
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=10)
        for args in ([shutil.which("php-fpm8.3"), "-y", str(fpm), "-F"],
                     ["nginx", "-p", str(root), "-c", str(nginx), "-g", "daemon off;"]):
            process = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            stack.callback(stop, process)
        origin = f"https://127.0.0.1:{port}"
        def request(cookie=None, from_origin=origin, method="GET", route="/imports/browser/socket"):
            context = ssl.create_default_context(cafile=str(root/"cert"))
            context.check_hostname = False  # local synthetic certificate only
            connection = http.client.HTTPSConnection("127.0.0.1", port, context=context, timeout=3)
            headers = {"Origin": from_origin, "Upgrade": "websocket", "Authorization": "Synthetic token"}
            if cookie:
                headers["Cookie"] = "masiha_session=" + cookie
            try:
                connection.request(method, route, headers=headers)
                return connection.getresponse().status
            finally:
                connection.close()
        for attempt in range(50):
            try:
                anonymous = request()
                break
            except OSError:
                time.sleep(.1)
        else:
            raise AssertionError((root/"nginx.log").read_text())
        result = dict(anonymous=anonymous, staff=request("staff"), expired=request("expired"),
                      disabled=request("disabled"), invalid_session=request("does-not-exist"),
                      other_origin=request("admin", "https://invalid.example"), post=request("admin", method="POST"),
                      internal=request("admin", route="/_imports_browser_auth"), admin=request("admin"))
        assert result == dict(anonymous=403, staff=403, expired=403, disabled=403, invalid_session=403,
                              other_origin=403, post=405, internal=404, admin=418), (result, observed)
        assert observed == [("/websockify", None, None)], observed
        print("Isolated HTTPS authorization:", json.dumps(result, sort_keys=True), flush=True)
