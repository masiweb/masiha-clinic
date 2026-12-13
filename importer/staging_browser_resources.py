"""Measure own Chromium process tree while scanning synthetic charts."""
from pathlib import Path
import json
import os
import signal
import subprocess
import tempfile
import threading
import time

import asyncio

from playwright.async_api import async_playwright
from timeline_v2 import TIMELINE_JS

HZ = os.sysconf("SC_CLK_TCK")
PAGE_SIZE = os.sysconf("SC_PAGE_SIZE")
CARD_COUNT = 600


def tree_sample(root):
    processes = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            fields = (entry / "stat").read_text().rsplit(")", 1)[1].split()
            processes[int(entry.name)] = (int(fields[1]), int(fields[11]) + int(fields[12]),
                                         max(0, int(fields[21])) * PAGE_SIZE, int(fields[19]))
        except (OSError, ValueError, IndexError):
            continue
    members = {root}
    while True:
        expanded = members | {pid for pid, row in processes.items() if row[0] in members}
        if expanded == members:
            break
        members = expanded
    return {(pid, processes[pid][3]): processes[pid][1:3] for pid in members if pid in processes}


def fixture():
    cards = ''.join(f'<section class="ehr-date-card"><div class="ehr-date-card-dateLink">1405/09/04</div>'
                    f'<div class="content"><p class="ehr-appointment-block">کد نوبت: {n} 09:00</p></div></section>'
                    for n in range(1, CARD_COUNT + 1))
    return f'''<meta charset=utf-8><style>main{{height:400px;overflow:auto}}
     .ehr-date-card{{min-height:120px;content-visibility:auto;contain-intrinsic-size:auto 120px}}</style>
     <main><div class="ehrFilterCont"><md-checkbox aria-checked="true"><div class="_md-label"><span>همه</span></div></md-checkbox>
     <md-checkbox><div class="_md-label"><span>نوبت ها</span><b>{CARD_COUNT}</b></div></md-checkbox></div>{cards}</main>'''


async def measure(browser, pid, count):
    context = await browser.new_context(service_workers="block")
    await context.route("**/*", lambda route: route.abort())
    tabs = [await context.new_page() for _ in range(count)]
    for page in tabs:
        await page.set_content(fixture())
    base = tree_sample(pid)
    maxima = {}
    peak_rss = 0
    peak_processes = 0
    finished = threading.Event()

    def sample():
        nonlocal peak_rss, peak_processes
        current = tree_sample(pid)
        peak_rss = max(peak_rss, sum(rss for _, rss in current.values()))
        peak_processes = max(peak_processes, len(current))
        for key, (ticks, _) in current.items():
            maxima[key] = max(maxima.get(key, 0), ticks)

    def poll():
        while not finished.wait(.05):
            sample()

    monitor = threading.Thread(target=poll)
    start = time.monotonic()
    monitor.start()
    try:
        for _ in range(3):
            results = await asyncio.gather(*(page.locator("main").evaluate(TIMELINE_JS, False) for page in tabs))
            for result in results:
                codes = {entry["code"] for card in result["cards"] for entry in card["appointments"]}
                assert len(codes) == CARD_COUNT and result["expectedAppointments"] == CARD_COUNT
    finally:
        finished.set()
        monitor.join()
        sample()
        elapsed = time.monotonic() - start
        await context.close()
    cpu_seconds = sum(max(0, ticks - base.get(key, (0, 0))[0]) for key, ticks in maxima.items()) / HZ
    print(json.dumps({"tabs": count, "cards_per_tab": CARD_COUNT, "scans": count * 3,
                      "base_rss_bytes": sum(rss for _, rss in base.values()),
                      "peak_rss_bytes": peak_rss, "peak_processes": peak_processes,
                      "wall_seconds": round(elapsed, 3), "cpu_seconds": round(cpu_seconds, 3),
                      "cpu_percent_of_one_core": round(100 * cpu_seconds / elapsed, 1)}), flush=True)


async def main():
    async with async_playwright() as pw:
        with tempfile.TemporaryDirectory(prefix="masiha-chromium-resource-") as directory:
            profile = Path(directory)
            args = [pw.chromium.executable_path, "--headless", "--no-sandbox", f"--user-data-dir={profile}", "--remote-debugging-port=0",
                    "--remote-debugging-address=127.0.0.1", "--no-first-run", "--disable-background-networking",
                    "--no-proxy-server", "--host-resolver-rules=MAP * ~NOTFOUND", "about:blank"]
            process = subprocess.Popen(args, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                port_file = profile / "DevToolsActivePort"
                deadline = time.monotonic() + 15
                while not port_file.exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(.05)
                port = int(port_file.read_text().splitlines()[0])
                browser = await pw.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
                for count in range(1, 6):
                    await measure(browser, process.pid, count)
                await browser.close()
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=15)

if __name__ == "__main__":
    asyncio.run(main())
