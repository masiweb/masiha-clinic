#!/usr/bin/env python3
"""Unified multi-tab importer: ordered admission, durable checkpoints, end verification."""
import multiprocessing as mp
import os, pathlib, queue, time, fcntl, re, sys
from urllib.parse import urlparse
from contextlib import ExitStack
import worker as w
import source_id_worker as s
from browser_controller import browser_controller, claim_download_page, connect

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

def check_worker_tab_capacity(context, owners, slot, cap, replacing=None):
    # The browser can contain unrelated/manual tabs and protected source readers.
    # Limit only live targets owned by this generation; never close foreign tabs.
    live={}
    for candidate in context.pages:
        if candidate.is_closed():continue
        try: token=target_id(candidate)
        except Exception:
            if candidate.is_closed():continue
            raise
        if token in owners:live[token]=owners[token]
    own=[token for token, owner in live.items() if owner==slot]
    if replacing is not None:
        if own!=[replacing] or len(live)>cap:
            raise w.Stop('browser_tab_owner_unconfirmed','blocked')
    elif own or len(live)>=cap:
        raise w.Stop('browser_tab_owner_unconfirmed','blocked')

PAGE_GUARD=100000

# Recovery never races an older generation: all its workers have exited
# before the timer starts a fresh browser pass. Explicit integrity, access,
# operator and protected-source failures remain fail-closed.
RECORD_GENERATION_RESTART={'history_tab_restart','attachment_download_restart','record_generation_restart'}
RETRYABLE_GENERATION={
    'source_id_list_changed','list_changed_resume_review',
    'channel_reconnect_exhausted','tab_reopen_exhausted','readiness_timeout',
    'browser_transport_retry','reception_tab_closed','manual_browser_unavailable','history_tab_restart',
    'reception_not_ready','memory_guard','runtime_error','worker_process_exit',
}|RECORD_GENERATION_RESTART

def retry_code(code):
    return 'record_generation_restart' if code in s.RECORD_RESTART_CODES else code

def generation_retry(codes,phase,clean_exit):
    codes=[retry_code(code) for code in codes]
    if not clean_exit or not codes or any(code not in RETRYABLE_GENERATION for code in codes):
        return None
    if phase=='done':return None
    # A rejected stored page must force an ordered live sweep, even if a
    # different tab also requested recovery during the same generation.
    moved=next((code for code in codes if code in ('source_id_list_changed','list_changed_resume_review')),None)
    if moved:return moved
    record_restart=next((code for code in codes if code in RECORD_GENERATION_RESTART),None)
    if record_restart:return record_restart
    return codes[-1]

def defer_generation(code):
    code=retry_code(code)
    if code not in RETRYABLE_GENERATION:raise ValueError('unsupported_retry')
    result=w.bridge('parallel_retry',run_id=w.RUN,code=code)
    if not result.get('ok'):raise w.Stop('local_storage_error')
    if not result.get('stop'):
        print('Parallel deferred recovery: code='+code+' delay_seconds='+str(result['delay_seconds']),flush=True)

