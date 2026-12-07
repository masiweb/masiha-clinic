#!/usr/bin/env python3
"""Bounded multi-tab pilot using the unchanged verified single-record extractor."""
import multiprocessing as mp
import os, pathlib, queue, time, fcntl, re, sys
from urllib.parse import urlparse
import worker as w
import source_id_worker as s

def claim(lock, claims, attempted, identifier, slot):
    with lock:
        if identifier in claims or identifier in attempted:
            return False
        claims[identifier] = slot
        return True

def release(lock, claims, attempted, identifier, slot, finished):
    with lock:
        if claims.get(identifier) != slot:
            raise RuntimeError("claim_owner")
        if finished:
            attempted[identifier] = True
        del claims[identifier]

def page_worker(slot, first, tasks, lock, startup, claims, attempted, stop, errors, results, r, c, storage):
    from playwright.sync_api import sync_playwright
    w.RUN = int(r['id'])
    native_bridge = w.bridge
    native_running = w.require_running
    def guarded_bridge(op, **kw):
        with lock:
            if stop.is_set():
                return {'ok':False,'stop':True,'run':{'status':'paused'}}
            if op == 'source_id_live_page':
                kw['parallel_excluded'] = [x for x,owner in claims.items() if owner != slot]
            return native_bridge(op, **kw)
    def running(previous=None):
        if stop.is_set():raise w.Stop('operator_pause','paused')
        native_running(previous)
    w.bridge = guarded_bridge
    w.require_running = running
    page = None
    try:
        with sync_playwright() as pw:
            with startup:
                if stop.is_set():return
                browser = pw.chromium.connect_over_cdp('http://127.0.0.1:9222',timeout=10000)
                if len(browser.contexts)!=1:raise w.Stop('manual_browser_context_ambiguous','blocked')
                page = browser.contexts[0].new_page()
            page.set_default_timeout(15000)
            w._guard_source_dialogs(page)
            try:
                if not w._open_reception(page,c,allow_login_redirect=True):
                    raise w.Stop('session_expired','blocked')
                w._begin_image_capture(page,c['source_url'])
                print(f'Five-tab worker={slot} ready',flush=True)
                n = first
                while not stop.is_set():
                    running()
                    print(f'Five-tab worker={slot} page={n} assigned',flush=True)
                    try:
                        ids=s.live_list(w,page,n)
                    except w.Stop as e:
                        if e.code=='end_of_list':
                            results[n]='end'
                            break
                        raise
                    for revision in range(4):
                        batch=s.bridge_ok(w,'source_id_live_page',page=n,ids=list(ids))
                        try:
                            for target in batch['targets']:
                                running()
                                identifier=target['source_id']
                                if not claim(lock,claims,attempted,identifier,slot):
                                    continue
                                finished=False
                                try:
                                    s.live_record(w,page,c,pathlib.Path(storage),r,n,ids,target)
                                    finished=True
                                finally:
                                    release(lock,claims,attempted,identifier,slot,finished)
                            current=s.live_list(w,page,n)
                            if current!=ids:
                                ids=current
                                continue
                            results[n]='scanned'
                            break
                        except w.Stop as e:
                            if e.code not in s._LIST_MOVED:raise
                            if not w._open_reception(page,c,allow_login_redirect=True):
                                raise w.Stop('session_expired','blocked')
                            ids=s.live_list(w,page,n)
                    else:
                        results[n]='moving'
                    print(f'Five-tab worker={slot} page={n} outcome={results.get(n)}',flush=True)
                    try:n=tasks.get_nowait()
                    except queue.Empty:break
            finally:
                if page is not None and not page.is_closed():
                    w._end_image_capture(page)
                    page.close()
    except w.Stop as exc:
        if exc.code!='operator_pause':
            code=exc.code if re.fullmatch(r'[a-z0-9_]{1,80}',exc.code) else 'worker_error'
            errors.append((slot,code))
            print(f'Five-tab worker={slot} stopped code={code}',flush=True)
        stop.set()
    except Exception as exc:
        errors.append((slot,'runtime_error'))
        print(f'Five-tab worker={slot} exception={type(exc).__name__}',flush=True)
        stop.set()

def memory_available():
    for line in pathlib.Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'):return int(line.split()[1])*1024
    return 0

def main():
    os.umask(0o077)
    cfg=w.bridge('config')
    if not cfg.get('active') or not cfg.get('source_id_mode'):raise SystemExit('No active ID run')
    r=cfg['run'];w.RUN=int(r['id'])
    storage=pathlib.Path(cfg['storage'])
    c=cfg['connection'];c.pop('password',None);c.pop('username',None)
    for field,host in [('source_url','app.boghrat.com'),('login_url','account.boghrat.com')]:
        u=urlparse(c[field])
        if u.scheme!='https' or u.hostname!=host or u.username or u.password or u.port not in (None,443):raise SystemExit('Invalid origin')
    private=storage/'importer'
    with (private/'worker.lock').open('a') as owner:
        fcntl.flock(owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not w._manual_profile_running(private/('profile-'+r['account_key'])):
            raise w.Stop('manual_browser_unavailable','blocked')
        # Confirm a live, authorized reception tab before starting any workers.
        # Never attempt login, enter credentials or bypass human verification.
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser=pw.chromium.connect_over_cdp('http://127.0.0.1:9222',timeout=5000)
            if len(browser.contexts)!=1:
                raise w.Stop('manual_browser_context_ambiguous','blocked')
            pages=[page for page in browser.contexts[0].pages if w._reception_route(page)]
            if len(pages)!=1 or not w._open_reception(pages[0],c,allow_login_redirect=True):
                raise w.Stop('manual_login_required','blocked')
        s.bridge_ok(w,'source_id_live_init')
        ctx=mp.get_context('spawn')
        start=time.monotonic()
        with ctx.Manager() as manager:
            lock=manager.RLock();startup=manager.Lock();claims=manager.dict();attempted=manager.dict()
            stop=manager.Event();errors=manager.list();results=manager.dict()
            tasks=manager.Queue()
            for n in range(6,11):tasks.put(n)
            procs=[ctx.Process(target=page_worker,args=(i,i,tasks,lock,startup,claims,attempted,stop,errors,results,r,c,str(storage))) for i in range(1,6)]
            for p in procs:p.start()
            try:
                while any(p.is_alive() for p in procs):
                    if memory_available()<400*1024**2:
                        errors.append((0,'memory_guard'));stop.set()
                    if time.monotonic()-start>600:
                        errors.append((0,'pilot_time_limit'));stop.set()
                    if any(p.exitcode not in (None,0) for p in procs):stop.set()
                    if stop.is_set():break
                    for p in procs:p.join(.2)
            finally:
                stop.set()
                deadline=time.monotonic()+30
                for p in procs:p.join(max(0,deadline-time.monotonic()))
                for p in procs:
                    if p.is_alive():p.terminate();p.join()
            state=w.bridge('state',run_id=w.RUN)
            if state.get('run',{}).get('status')=='running':
                w.bridge('parallel_finish',run_id=w.RUN,failed=bool(errors or claims or any(p.exitcode!=0 for p in procs)))
            print('Five-tab pilot summary pages='+str(sorted(results.items()))+' unique_attempted='+str(len(attempted))+' errors='+str(list(errors))+' elapsed_seconds='+str(round(time.monotonic()-start,1)),flush=True)

if __name__=='__main__':
    try:main()
    except w.Stop as e:
        if w.RUN:w.bridge('parallel_finish',run_id=w.RUN,failed=True)
        print('Five-tab pilot stopped: '+e.code,flush=True)
        sys.exit(1)
