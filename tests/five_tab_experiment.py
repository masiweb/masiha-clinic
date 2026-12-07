#!/usr/bin/env python3
"""Isolated five-tab scheduler experiment. Synthetic DOM only, no clinic/DB access."""
import asyncio
import json
import time
from playwright.async_api import async_playwright

PAGE_COUNT = 12
PAGE_SIZE = 10

class Coordinator:
    def __init__(self):
        self.lock = asyncio.Lock()
        self.completed = set()
        self.claimed = set()
        self.review = set()
        self.assignments = []
        self.duplicates = 0
        self.peak = 0

    async def claim(self, key):
        async with self.lock:
            if key in self.completed or key in self.claimed:
                self.duplicates += 1
                return False
            self.claimed.add(key)
            self.peak = max(self.peak, len(self.claimed))
            return True

    async def finish(self, key, ok):
        async with self.lock:
            assert key in self.claimed
            self.claimed.remove(key)
            if ok:
                assert key not in self.completed
                self.completed.add(key)
                self.review.discard(key)
            else:
                self.review.add(key)

def fixture(number):
    ids = [f"fake-{i}" for i in range((number-1)*PAGE_SIZE+1, number*PAGE_SIZE+1)]
    # Mimic a moving list: one previously seen ID appears on another page.
    if number == 8:
        ids.append("fake-21")
    return "<main data-page='%d'>%s</main>" % (
        number, "".join("<article data-id='%s'><button>Open</button>"
        "<span hidden>synthetic record</span></article>" % k for k in ids))

async def scan(browser, workers, coord, fail_once=True):
    context = await browser.new_context()
    async def respond(route):
        number = int(route.request.url.rsplit("/",1)[-1])
        await route.fulfill(content_type="text/html", body=fixture(number))
    await context.route("https://fixture.invalid/page/*", respond)
    pages = [await context.new_page() for _ in range(workers)]
    assert len(context.pages) == workers
    async def sweep(pass_no):
        queue = asyncio.Queue()
        for n in range(1,PAGE_COUNT+1):
            queue.put_nowait(n)
        async def tab(worker, page):
            while not queue.empty():
                n = queue.get_nowait()
                coord.assignments.append((pass_no,worker,n))
                try:
                    await page.goto(f"https://fixture.invalid/page/{n}")
                    assert await page.locator("main").get_attribute("data-page") == str(n)
                    ids = await page.locator("article[data-id]").evaluate_all("els=>els.map(x=>x.dataset.id)")
                    assert len(ids) == len(set(ids))
                    for key in ids:
                        if not await coord.claim(key):
                            continue
                        ok = False
                        try:
                            row=page.locator(f"article[data-id='{key}']")
                            assert await row.count()==1
                            # Vary page workload so fast tabs obtain the next free page.
                            await asyncio.sleep(.018 + .008*(n%4))
                            await row.locator("button").click()
                            value=await row.locator("span").text_content()
                            assert value == "synthetic record"
                            if not (fail_once and pass_no==1 and key=="fake-17"):
                                ok=True
                        finally:
                            await coord.finish(key,ok)
                finally:
                    queue.task_done()
        await asyncio.gather(*(tab(i+1,p) for i,p in enumerate(pages)))
        assert not coord.claimed
    start=time.monotonic()
    try:
        await sweep(1)
        assert len(coord.completed)==PAGE_COUNT*PAGE_SIZE-(1 if fail_once else 0)
        assert coord.review==({"fake-17"} if fail_once else set())
        # Reconciliation sweep skips completed IDs and retries the failed ID.
        await sweep(2)
        assert len(coord.completed)==PAGE_COUNT*PAGE_SIZE
        assert not coord.review and not coord.claimed
        for pass_no in (1,2):
            assert sorted(n for s,w,n in coord.assignments if s==pass_no)==list(range(1,PAGE_COUNT+1))
        return time.monotonic()-start
    finally:
        await context.close()

async def main():
    async with async_playwright() as p:
        browser=await p.chromium.launch(headless=True)
        try:
            single=Coordinator()
            t1=await scan(browser,1,single)
            five=Coordinator()
            t5=await scan(browser,5,five)
            assert five.peak==5
            assert sorted((w,n) for s,w,n in five.assignments[:5])==[(1,1),(2,2),(3,3),(4,4),(5,5)]
            print(json.dumps({"synthetic_records":len(five.completed),"pages":PAGE_COUNT,
                "single_seconds":round(t1,2),"five_seconds":round(t5,2),
                "speedup":round(t1/t5,2),"peak_active_records":five.peak,
                "duplicate_claims_skipped":five.duplicates,"remaining_reviews":len(five.review),
                "first_pass_assignments":[[w,n] for s,w,n in five.assignments if s==1]}))
        finally:
            await browser.close()

if __name__=="__main__":
    asyncio.run(main())