def requested_workers(count,tabs):
    if not 0<=count<=100000 or tabs<1:
        raise ValueError('parallel_bounds')
    return min(tabs,(count+9)//10 if count else PAGE_GUARD)

def initial_plan(count,tabs):
    return [(n,0,10) for n in range(1,requested_workers(count,tabs)+1)]

def memory_limited_workers(requested,available):
    # Conservative admission estimate, not a configured tab ceiling.
    # Preserve 512 MiB for the host and budget 256 MiB per worker.
    return min(requested,max(0,(available-512*1024**2)//(256*1024**2)))

def initial_schedule(count,workers):
    return {'phase':'extract','next_page':workers+1,'admit_next':1,
            'end_page':(count+9)//10 if count else PAGE_GUARD,
            'end_confirmed':False,'admitted':0,'count':count,
            'verified':0,'failed':False}

def recovery_plan(rows,count,workers):
    # A contiguous, full, unique durable page prefix is required. Each
    # assigned page is compared with this exact live ID list before reading,
    # and final verification still checks all pages, including saved ones.
    if not rows:return None
    pages={};open_pages=set();priority=set();seen={}
    for item in rows:
        try:n=int(item['page_no']);row=int(item['row_no']);identifier=item['source_id']
        except (KeyError,ValueError,TypeError):return None
        if not 1<=n<=PAGE_GUARD or not isinstance(identifier,str) or not s.VALID.fullmatch(identifier):return None
        ids=pages.setdefault(n,[])
        if row!=len(ids) or row>=10 or identifier in seen:return None
        ids.append(identifier);seen[identifier]=n
        if item.get('status')!='complete':
            open_pages.add(n)
            if item.get('restart'):priority.add(n)
    last=len(pages)
    if set(pages)!=set(range(1,last+1)) or any(len(ids)!=10 for ids in pages.values()):return None
    used=len(seen)
    end=(count+9)//10 if count else PAGE_GUARD
    if last>end or (count and used>count):return None
    pending=sorted(open_pages,key=lambda n:(n not in priority,n))
    initial=pending[:workers]
    backlog=pending[workers:]
    next_page=last+1
    while len(initial)<workers and next_page<=end:
        initial.append(next_page);next_page+=1
    if not initial:return None
    schedule=initial_schedule(count,len(initial))
    schedule.update(admit_next=last+1,next_page=next_page,admitted=used)
    return dict(plan=[(n,0,10) for n in initial],backlog=[(n,0,10) for n in backlog],
                expected={n:tuple(ids) for n,ids in pages.items()},seen=seen,schedule=schedule)

def page_ids_or_end(page,n):
    try:return tuple(s.live_list(w,page,n))
    except w.Stop as exc:
        if exc.code=='end_of_list':return None
        raise

def admit_page(n,ids,expected,seen,schedule,lock,running):
    # Ordered admissions enforce a deterministic finite limit and prevent
    # a fast later page from consuming the target budget before earlier pages.
    while True:
        running()
        with lock:
            if n in expected:
                if ids!=tuple(expected[n]):raise w.Stop('source_id_list_changed','blocked')
                return True
            if schedule['end_confirmed'] and n>schedule['end_page']:
                if ids is not None:raise w.Stop('source_id_list_changed','blocked')
                return False
            if n==schedule['admit_next']:
                if ids is None:
                    schedule['end_page']=n-1
                    schedule['end_confirmed']=True
                    return False
                if not 1<=len(ids)<=10 or len(set(ids))!=len(ids) or any(x in seen for x in ids):
                    raise w.Stop('source_id_list_changed','blocked')
                count=schedule['count']
                need=min(len(ids),count-schedule['admitted']) if count else len(ids)
                if need<=0:raise w.Stop('source_id_target_count','blocked')
                batch=s.bridge_ok(w,'source_id_live_page',page=n,ids=list(ids))
                if [x['source_id'] for x in batch['targets']]!=list(ids[:need]):
                    raise w.Stop('source_id_target_count','blocked')
                expected[n]=ids
                for identifier in ids:seen[identifier]=n
                schedule['admitted']+=need
                schedule['admit_next']=n+1
                if count and schedule['admitted']==count:schedule['end_page']=n
                print(f'Parallel admitted page={n} total={schedule["admitted"]}',flush=True)
                return True
            if n<schedule['admit_next']:raise w.Stop('source_id_list_changed','blocked')
        time.sleep(.25)

def verify_page(n,ids,expected,schedule,lock):
    with lock:
        if n<=schedule['end_page']:
            if n not in expected or ids!=tuple(expected[n]):
                raise w.Stop('source_id_list_changed','blocked')
        elif not (schedule['end_confirmed'] and n==schedule['end_page']+1 and ids is None):
            raise w.Stop('source_id_list_changed','blocked')
        schedule['verified']+=1


def tab_closed(page,browser,exc):
    # A browser-wide loss is not a local tab failure.
    if browser is None or not browser.is_connected():return False
    if isinstance(exc,w.Stop) and exc.code not in ('reception_tab_closed','readiness_timeout','reception_browser_error'):
        return False
    return (page is not None and page.is_closed()) or (
        isinstance(exc,w.Stop) and exc.code=='reception_tab_closed')

def next_task(slot,tasks,leases,lock,stop,running,schedule):
    with lock:leases.pop(slot,None)
    while not stop.is_set():
        running()
        with lock:
            try:task=tasks.get_nowait()
            except queue.Empty:task=None
            if task is not None:
                leases[slot]=task
                return task
            phase=schedule['phase']
            if phase in ('done','incomplete'):return None
            end=schedule['end_page']
            last=end+(1 if phase=='verify' and schedule['end_confirmed'] else 0)
            n=schedule['next_page']
            if n<=last:
                schedule['next_page']=n+1
                task=(n,0,10);leases[slot]=task
                return task
            if not leases:
                if schedule['failed']:
                    schedule['phase']='incomplete';return None
                if phase=='extract':
                    if schedule['admit_next']!=end+1 or (not schedule['count'] and not schedule['end_confirmed']):
                        schedule['phase']='incomplete';return None
                    if schedule['count'] and schedule['admitted']!=schedule['count']:
                        schedule['phase']='incomplete';return None
                    schedule['phase']='verify';schedule['next_page']=1
                    print(f'Parallel final verification: pages={end}',flush=True)
                    continue
                if schedule['verified']==last:schedule['phase']='done'
                else:schedule['phase']='incomplete'
                return None
        time.sleep(.5)
    return None


def requeue_task(slot,task,tasks,leases,retries,lock,phase="extract"):
    with lock:
        key=(phase,*task)
        if retries.get(key,0)>=1:
            leases.pop(slot,None)
            return False
        retries[key]=retries.get(key,0)+1
        tasks.put(task)
        leases.pop(slot,None)
        return True

def page_worker(slot, first, existing, tasks, lock, startup, ready, claims, attempted, stop, errors, results, r, c, storage, expected, workers, leases, retries, seen, schedule, record_faults, controller, owners):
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
    replace_owned=False
    try:
        with ExitStack() as stack:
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
                                    browser=stack.enter_context(connect(controller))
                                if not browser.is_connected() or len(browser.contexts)!=1:
                                    raise w.Stop('manual_browser_unavailable','blocked')
                                context=browser.contexts[0]
                                if existing:
                                    if owners.get(existing)!=slot:
                                        raise w.Stop("browser_tab_owner_unconfirmed","blocked")
                                    matches=[]
                                    for candidate in context.pages:
                                        if candidate.is_closed():continue
                                        try:
                                            if target_id(candidate)==existing:matches.append(candidate)
                                        except Exception:
                                            if not candidate.is_closed():raise
                                    existing=None
                                    if len(matches)>1:
                                        raise w.Stop("browser_tab_owner_unconfirmed","blocked")
                                    page=matches[0] if matches else None
                                old_page=None
                                if replace_owned and page is not None and not page.is_closed():
                                    # Repeated driver errors may persist on the same target.
                                    # Replace only this worker's verified, clean source tab.
                                    w.visible_block(page)
                                    if not w._reception_route(page):
                                        raise w.Stop('recovery_popup_requires_review','blocked')
                                    w.assert_safe_tab_replacement(page)
                                    old_page=page
                                    check_worker_tab_capacity(context,owners,slot,workers,replacing=target_id(old_page))
                                    page=context.new_page()
                                replace_owned=False
                                if page is None or page.is_closed():
                                    check_worker_tab_capacity(context,owners,slot,workers)
                                    page=context.new_page()
                                target=target_id(page)
                                if owners.get(target,slot)!=slot:
                                    raise w.Stop("browser_tab_owner_unconfirmed","blocked")
                                claim_download_page(page)
                                owners[target]=slot
                                page_token=target
                                page.set_default_timeout(15000)
                                w._guard_source_dialogs(page)
                                if old_page is not None:
                                    # Do not discard edits or a challenge appearing between checks.
                                    w.visible_block(old_page)
                                    w.assert_safe_tab_replacement(old_page)
                                    old_token=target_id(old_page)
                                    old_page.close(run_before_unload=False)
                                    owners.pop(old_token,None)
                                    print(f'Parallel worker={slot} replaced clean browser target',flush=True)
                                deadline=w.Readiness('reception_page')
                                deadline.end=time.monotonic()+45
                                if not w._open_reception(page,c,allow_login_redirect=True,deadline=deadline):
                                    raise w.Stop('session_expired','blocked')
                                w._begin_image_capture(page,c['source_url'])
                                ready[slot]=True
                                print(f'Parallel worker={slot} ready',flush=True)
                        print(f'Parallel worker={slot} page={n} rows={lo+1}-{hi} assigned',flush=True)
                        ids=page_ids_or_end(page,n)
                        if schedule['phase']=='verify':
                            verify_page(n,ids,expected,schedule,lock)
                            results[task]='verified'
                            reopen_attempts=0
                            task=next_task(slot,tasks,leases,lock,stop,running,schedule)
                            continue
                        if not admit_page(n,ids,expected,seen,schedule,lock,running):
                            results[task]='end'
                            reopen_attempts=0
                            task=next_task(slot,tasks,leases,lock,stop,running,schedule)
                            continue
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
                                        # A successful new record resets the consecutive
                                        # channel budget; skipping a saved ID does not.
                                        if target['status']!='complete':
                                            reopen_attempts=0
                                            with lock:record_faults.pop(identifier,None)
                                    except Exception as exc:
                                        if isinstance(exc,w.Stop) and exc.code in s._TAB_REVIEW and getattr(exc,'record_held',False):
                                            finished=True
                                        kind=w.browser_fault_kind(exc)
                                        if kind in ('transport','target_closed'):
                                            with lock:
                                                failures=record_faults.get(identifier,0)+1
                                                record_faults[identifier]=failures
                                            if failures>=3:
                                                # Bridge verifies the admitted ID and exact location.
                                                # A committed checkpoint is never overwritten by hold.
                                                s.bridge_ok(w,'source_id_hold',ordinal=int(target['ordinal']),
                                                    source_id=identifier,page=n,row=int(target['index']),
                                                    error_code='browser_record_recovery_exhausted')
                                                finished=True
                                                # This ID no longer blocks the rest of the page.
                                                reopen_attempts=1
                                                print(f'Source ID review: ordinal={target["ordinal"]} code=browser_record_recovery_exhausted',flush=True)
                                        raise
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
                            schedule['failed']=True
                            stop.set()
                        reopen_attempts=0
                    except Exception as exc:
                        if isinstance(exc,w.Stop) and exc.code in s._TAB_REVIEW:
                            # Never discard a potentially edited source tab.
                            # Only transfer already admitted work to a healthy tab.
                            errors.append((slot,exc.code))
                            ready[slot]=False
                            if schedule['phase']=='extract' and n not in expected:
                                schedule['failed']=True;stop.set()
                            elif not requeue_task(slot,task,tasks,leases,retries,lock,schedule['phase']):
                                schedule['failed']=True
                            print(f'Parallel worker={slot} protected tab; page={n} review={exc.code}',flush=True)
                            return
                        kind=w.browser_fault_kind(exc)
                        local_close=tab_closed(page,browser,exc)
                        local_wait=isinstance(exc,w.ReadinessTimeout) and not local_close
                        # A broken Playwright channel is not a broken patient.
                        # Detach and reconnect this worker to its verified tab;
                        # other workers retain their local controller channels.
                        if kind=='transport' or (kind=='target_closed' and not local_close):
                            running()
                            reopen_attempts+=1
                            if reopen_attempts<=3:
                                if page is not None:w._end_image_capture(page)
                                page=None
                                existing=page_token
                                replace_owned=reopen_attempts>=2
                                browser=None
                                stack.close()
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
                                replace_owned=False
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
                        # A missing admission cannot be skipped: higher pages
                        # are waiting for it. Retry its own channel before
                        # stopping safely. Already admitted tasks may be handed off.
                        if schedule['phase']=='extract' and n not in expected:
                            if reopen_attempts<3:
                                reopen_attempts+=1
                                if page is not None:w._end_image_capture(page)
                                page=None;existing=page_token;browser=None
                                stack.close()
                                continue
                            schedule['failed']=True
                            stop.set()
                            return
                        if requeue_task(slot,task,tasks,leases,retries,lock,schedule["phase"]):
                            print(f'Parallel worker={slot} page={n} handed back to queue',flush=True)
                        else:schedule['failed']=True
                        ready[slot]=False
                        # Reinitialize this slot; do not permanently lose a
                        # worker during a long transfer.
                        if page is not None:w._end_image_capture(page)
                        page=None;existing=page_token;browser=None
                        replace_owned=True
                        stack.close()
                        reopen_attempts=0
                        task=next_task(slot,tasks,leases,lock,stop,running,schedule)
                        continue
                    print(f'Parallel worker={slot} page={n} outcome={results.get(task)}',flush=True)
                    task=next_task(slot,tasks,leases,lock,stop,running,schedule)
                    if task is not None and page is not None and memory_available()<900*1024**2:
                        print('Parallel memory pressure: requesting safe tab replacement',flush=True)
                        w._end_image_capture(page)
                        existing=page_token
                        page=None
                        replace_owned=True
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
    if not cfg.get('active'):return
    r=cfg['run'];w.RUN=int(r['id'])
    if not cfg.get('source_id_mode'):raise w.Stop('source_id_mode_required','blocked')
    count=int(r['total_limit'])
    tabs=int(cfg.get('parallel_tabs',5))
    workers=requested_workers(count,tabs)
    print(f'Parallel engine: configured={tabs} requested_workers={workers} target={count}',flush=True)
    storage=pathlib.Path(cfg['storage'])
    # Credentials remain in the coordinator only, never in worker arguments.
    login_c=cfg['connection']
    c={k:v for k,v in login_c.items() if k not in ('username','password')}
    for field,host in [('source_url','app.boghrat.com'),('login_url','account.boghrat.com')]:
        u=urlparse(c[field])
        if u.scheme!='https' or u.hostname!=host or u.username or u.password or u.port not in (None,443):raise SystemExit('Invalid origin')
    private=storage/'importer'
    with (private/'worker.lock').open('a') as owner:
        try:fcntl.flock(owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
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
            time.sleep(5)
            w.require_running()
        return

def run_generation(r,c,login_c,storage,count,workers,renew=False):
    with browser_controller("http://127.0.0.1:9222") as controller:
        return run_controlled_generation(r,c,login_c,storage,count,workers,controller)


def resume_history_target(fresh,c,storage,r):
    """Retry the exact durable failed ID before dispatching more admissions.
    If the page moved, use the normal verified ordered sweep instead of
    assuming that the old row still belongs to the same person.
    """
    recovery=s.bridge_ok(w,'source_id_history_retry')
    target=recovery.get('target')
    if not target:return False
    n=int(target['page_no'])
    rows=recovery.get('rows',[])
    expected=tuple(item['source_id'] for item in rows)
    # A full match is required; do not admit unknown IDs out of page order.
    if not expected or [int(item['row_no']) for item in rows]!=list(range(len(rows))):
        print('History recovery: durable page layout changed; verified sweep required',flush=True)
        return False
    ids=page_ids_or_end(fresh,n)
    index=int(target['row_no'])
    if ids!=expected or not 0<=index<len(expected) or ids[index]!=target['source_id']:
        print('History recovery: source list changed; verified sweep required',flush=True)
        return False
    batch=s.bridge_ok(w,'source_id_live_page',page=n,ids=list(ids))['targets']
    exact=next((x for x in batch if x['source_id']==target['source_id']
                and int(x['ordinal'])==int(target['ordinal']) and int(x['index'])==index),None)
    if not exact:raise w.Stop('source_id_list_changed','blocked')
    if exact['status']=='complete':return True
    label='Attachment' if target.get('error_code')=='timeline_download_unconfirmed' else 'History'
    print(f'{label} recovery: retrying admitted ordinal={target["ordinal"]} page={n} row={index+1}',flush=True)
    old_wait=w.READINESS_SECONDS;old_personal=w.PERSONAL_TAB_READINESS_SECONDS
    w.READINESS_SECONDS=25;w.PERSONAL_TAB_READINESS_SECONDS=30
    try:
        w._begin_image_capture(fresh,c['source_url'])
        s.live_record(w,fresh,c,storage,r,n,ids,exact)
    finally:
        w._end_image_capture(fresh)
        w.READINESS_SECONDS=old_wait;w.PERSONAL_TAB_READINESS_SECONDS=old_personal
    return True


def run_controlled_generation(r,c,login_c,storage,count,workers,controller):
        c={**c,'_parallel_tab_cap':workers}
        state=s.bridge_ok(w,'source_id_live_init')
        if int(state['count'])!=count:raise w.Stop('source_id_target_count','blocked')
        # Reuse the existing account-scoped Chromium profile. Only the
        # coordinator may sign in through the supported password form.
        with connect(controller) as browser:
            if len(browser.contexts)!=1:
                raise w.Stop('manual_browser_context_ambiguous','blocked')
            context=browser.contexts[0]
            old=[page for page in context.pages if not page.is_closed() and
                 (w._reception_route(page) or w.boghrat_host(page.url)=='account.boghrat.com')]
            # Preserve potentially edited or ambiguous readers, including
            # those left by a previous stopped run.
            protected=[];replaceable=[]
            for stale in old:
                w.visible_block(stale,signing_in=True,allow_default_otp=True)
                try:
                    if w._reception_route(stale):w.assert_safe_tab_replacement(stale)
                except w.Stop as exc:
                    if exc.code not in s._TAB_REVIEW:raise
                    protected.append(stale)
                    print('Parallel coordinator: source tab preserved for review code='+exc.code,flush=True)
                else:replaceable.append(stale)
            if protected:
                workers-=len(protected)
                if workers<1:raise w.Stop('recovery_popup_requires_review','blocked')
                print(f'Parallel coordinator: protected_tabs={len(protected)} active_workers={workers}',flush=True)
            old=replaceable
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
                    if w._reception_route(stale):w.assert_safe_tab_replacement(stale)
                    stale.close(run_before_unload=False)
            w.require_running()
            deadline=w.Readiness('reception_page')
            deadline.end=time.monotonic()+60
            w.sign_in(fresh,login_c,reuse_session=True,reception_deadline=deadline)
            w.require_running()
            if not w._reception_route(fresh) or not w._ready_rows(fresh):
                raise w.Stop('reception_not_ready','blocked')
            print('Parallel coordinator: reception session verified',flush=True)
            # All workers restart together; the durable incomplete pages
            # are assigned first instead of blocking every tab on one chart.
            available=memory_available()
            capacity=memory_limited_workers(workers,available)
            if capacity<1:raise w.Stop('memory_guard','blocked')
            if capacity<workers:
                print(f'Parallel tab admission: requested={workers} active_workers={capacity} available_mib={available//1048576}',flush=True)
            workers=capacity
            print(f'Parallel engine: active_workers={workers}',flush=True)
            pages=[fresh]
            print(f'Parallel engine: replaced {len(old)} old reception tabs',flush=True)
            existing=[target_id(page) for page in pages[:workers]]
            if len(set(existing))!=len(existing):raise w.Stop('manual_browser_context_ambiguous','blocked')
            print('Parallel engine: fresh reception verified; creating remaining tabs',flush=True)
        resume=s.bridge_ok(w,'source_id_resume_plan')
        recovered=recovery_plan(resume.get('rows',[]),count,workers)
        if recovered:
            workers=len(recovered['plan'])
            c['_parallel_tab_cap']=workers
            print(f'Parallel durable resume: admitted={recovered["schedule"]["admitted"]} first_pages={[x[0] for x in recovered["plan"]]} queued_pages={len(recovered["backlog"])}',flush=True)
        else:
            print('Parallel durable resume: verified ordered sweep',flush=True)
        ctx=mp.get_context('spawn')
        start=time.monotonic()
        with ctx.Manager() as manager:
            lock=manager.RLock();startup=manager.Lock();ready=manager.dict();claims=manager.dict();attempted=manager.dict()
            stop=manager.Event();errors=manager.list();results=manager.dict()
            tasks=manager.Queue();leases=manager.dict();retries=manager.dict()
            expected=manager.dict(recovered['expected'] if recovered else {})
            seen=manager.dict(recovered['seen'] if recovered else {})
            record_faults=manager.dict()
            owners=manager.dict({target: slot for slot, target in enumerate(existing, 1)})
            plan=recovered['plan'] if recovered else initial_plan(count,workers)
            schedule=manager.dict(recovered['schedule'] if recovered else initial_schedule(count,workers))
            if recovered:
                for task in recovered['backlog']:tasks.put(task)
            for i in range(1,workers+1):leases[i]=plan[i-1]
            procs=[ctx.Process(target=page_worker,args=(i,plan[i-1],existing[i-1] if i<=len(existing) else None,tasks,lock,startup,ready,claims,attempted,stop,errors,results,r,c,str(storage),expected,workers,leases,retries,seen,schedule,record_faults,controller,owners)) for i in range(1,workers+1)]
            for p in procs:p.start()
            try:
                while any(p.is_alive() for p in procs):
                    if memory_available()<400*1024**2:
                        print('Parallel memory guard: available_mib='+str(memory_available()//1048576),flush=True)
                        errors.append((0,'memory_guard'));stop.set()
                    if any(p.exitcode not in (None,0) for p in procs):stop.set()
                    if stop.is_set():break
                    for p in procs:p.join(.2)
            finally:
                stop.set()
                # Let in-flight browser reads and serialized bridge calls unwind;
                # never restart a generation while a prior worker can still write.
                deadline=time.monotonic()+90
                for p in procs:p.join(max(0,deadline-time.monotonic()))
                for p in procs:
                    if p.is_alive():p.terminate();p.join()
            state=w.bridge('state',run_id=w.RUN)
            if state.get('run',{}).get('status')=='running':
                # Only a confirmed expired session may trigger coordinated
                # reauthentication; never retry a verification/access denial,
                # a storage failure, resource guard or ambiguous identity.
                codes=[code for _,code in errors]
                if claims or leases or any(p.exitcode!=0 for p in procs):
                    codes.append('worker_process_exit')
                if 'session_expired' in codes and all(code in ('session_expired','readiness_timeout','tab_reopen_exhausted','channel_reconnect_exhausted') for code in codes) and not claims and all(p.exitcode==0 for p in procs):
                    print('Parallel coordinator: session expired; durable checkpoints retained',flush=True)
                    return True
                manual=next((code for code in codes if code in ('human_verification','verification_required','manual_login_required','clinic_mismatch')),None)
                if manual:
                    w.bridge('stop',run_id=w.RUN,status='blocked',code=manual)
                    return False
                progress=s.bridge_ok(w,'source_id_live_progress')['progress']
                fatal=any(code not in ('readiness_timeout','tab_reopen_exhausted','channel_reconnect_exhausted') for code in codes)
                captured=int(progress['captured']);completed=int(progress['completed'])
                # Unlimited means a verified end and all captured IDs committed.
                # Positive limit means exactly that many committed, in order.
                complete=(completed==count if count else completed==captured)
                # A rescan may have observed a different set of IDs. A
                # completed historical ID not seen in this sweep is not proof
                # that the present source list was fully covered.
                if not count and captured!=schedule['admitted']:complete=False
                clean_exit=not claims and not leases and all(p.exitcode==0 for p in procs)
                if not codes and not int(progress['held']) and (schedule['phase']!='done' or not complete):
                    # An interrupted or internally incomplete sweep with no
                    # clinical review holds is a technical recovery, not a
                    # reason to silently pause the timer.
                    codes.append('source_id_list_changed')
                # A dead process may leave stale manager claims, but can no
                # longer write. The systemd unit drains before the next timer
                # starts; resume from persisted DB state, not those claims.
                retry_phase='incomplete' if schedule['phase']=='done' and not complete else schedule['phase']
                retry=generation_retry(codes,retry_phase,all(not p.is_alive() for p in procs))
                if schedule['phase']=='done' and complete and not int(progress['held']) and not int(progress['pending']) and not fatal and clean_exit:
                    w.bridge('stop',run_id=w.RUN,status='complete',code='source_id_target_complete')
                elif retry:
                    defer_generation(retry)
                else:
                    local_codes={'channel_reconnect_exhausted','tab_reopen_exhausted','readiness_timeout'}
                    reason=next((x for x in reversed(codes) if x not in local_codes),None)
                    if reason is None:
                        reason='source_id_review_pending' if int(progress['held']) else next((x for x in reversed(codes) if x in local_codes),'source_id_review_pending')
                    w.bridge('parallel_finish',run_id=w.RUN,failed=True,code=reason)
            print('Parallel summary phase='+str(schedule['phase'])+' admitted='+str(schedule['admitted'])+' verified_pages='+str(schedule['verified'])+' unique_attempted='+str(len(attempted))+' error_count='+str(len(errors))+' elapsed_seconds='+str(round(time.monotonic()-start,1)),flush=True)

if __name__=='__main__':
    try:main()
    except w.Stop as e:
        if w.RUN:
            if e.code in ('human_verification','verification_required','manual_login_required','session_expired','unexpected_login_origin','clinic_mismatch') or getattr(e,'stage','').startswith('login_'):
                w.bridge('stop',run_id=w.RUN,status='blocked',code=e.code)
            elif retry_code(e.code) in RETRYABLE_GENERATION and not getattr(e,'stage','').startswith('login_'):
                defer_generation(e.code)
                sys.exit(0)
            else:w.bridge('parallel_finish',run_id=w.RUN,failed=True,code=e.code)
        print('Parallel engine stopped: '+e.code+' stage='+str(getattr(e,'stage','none')),flush=True)
        sys.exit(1)
    except Exception as exc:
        # Do not let the timer repeatedly launch a failed run.
        if w.RUN:
            try:
                print('Parallel engine unexpected technical failure: '+type(exc).__name__,flush=True)
                defer_generation('runtime_error')
                sys.exit(0)
            except Exception:pass
        print('Parallel engine stopped: runtime_error '+type(exc).__name__,flush=True)
        sys.exit(1)
