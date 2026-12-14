"""Run the real spawned coordinator with an ephemeral loopback CDP and HTTPS fixture."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import os
from pathlib import Path
import shutil
import signal
import ssl
import subprocess
import sys
import time

from test_isolated_engine import FIXTURE, URL


def verify_parallel(fixture, source, executable):
    root = fixture.root / "parallel"
    root.mkdir()
    storage = fixture.storage
    username = "fixture-only"
    account = hashlib.sha256(f"{username}|{URL}|Fixture".encode()).hexdigest()
    fixture.sql(f"""UPDATE import_runs SET status='paused';
      UPDATE import_connections SET username='{username}',source_url='{URL}',clinic_name='Fixture',delay_seconds=1;
      INSERT INTO import_runs(id,account_key,status,hourly_limit,total_limit,storage_mb,created_by)
         VALUES(88,'{account}','running',0,1,0,9);
      INSERT INTO boghrat_source_id_runs(run_id,target_count) VALUES(88,1);""")
    profile = storage / "importer" / ("profile-" + account)
    profile.mkdir(parents=True)
    isolated_code = root / "engine"
    shutil.copytree(fixture.root/"app", isolated_code/"app")
    shutil.copytree(source, isolated_code/"importer", ignore=shutil.ignore_patterns("__pycache__"))
    html = ('<md-select aria-label="appClinic: Fixture">Fixture</md-select>' +
            FIXTURE.replace('<tr>', '<tr ng-repeat="item in patients track by item.id">') + """
        <script>window.angular={element:node=>({scope:()=>node.matches('tr')
          ? {item:{id:'staging-synthetic-001'}} : {patient:{id:'staging-synthetic-001'}}})}</script>""").encode()
    html = html.replace(
        '<div id="personal">نام بیمار: بیمار مصنوعی<br>موبایل: 09000000001</div>'.encode(),
        ('<div id="personal"><div class="gray" style="padding: 1em;">'
         '<b class="font-12x darkMustard ng-binding">آقای بیمار مصنوعی</b>'
         '<div class="infoBox">موبایل: 09000000001</div></div></div>').encode())
    original = b"%PDF-1.4\n% isolated coordinator document\n%%EOF\n"
    blob_card = """<section class="ehr-date-card"><span class="ehr-date-card-dateLink">1405/09/04</span>
      <div class="content"><section class="ehr-records-section">
      <button aria-label="دانلود" onclick="fixtureDownload()">Download</button>
      </section></div></section>"""
    filters = ('<md-checkbox aria-checked="false"><div class="_md-label"><span>عکس ها</span><b>0</b></div></md-checkbox>'
               '<md-checkbox aria-checked="false"><div class="_md-label"><span>مدارک</span><b>0</b></div></md-checkbox>').encode()
    html = html.replace(b'<div class="ehrFilterCont">',
                        blob_card.encode() + b'<div class="ehrFilterCont">' + filters)
    import json
    html += f"""<script>
     function fixtureDownload(){{
        const link=document.createElement('a');
        link.href=URL.createObjectURL(new Blob([{json.dumps(original.decode())}],{{type:'application/pdf'}}));
        link.download='synthetic-clinic.pdf';link.click();
     }}
    </script>""".encode()
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.headers.get("Host", "").split(":")[0] != "app.boghrat.com" or self.path != "/clinic/secretary/reception/":
                self.send_error(404)
                return
            requests.append(1)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def log_message(self, *_):
            pass

    with ExitStack() as stack:
        server = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), Handler))
        pool = ThreadPoolExecutor(1)
        pool.submit(server.serve_forever)
        stack.callback(pool.shutdown)
        stack.callback(server.shutdown)
        key, cert = root/"key", root/"cert"
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                        "-subj", "/CN=app.boghrat.com", "-addext", "subjectAltName=DNS:app.boghrat.com",
                        "-keyout", str(key), "-out", str(cert)], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert, key)
        server.socket = tls.wrap_socket(server.socket, server_side=True)
        pubkey = subprocess.check_output(["openssl", "x509", "-in", str(cert), "-pubkey", "-noout"])
        spki = subprocess.check_output(["openssl", "pkey", "-pubin", "-outform", "DER"], input=pubkey)
        import base64
        pin = base64.b64encode(hashlib.sha256(spki).digest()).decode()
        browser = subprocess.Popen([executable, "--headless", "--no-sandbox", "--no-first-run",
                                    "--disable-background-networking", "--no-proxy-server",
                                    f"--host-resolver-rules=MAP app.boghrat.com 127.0.0.1:{server.server_port}, MAP * ~NOTFOUND",
                                    f"--ignore-certificate-errors-spki-list={pin}", f"--user-data-dir={profile}",
                                    "--remote-debugging-address=127.0.0.1", "--remote-debugging-port=0", "about:blank"],
                                   start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        def stop_browser():
            if browser.poll() is None:
                os.killpg(browser.pid, signal.SIGTERM)
            browser.wait(timeout=15)
        stack.callback(stop_browser)
        port_file = profile/"DevToolsActivePort"
        deadline = time.monotonic() + 15
        while not port_file.exists() and browser.poll() is None and time.monotonic() < deadline:
            time.sleep(.05)
        port = int(port_file.read_text().splitlines()[0])
        engine = isolated_code/"importer"
        # Test-only endpoints. The production files retain the fixed local port.
        worker = engine/"worker.py"
        coordinator = engine/"parallel_pilot.py"
        worker.write_text(worker.read_text().replace(
            "b'--remote-debugging-port=9222' in args", "b'--remote-debugging-port=0' in args"))
        coordinator.write_text(coordinator.read_text().replace("127.0.0.1:9222", f"127.0.0.1:{port}"))
        result = subprocess.run(
            [sys.executable, str(worker)],
            env=dict(os.environ, MASIHA_CONFIG=str(fixture.root/"config.php"),
                     MASIHA_BOOTSTRAP_SOURCE_CATALOG="1"),
            timeout=110, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        print(result.stdout, end="", flush=True)
        state = fixture.sql("SELECT status,processed FROM import_runs WHERE id=88")
        assert result.returncode == 0 and state == "complete\t1", (result.returncode, state)
        assert requests and fixture.sql("SELECT COUNT(*) FROM boghrat_source_id_targets WHERE run_id=88") == "1"
        assert fixture.sql("SELECT COUNT(*) FROM import_checkpoints WHERE run_id=88 AND status='complete'") == "1"
        document = fixture.sql("SELECT storage_name FROM physio_patient_documents")
        assert document and (storage/"importer/media/attached"/document).read_bytes() == original
        assert fixture.sql("SELECT COUNT(*) FROM boghrat_document_occurrences WHERE session_id IS NULL") == "1"
        print("Spawned parallel coordinator committed one synthetic record and original PDF and closed cleanly.", flush=True)
