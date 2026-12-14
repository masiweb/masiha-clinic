#!/usr/bin/env python3
"""Run the account-scoped visible browser used by the parallel importer."""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import time

from playwright.sync_api import sync_playwright

ROOT = Path("/var/www/masiha-clinic")
PRIVATE = Path("/var/lib/masiha-clinic/importer")
STOP = False


def stop(_signum, _frame):
    global STOP
    STOP = True


def account():
    # Use the application's exact account-key function. Never return credentials.
    code = (
        'require "app/bootstrap.php"; require "app/import.php"; '
        '$c=importConfig(); echo json_encode(["key"=>importAccount($c),'
        '"configured"=>!empty($c["username"])&&!empty($c["clinic_name"])]);'
    )
    result = json.loads(subprocess.check_output(
        ["/usr/bin/php", "-r", code], cwd=ROOT, timeout=10,
        stderr=subprocess.DEVNULL,
    ))
    if not re.fullmatch(r"[a-f0-9]{64}", result["key"]):
        raise RuntimeError("Invalid browser profile key")
    return result


def terminate(process):
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            process.wait(timeout=12)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)


def main():
    os.umask(0o077)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    with sync_playwright() as pw:
        chrome = pw.chromium.executable_path
    while not STOP:
        current = account()
        profile = PRIVATE / ("profile-" + current["key"])
        profile.mkdir(mode=0o700, exist_ok=True)
        if profile.is_symlink() or profile.resolve().parent != PRIVATE:
            raise RuntimeError("Invalid browser profile directory")
        # No credentials on argv. Chromium is non-root and is confined by systemd.
        # Playwright's standard Chromium mode disables its internal sandbox.
        process = subprocess.Popen([
            chrome, "--no-sandbox", "--disable-dev-shm-usage",
            "--remote-debugging-address=127.0.0.1",
            "--remote-debugging-port=9222", "--user-data-dir=" + str(profile),
            "--no-first-run", "--no-default-browser-check", "--disable-sync",
            "--disable-background-networking", "--window-size=1280,900",
            "--start-maximized", "about:blank",
        ], start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("Browser launched for current account profile", flush=True)
        try:
            while not STOP and process.poll() is None:
                for _ in range(10):
                    if STOP or process.poll() is not None:
                        break
                    time.sleep(0.5)
                if STOP or process.poll() is not None:
                    break
                if account()["key"] != current["key"]:
                    print("Account changed; closing previous browser profile", flush=True)
                    break
        finally:
            terminate(process)
        if not STOP:
            time.sleep(2)


if __name__ == "__main__":
    main()
