#!/usr/bin/env python3
"""Launch a local manual browser for the configured account, without copying any production session."""
import os
import pathlib
import re
import subprocess
from playwright.sync_api import sync_playwright

def main():
    root = pathlib.Path(__file__).resolve().parent
    try:
        key = subprocess.check_output(["php", str(root / "manual-browser-profile.php")], text=True, timeout=15).strip()
    except (subprocess.SubprocessError, OSError):
        raise SystemExit("Configure the account before starting the manual browser.")
    if not re.fullmatch(r"[0-9a-f]{64}", key):
        raise SystemExit("Invalid account profile.")
    profile = pathlib.Path("/var/lib/masiha-clinic/importer") / ("profile-" + key)
    profile.mkdir(mode=0o700, exist_ok=True)
    with sync_playwright() as pw:
        chrome = pw.chromium.executable_path
    os.umask(0o077)
    os.execv(chrome, [
        chrome, "--no-sandbox", "--disable-dev-shm-usage",
        "--user-data-dir=" + str(profile), "--remote-debugging-address=127.0.0.1",
        "--remote-debugging-port=9222", "--no-first-run",
        "--no-default-browser-check", "--start-maximized",
        "https://account.boghrat.com/auth/sso",
    ])

if __name__ == "__main__":
    main()
