#!/usr/bin/env python3
"""Bounded multi-tab pilot using the unchanged verified single-record extractor."""
import multiprocessing as mp
import os, pathlib, queue, time, fcntl, re, sys
from urllib.parse import urlparse
from contextlib import ExitStack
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

def target_id(page):
    session=page.context.new_cdp_session(page)
    try:return session.send('Target.getTargetInfo')['targetInfo']['targetId']
    finally:session.detach()

def split_tasks(count,tabs=5):
    if not 1<=count<=50 or not 1<=tabs<=5:
        raise ValueError('parallel_bound')
    plan=[(n,0,min(10,count-(n-1)*10)) for n in range(1,(count+9)//10+1)]
    while len(plan)<min(tabs,count):
        i=max(range(len(plan)),key=lambda i:plan[i][2]-plan[i][1])
        n,lo,hi=plan[i];mid=(lo+hi)//2
        plan[i:i+1]=[(n,lo,mid),(n,mid,hi)]
    return plan

def tab_closed(page,browser,exc):
    # A browser-wide loss is not a local tab failure.
    if browser is None or not browser.is_connected():return False
    if isinstance(exc,w.Stop) and exc.code not in ('reception_tab_closed','readiness_timeout','reception_browser_error'):
        return False
    return (page is not None and page.is_closed()) or (
        isinstance(exc,w.Stop) and exc.code=='reception_tab_closed')

def next_task(slot,tasks,leases,lock,stop,running):
    # A worker with no immediate task stays available while another worker
    # owns a page. A late requeue cannot be lost when the fast tabs finish.
    with lock:leases.pop(slot,None)
    while not stop.is_set():
        running()
        with lock:
            try:task=tasks.get_nowait()
            except queue.Empty:
                if not leases:return None
            else:
                leases[slot]=task
                return task
        time.sleep(.5)
    return None

def requeue_task(slot,task,tasks,leases,retries,lock):
    with lock:
        if retries.get(task,0)>=1:
            leases.pop(slot,None)
            return False
        retries[task]=retries.get(task,0)+1
        tasks.put(task)
        leases.pop(slot,None)
        return True

def page_worker(slot, first, existing, tasks, lock, startup, ready, claims, attempted, stop, errors, results, r, c, storage, expected, workers, leases, retries):
    from playwright.sync_api import sync_playwright
    w.RUN=int(r['id'])
    w.READINESS_SECONDS=25
    w.PERSONAL_TAB_READINESS_SECONDS=30
    native_bridge=w.bridge
    native_running=w.require_running
    def guarded_bridge(op,**kw):
        with lock:
            if stop.is_set():return {'ok':False,'stop':True,'run':{'status':'paused'}}
            if op=='source_id_live_page':
                kw['parallel_excluded']=[x for x,owner in claims.items() if owner!=slot]
            return native_bridge(op,**kw)
    def running(previous=None):
        if stop.is_set():raise w.Stop('operator_pause','paused')
        native_running(previous)
    w.bridge=guarded_bridge
    w.require_running=running
    task=first
    reopen_attempts=0
    page_token=existing
    try:
        with ExitStack() as stack:
            pw=stack.enter_context(sync_playwright())
            browser=None
            page=None
            try:
                while task is not None and not stop.is_set():
                    running()
                    n,lo,hi=task
                    try:
                        if page is None or page.is_closed():
                            with startup:
                                running()
                                if browser is None:
                                    browser=pw.chromium.connect_over_cdp('http://127.0.0.1:9222',timeout=15000)
                                if not browser.is_connected() or len(browser.contexts)!=1:
                                    raise w.Stop('manual_browser_unavailable','blocked')
                                context=browser.contexts[0]
                                if existing:
                                    matches=[]
                                    for candidate in context.pages:
                                        if candidate.is_closed():continue
                                        try:
                                            if target_id(candidate)==existing:matches.append(candidate)
                                        except Exception:
                                            if not candidate.is_closed():raise
                                    existing=None
                                    page=matches[0] if len(matches)==1 else None
                                if page is None or page.is_closed():
                                    if len(context.pages)>=workers+1:raise w.Stop('stale_tabs_need_manual_close','blocked')
                                    page=context.new_page()
                                page_token=target_id(page)
                                page.set_default_timeout(15000)
                                w._guard_source_dialogs(page)
                                deadline=w.Readiness('reception_page')
                                deadline.end=time.monotonic()+45
                                if not w._open_reception(page,c,allow_login_redirect=True,deadline=deadline):
                                    raise w.Stop('session_expired','blocked')
                                w._begin_image_capture(page,c['source_url'])
                                ready[slot]=True
                                print(f'Parallel worker={slot} ready',flush=True)
                        print(f'Parallel worker={slot} page={n} rows={lo+1}-{hi} assigned',flush=True)
                        ids=s.live_list(w,page,n)
                        if tuple(ids)!=tuple(expected[n]):
                            raise w.Stop('source_id_list_changed','blocked')
                        for revision in range(4):
                            batch=s.bridge_ok(w,'source_id_live_page',page=n,ids=list(ids))
                            try:
                                for target in batch['targets']:
                                    if not lo<=int(target['index'])<hi:continue
                                    running()
                                    identifier=target['source_id']
                                    if not claim(lock,claims,attempted,identifier,slot):continue
                                    finished=False
                                    try:
                                        s.live_record(w,page,c,pathlib.Path(storage),r,n,ids,target)
                                        finished=True
                                    finally:
                                        release(lock,claims,attempted,identifier,slot,finished)
                                if tuple(s.live_list(w,page,n))!=tuple(expected[n]):
                                    raise w.Stop('source_id_list_changed','blocked')
                                results[task]='scanned'
                                break
                            except w.Stop as exc:
                                if exc.code not in s._LIST_MOVED:raise
                                if not w._open_reception(page,c,allow_login_redirect=True):
                                    raise w.Stop('session_expired','blocked')
                                ids=s.live_list(w,page,n)
                                if tuple(ids)!=tuple(expected[n]):raise w.Stop('source_id_list_changed','blocked')
                        else:
                            results[task]='moving'
                            errors.append((slot,'source_id_list_changed'))
                        reopen_attempts=0
                    except Exception as exc:
                        kind=w.browser_fault_kind(exc)
                        local_close=tab_closed(page,browser,exc)
                        local_wait=isinstance(exc,w.ReadinessTimeout) and not local_close
                        # A broken Playwright channel is not a broken patient.
                        # Detach and reconnect this worker to its verified tab;
                        # other workers retain their independent sessions.
                        if kind=='transport' or (kind=='target_closed' and not local_close):
                            running()
                            reopen_attempts+=1
                            if reopen_attempts<=3:
                                if page is not None:w._end_image_capture(page)
                                page=None
                                existing=page_token
                                browser=None
                                stack.close()
                                pw=stack.enter_context(sync_playwright())
                                print(f'Parallel worker={slot} reconnect channel page={n} attempt={reopen_attempts}',flush=True)
                                time.sleep(1)
                                continue
                            results[task]='channel_reconnect_exhausted'
                            errors.append((slot,'channel_reconnect_exhausted'))
                        elif local_close:
                            # Never replay a completed record: the original durable
                            # checkpoint and identity gate are checked on every retry.
                            running()
                            reopen_attempts+=1
                            if reopen_attempts<=3:
                                if page is not None:w._end_image_capture(page)
                                page=None
                                existing=None
                                page_token=None
                                print(f'Parallel worker={slot} tab closed; reopening page={n} attempt={reopen_attempts}',flush=True)
                                time.sleep(1)
                                continue
                            results[task]='tab_reopen_exhausted'
                            errors.append((slot,'tab_reopen_exhausted'))
                            print(f'Parallel worker={slot} tab reopen limit page={n}',flush=True)
                        elif local_wait or kind=='ui_wait':
                            results[task]='local_timeout'
                            errors.append((slot,'readiness_timeout'))
                            print(f'Parallel worker={slot} isolated stage={getattr(exc,"stage","browser_ui")} page={n}',flush=True)
                        else:raise
                        # The task gets one handoff after local retries. A
                        # surviving worker will check durable IDs/checkpoints.
                        if requeue_task(slot,task,tasks,leases,retries,lock):
                            print(f'Parallel worker={slot} page={n} handed back to queue',flush=True)
                        ready[slot]=False
                        return
                    print(f'Parallel worker={slot} page={n} outcome={results.get(task)}',flush=True)
                    task=next_task(slot,tasks,leases,lock,stop,running)
            finally:
                # Do not destroy the authenticated Chromium process when this
                # is its last tab. Leave healthy idle tabs for the operator;
                # the next run will replace all reception tabs.
                if page is not None:w._end_image_capture(page)
    except w.Stop as exc:
        if exc.code!='operator_pause':
            code=exc.code if re.fullmatch(r'[a-z0-9_]{1,80}',exc.code) else 'worker_error'
            errors.append((slot,code))
            print(f'Parallel worker={slot} stopped code={code}',flush=True)
        stop.set()
    except Exception as exc:
        errors.append((slot,'runtime_error'))
        import traceback
        where=';'.join(f.name+':'+str(f.lineno) for f in traceback.extract_tb(exc.__traceback__) if pathlib.Path(f.filename).name in ('worker.py','parallel_pilot.py','source_id_worker.py'))[-220:]
        print(f'Parallel worker={slot} exception={type(exc).__name__} category={w.browser_fault_kind(exc)} location={where}',flush=True)
        stop.set()
    finally:
        with lock:leases.pop(slot,None)


def memory_available():
    for line in pathlib.Path('/proc/meminfo').read_text().splitlines():
        if line.startswith('MemAvailable:'):return int(line.split()[1])*1024
    return 0

def main():
    os.umask(0o077)
    cfg=w.bridge('config')
    if not cfg.get('active') or not cfg.get('source_id_mode'):raise SystemExit('No active ID run')
    r=cfg['run'];w.RUN=int(r['id'])
    count=int(r['total_limit'])
    tabs=int(cfg.get('parallel_tabs',5))
    if not 1<=count<=50 or not 1<=tabs<=5:
        raise w.Stop('parallel_limit_requires_single_tab','blocked')
    workers=min(tabs,count)
    print(f'Parallel pilot: configured={tabs} workers={workers} target={count}',flush=True)
    storage=pathlib.Path(cfg['storage'])
    # Credentials remain in the coordinator only, never in worker arguments.
    login_c=cfg['connection']
    c={k:v for k,v in login_c.items() if k not in ('username','password')}
    for field,host in [('source_url','app.boghrat.com'),('login_url','account.boghrat.com')]:
        u=urlparse(c[field])
        if u.scheme!='https' or u.hostname!=host or u.username or u.password or u.port not in (None,443):raise SystemExit('Invalid origin')
    private=storage/'importer'
    with (private/'worker.lock').open('a') as owner:
        fcntl.flock(owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if not w._manual_profile_running(private/('profile-'+r['account_key'])):
            raise w.Stop('manual_browser_unavailable','blocked')
        # One coordinated reauthentication per invocation. A challenge,
        # credential rejection, user pause or other failure must not loop.
        for generation in range(2):
            w.require_running()
            expired=run_generation(r,c,login_c,storage,count,workers,renew=generation>0)
            if not expired:return
            if generation==1:raise w.Stop('session_expired','blocked')
            print('Parallel session expired; all workers stopped; restarting once',flush=True)
        return

def run_generation(r,c,login_c,storage,count,workers,renew=False):
        expected={}
        s.bridge_ok(w,'source_id_live_init')
        # Reuse the existing account-scoped Chromium profile. Only the
        # coordinator may sign in through the supported password form.
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser=pw.chromium.connect_over_cdp('http://127.0.0.1:9222',timeout=10000)
            if len(browser.contexts)!=1:
                raise w.Stop('manual_browser_context_ambiguous','blocked')
            context=browser.contexts[0]
            old=[page for page in context.pages if not page.is_closed() and
                 (w._reception_route(page) or w.boghrat_host(page.url)=='account.boghrat.com')]
            # Do not discard an outstanding authentication challenge.
            for stale in old:
                w.visible_block(stale,signing_in=True,allow_default_otp=True)
            fresh=context.new_page()
            fresh.set_default_timeout(15000)
            w._guard_source_dialogs(fresh)
            # Preserve the browser by creating a fresh tab before closing
            # old reception/login tabs. No unrelated tabs are touched.
            for stale in old:
                if not stale.is_closed():
                    if not (w._reception_route(stale) or w.boghrat_host(stale.url)=='account.boghrat.com'):
                        raise w.Stop('session_expired','blocked')
                    w.visible_block(stale,signing_in=True,allow_default_otp=True)
                    stale.close(run_before_unload=False)
            w.require_running()
            deadline=w.Readiness('reception_page')
            deadline.end=time.monotonic()+60
            w.sign_in(fresh,login_c,reuse_session=True,reception_deadline=deadline)
            w.require_running()
            if not w._reception_route(fresh) or not w._ready_rows(fresh):
                raise w.Stop('reception_not_ready','blocked')
            print('Parallel coordinator: reception session verified',flush=True)
            pages=[fresh]
            print(f'Parallel pilot: replaced {len(old)} old reception tabs',flush=True)
            if 1<=count<=50:
                # Bind the first three pages before any concurrent admission.
                # If the source list moves, fail closed instead of substituting
                # later patients for any of the first thirty.
                w.READINESS_SECONDS=25
                for n in range(1,(count+9)//10+1):
                    ids=s.live_list(w,pages[0],n)
                    need=min(10,count-(n-1)*10)
                    if len(ids)<need or any(i in prior for prior in expected.values() for i in ids):
                        raise w.Stop('source_id_list_changed','blocked')
                    expected[n]=tuple(ids)
                ordered=[i for ids in expected.values() for i in ids][:count]
                existing_snapshot=s.bridge_ok(w,'source_id_targets')['targets']
                if existing_snapshot:
                    if [t['source_id'] for t in existing_snapshot]!=ordered:
                        raise w.Stop('source_id_list_changed','blocked')
                else:
                    s.bridge_ok(w,'source_id_snapshot',ids=ordered)
                for n,ids in expected.items():
                    result=s.bridge_ok(w,'source_id_live_page',page=n,ids=list(ids))
                    if len(result['targets'])!=min(10,count-(n-1)*10):raise w.Stop('source_id_target_count','blocked')
                print('Five-tab pilot: first '+str(r['total_limit'])+' source IDs admitted in page order',flush=True)
            existing=[target_id(page) for page in pages[:workers]]
            if len(set(existing))!=len(existing):raise w.Stop('manual_browser_context_ambiguous','blocked')
            print('Parallel pilot: fresh reception verified; creating remaining tabs',flush=True)
        ctx=mp.get_context('spawn')
        start=time.monotonic()
        with ctx.Manager() as manager:
            lock=manager.RLock();startup=manager.Lock();ready=manager.dict();claims=manager.dict();attempted=manager.dict()
            stop=manager.Event();errors=manager.list();results=manager.dict()
            tasks=manager.Queue();leases=manager.dict();retries=manager.dict()
            plan=split_tasks(count,workers)
            for i in range(1,workers+1):leases[i]=plan[i-1]
            for task in plan[workers:]:tasks.put(task)
            procs=[ctx.Process(target=page_worker,args=(i,plan[i-1],existing[i-1] if i<=len(existing) else None,tasks,lock,startup,ready,claims,attempted,stop,errors,results,r,c,str(storage),expected,workers,leases,retries)) for i in range(1,workers+1)]
            for p in procs:p.start()
            try:
                while any(p.is_alive() for p in procs):
                    if memory_available()<400*1024**2:
                        errors.append((0,'memory_guard'));stop.set()
                    if time.monotonic()-start>1800:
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
                # Only a confirmed expired session may trigger coordinated
                # reauthentication; never retry a verification/access denial,
                # a storage failure, resource guard or ambiguous identity.
                codes=[code for _,code in errors]
                if 'session_expired' in codes and all(code in ('session_expired','readiness_timeout','tab_reopen_exhausted','channel_reconnect_exhausted') for code in codes) and not claims and all(p.exitcode==0 for p in procs):
                    print('Parallel coordinator: session expired; durable checkpoints retained',flush=True)
                    return True
                manual=next((code for code in codes if code in ('human_verification','verification_required','manual_login_required','clinic_mismatch')),None)
                if manual:
                    w.bridge('stop',run_id=w.RUN,status='blocked',code=manual)
                    return False
                progress=s.bridge_ok(w,'source_id_live_progress')['progress']
                fatal=any(code not in ('readiness_timeout','tab_reopen_exhausted','channel_reconnect_exhausted') for code in codes)
                if int(progress['completed'])==count and not int(progress['held']) and not int(progress['pending']) and not fatal and not claims and not leases and all(p.exitcode==0 for p in procs):
                    w.bridge('stop',run_id=w.RUN,status='complete',code='source_id_target_complete')
                else:
                    reason=next((x for x in codes if x in ('memory_guard','pilot_time_limit','runtime_error','source_id_list_changed','channel_reconnect_exhausted','tab_reopen_exhausted','readiness_timeout')), 'source_id_review_pending')
                    w.bridge('parallel_finish',run_id=w.RUN,failed=True,code=reason)
            print('Five-tab pilot summary pages='+str(sorted(results.items()))+' unique_attempted='+str(len(attempted))+' errors='+str(list(errors))+' elapsed_seconds='+str(round(time.monotonic()-start,1)),flush=True)

if __name__=='__main__':
    try:main()
    except w.Stop as e:
        if w.RUN:
            if e.code in ('human_verification','verification_required','manual_login_required','session_expired','unexpected_login_origin','clinic_mismatch') or getattr(e,'stage','').startswith('login_'):
                w.bridge('stop',run_id=w.RUN,status='blocked',code=e.code)
            else:w.bridge('parallel_finish',run_id=w.RUN,failed=True)
        print('Five-tab pilot stopped: '+e.code+' stage='+str(getattr(e,'stage','none')),flush=True)
        sys.exit(1)
    except Exception as exc:
        # Do not let the timer repeatedly launch a failed run.
        if w.RUN:
            try:w.bridge('parallel_finish',run_id=w.RUN,failed=True)
            except Exception:pass
        print('Five-tab pilot stopped: runtime_error '+type(exc).__name__,flush=True)
        sys.exit(1)
