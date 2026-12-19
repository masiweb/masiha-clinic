"""ID-first importer; incremental page-bound target snapshot, all browser actions via verified UI."""
import re
import hashlib
from playwright.sync_api import TimeoutError as BrowserTimeout

VALID=re.compile(r'[A-Za-z0-9_-]{1,128}\Z')
ROW_JS=r"""rows=>{
 if(!rows.length||!window.angular||!rows.every(r=>r.getAttribute('ng-repeat')==='item in patients track by item.id'))return null;
 return rows.map(r=>{
  const id=angular.element(r).scope()?.item?.id;
  return ((typeof id==='string'&&/^[A-Za-z0-9_-]{1,128}$/.test(id))||(typeof id==='number'&&Number.isSafeInteger(id)&&id>0))?String(id):null;
 });
}"""
PANEL_JS=r"""(r,id)=>{
 const scope=window.angular?.element(r).scope();
 return !!scope&&Object.prototype.hasOwnProperty.call(scope,'patient')&&String(scope.patient?.id??'')===id;
}"""

def row_ids(w,page):
    ids=w.patient_rows(page).evaluate_all(ROW_JS)
    if not ids or any(not isinstance(x,str) or not VALID.fullmatch(x) for x in ids) or len(set(ids))!=len(ids):
        raise w.Stop('source_id_unconfirmed','blocked')
    return tuple(ids)

def check_panel(w,panel,identifier):
    if panel.count()!=1 or not panel.evaluate(PANEL_JS,identifier):
        raise w.Stop('source_id_panel_mismatch','blocked')

def check_row(w,page,index,proof):
    if not proof or 'source_id' not in proof:return
    current=row_ids(w,page)
    if index>=len(current) or current[index]!=proof['source_id'] or current!=tuple(proof['page_ids']):
        raise w.Stop('source_id_list_changed','blocked')

def key(account,identifier):
    return hashlib.sha256(('boghrat:patient:v1:'+account+':'+identifier).encode()).hexdigest()

def bridge_ok(w,op,**kwargs):
    r=w.bridge(op,run_id=w.RUN,**kwargs)
    if r.get('stop'):raise w.Stop('operator_pause','paused')
    if not r.get('ok'):raise w.Stop(r.get('error','source_id_storage_error'),'blocked')
    return r

def list_page(w,page,n,need=10,expected=None):
    w.require_running()
    w.turn_page(page,n)
    w.wait_rows(page)
    if w.page_number(page)!=n:raise w.Stop('source_id_list_changed','blocked')
    def ready():
        ids=row_ids(w,page)
        if len(ids)<need or len(ids)>10:return None
        if expected is not None and ids[:need]!=tuple(expected):return None
        return ids
    try:return w.Readiness('source_id_page_ids',n).until(ready)
    except w.ReadinessTimeout as exc:
        raise w.Stop('source_id_list_changed','blocked') from exc

def record_timeout(exc):
    # Only errors isolated to an individual verified chart may enter the queue.
    stage=getattr(exc,'stage','')
    return stage.startswith(('history_','profile_','personal_','timeline_','ehr_','form_','record_','media_','gallery_','document_','attachment_','section_'))

def run_fixed(w,page,c,storage,r):
    state=bridge_ok(w,'source_id_progress')
    count=int(state['count'])
    if count<1 or count!=int(r['total_limit']):raise w.Stop('source_id_target_count','blocked')
    progress=state['progress']
    captured=int(progress['captured'])
    if captured>count or (captured!=count and captured%10):raise w.Stop('source_id_target_count','blocked')
    first=min(int(progress['first_open'] or (captured+1)),captured+1)
    first_page=(first-1)//10+1
    hold_codes={'profile_name_unconfirmed','profile_name_conflict','source_id_legacy_review','legacy_patient_name_key_review','timeline_attachment_ownership_unconfirmed','timeline_attachment_date_unconfirmed','source_id_national_conflict','source_id_ownership_conflict',
                'admission_form_review','appointment_items_reconciliation_review','appointment_mapping_review',
                'service_mapping_review','goods_mapping_review','practitioner_mapping_review',
                'source_id_profile_unconfirmed','profile_name_unconfirmed','profile_name_conflict','appointment_identity_conflict','appointment_status_unconfirmed','appointment_practitioner_unconfirmed','appointment_evidence_conflict','attachment_format_unconfirmed','attachment_date_unconfirmed'}
    for n in range(first_page,(count+9)//10+1):
        need=min(10,count-(n-1)*10)
        block=bridge_ok(w,'source_id_targets',page=n)['targets']
        if not block:
            observed=list_page(w,page,n,need)
            # Commit this page only, before reading any chart on it.
            bridge_ok(w,'source_id_page',page=n,ids=list(observed[:need]))
            block=bridge_ok(w,'source_id_targets',page=n)['targets']
            print('Source ID page registered: page=%d count=%d'%(n,len(block)),flush=True)
        if len(block)!=need:raise w.Stop('source_id_page_gap','blocked')
        if all((t['status']=='complete' and t['record_id']) or
               (t['finance_status']=='pending' and t['error_code']=='finance_review_pending') for t in block):
            continue
        expected=tuple(t['source_id'] for t in block)
        page_ids=list_page(w,page,n,need,expected)
        for index,target in enumerate(block):
            w.require_running()
            ordinal=int(target['ordinal']);identifier=target['source_id'];canonical=target['source_key']
            w._LOCATION=(n,index)
            if canonical!=key(r['account_key'],identifier):raise w.Stop('source_id_unconfirmed','blocked')
            if target['status']=='complete' and target['record_id']:continue
            if target['finance_status']=='pending' and target['error_code']=='finance_review_pending':continue
            for attempt in range(4):
                try:
                    if list_page(w,page,n,need,expected)!=page_ids:raise w.Stop('source_id_list_changed','blocked')
                    snapshot=w._page_snapshot(page)
                    w._guard_previous_name_keys(page,snapshot,index=index)
                    cells=w._row_cells(page,index)
                    row=w.patient_rows(page).nth(index)
                    p,personal,_=w._read_profile_tabs(page,index,cells,open_history=False,complete_menu=True,row=row)
                    check_panel(w,p,identifier)
                    profile=w._mobile_profile(personal,cells)
                    w._close_verified_profile(page,p,index,cells)
                    proof={'source_id':identifier,'page_ids':page_ids,'row_key':w.row_identity(cells)[0],
                           'row_hash':w._identity_hash([identifier,*snapshot[index]]),'canonical':canonical,'profile':profile}
                    check_row(w,page,index,proof)
                    if not profile:raise w.Stop('source_id_profile_unconfirmed','blocked')
                    bridge_ok(w,'source_id_observe',ordinal=ordinal,source_id=identifier,profile=profile,row_hash=proof['row_hash'])
                    # Re-read checkpoint state before retry: a completed native
                    # transaction may have survived a lost IPC response.
                    live=bridge_ok(w,'source_id_targets',page=n)['targets'][index]
                    if live['status']=='complete':
                        if not live['record_id']:raise w.Stop('source_id_mapping_missing','blocked')
                        break
                    revisit=live['status']=='incomplete'
                    w.checkpoint('checkpoint_begin',canonical,n,index,revisit)
                    while True:
                        quota=w.bridge('reserve',run_id=w.RUN,source_key=canonical)
                        if quota.get('ok'):break
                        if quota.get('stop'):raise w.Stop('operator_pause','paused')
                        if quota.get('limit'):raise w.Stop('total_limit','limit')
                        w.time.sleep(1)
                    check_row(w,page,index,proof)
                    print('Source ID import: ordinal=%d attempt=%d'%(ordinal,attempt+1),flush=True)
                    error=w.import_record(page,c,storage,n,index,cells,revisit,proof=proof,expected_page=snapshot)
                    if error and error!='finance_review_pending':raise w.Stop(error,'blocked')
                    print('Source ID result: ordinal=%d status=%s'%(ordinal,error or 'complete'),flush=True)
                    break
                except (w.ReadinessTimeout,BrowserTimeout) as exc:
                    if attempt==3:
                        if not record_timeout(exc):
                            if isinstance(exc,w.ReadinessTimeout):exc.retry_exhausted=True;raise
                            err=w.ReadinessTimeout('source_id_record',n,index);err.retry_exhausted=True;raise err from exc
                        stage=re.sub(r'[^a-z0-9_]','_',exc.stage.lower())[:60]
                        code='readiness_timeout_'+stage
                        detail=getattr(exc,'detail',None)
                        detail=dict(detail) if isinstance(detail,dict) else {}
                        detail.update({'stage':stage,'attempt':attempt+1})
                        bridge_ok(w,'source_id_hold',ordinal=ordinal,source_id=identifier,error_code=code,detail=detail)
                        print('Source ID review: ordinal=%d code=%s'%(ordinal,code),flush=True)
                        if not w._open_reception(page,c,allow_login_redirect=True):raise w.Stop('session_expired','blocked')
                        if list_page(w,page,n,need,expected)!=page_ids:raise w.Stop('source_id_list_changed','blocked')
                        break
                    print('Source ID retry in 5s: ordinal=%d'%ordinal,flush=True)
                    w.wait_to_retry()
                    if not w._open_reception(page,c,allow_login_redirect=True):raise w.Stop('session_expired','blocked')
                except w.Stop as exc:
                    if exc.code not in hold_codes:
                        if not w._can_retry_record(exc):raise
                        if attempt<3:
                            w.wait_to_retry()
                            if not w._open_reception(page,c,allow_login_redirect=True):raise w.Stop('session_expired','blocked')
                            continue
                    bridge_ok(w,'source_id_hold',ordinal=ordinal,source_id=identifier,error_code=exc.code,detail=exc.detail)
                    print('Source ID review: ordinal=%d code=%s'%(ordinal,exc.code),flush=True)
                    if not w._open_reception(page,c,allow_login_redirect=True):raise w.Stop('session_expired','blocked')
                    if list_page(w,page,n,need,expected)!=page_ids:raise w.Stop('source_id_list_changed','blocked')
                    break
    final=bridge_ok(w,'source_id_progress')['progress']
    if int(final['captured'])!=count or int(final['completed'])!=count:
        raise w.Stop('source_id_review_pending','blocked')
    raise w.Stop('source_id_target_complete','complete')

# Live mode: ordinal is only a durable admission serial, never a row number.
def live_list(w,page,n):
    w.require_running()
    w.turn_page(page,n)
    state=w.wait_rows(page)
    if state=='empty':raise w.Stop('end_of_list','complete')
    previous=None;since=0
    deadline=w.Readiness('source_id_live_page',n)
    def ready():
        nonlocal previous,since
        if w.page_number(page)!=n or not w._ready_rows(page,deadline=deadline):
            previous=None;return None
        ids=row_ids(w,page)
        if not 1<=len(ids)<=10:raise w.Stop('source_id_page_unconfirmed','blocked')
        if ids!=previous:
            previous=ids;since=w.time.monotonic();return None
        return ids if w.time.monotonic()-since>=.35 else None
    return deadline.until(ready)

# Source evidence failures affect a record, not the authenticated account.
# Do not invent appointment identity, document ownership or dates.
_LIVE_HOLD={'timeline_attachment_ownership_unconfirmed','timeline_attachment_date_unconfirmed',
            'timeline_position_unconfirmed','source_id_legacy_review','legacy_patient_name_key_review','timeline_attachment_ownership_unconfirmed','timeline_attachment_date_unconfirmed','source_id_national_conflict','source_id_ownership_conflict',
            'admission_form_review','appointment_items_reconciliation_review','appointment_mapping_review',
            'service_mapping_review','goods_mapping_review','practitioner_mapping_review',
            'gallery_scan_incomplete','documents_scan_incomplete',
            'source_id_profile_unconfirmed','profile_name_unconfirmed','profile_name_conflict','appointment_identity_conflict','appointment_status_unconfirmed','appointment_practitioner_unconfirmed','appointment_evidence_conflict','attachment_format_unconfirmed','attachment_date_unconfirmed'}
# These failures are local to one verified chart. Retry that chart four
# times, then hold it for review and let the other parallel workers continue.
# Storage, authentication, identity and browser-transport failures are
# deliberately excluded: they remain fail-closed.
_LOCAL_MEDIA_RETRY={
    'gallery_scan_incomplete','documents_scan_incomplete',
    'gallery_count_unavailable','gallery_count_invalid',
    'gallery_panel_not_found','gallery_panel_ambiguous','gallery_tab_missing',
    'documents_count_unavailable','documents_tab_missing',
}
# Transient, read-only UI/media faults: restart with a fresh source generation.
# Identity, source edits, access denial, ownership, file limits, reconciliation
# and permanent integrity failures are deliberately not in this set.
RECORD_RESTART_CODES=_LOCAL_MEDIA_RETRY|{
    'profile_photo_not_ready','profile_photo_download','profile_photo_ambiguous',
    'profile_panel_changed','profile_tab_ambiguous','content_not_ready','timeline_not_ready',
    'profile_sections_unconfirmed','record_file_close_unconfirmed','record_file_panel_missing',
    'record_menu_action_unconfirmed','nested_dialog_close_unconfirmed','record_file_close_ambiguous',
    'history_pagination_unconfirmed','section_access_unconfirmed','section_control_ambiguous',
    'record_menu_missing','record_menu_state_unconfirmed','profile_form_structure_unconfirmed',
    'timeline_form_field_unconfirmed','timeline_form_filter_unconfirmed','timeline_form_structure_unconfirmed',
    'subscription_notice_ambiguous','subscription_notice_backdrop_unconfirmed',
    'media_download_failed','media_http_error','media_empty_response','media_rate_limited',
    'media_not_visible','media_not_ready','media_not_found','media_link_expired','media_html_response',
    'media_xml_response','media_signature_mismatch','gallery_image_source_missing',
    'gallery_image_not_ready','gallery_original_unconfirmed','visit_image_source_missing',
    'document_source_missing','timeline_write_retry','reception_browser_error',
    'pagination_changed','pagination_mismatch','columns_changed',
}
def is_local_media_retry(exc):
    return getattr(exc,'status',None) in ('error','blocked') and getattr(exc,'code',None) in _LOCAL_MEDIA_RETRY

_LIST_MOVED={'source_id_list_changed','list_changed_resume_review'}
_TAB_REVIEW={'attachment_source_edits_unconfirmed','source_edit_state_unconfirmed',
             'recovery_popup_requires_review','recovery_popup_ambiguous',
             'timeline_form_popup_ambiguous','timeline_form_close_unconfirmed'}

def live_record(w,page,c,storage,r,n,ids,target):
    index=int(target['index']);identifier=target['source_id'];ordinal=int(target['ordinal'])
    canonical=key(r['account_key'],identifier)
    if canonical!=target['source_key'] or ids[index]!=identifier:
        raise w.Stop('source_id_unconfirmed','blocked')
    w._LOCATION=(n,index)
    if target['status']=='complete':
        if not target['record_id'] or not target['native_verified']:
            raise w.Stop('source_id_mapping_missing','blocked')
        if not target.get('media_complete',True):
            raise w.Stop('source_id_media_checkpoint_inconsistent','blocked')
        return
    if (target['finance_status']=='pending' and target['error_code']=='finance_review_pending'
            and target.get('media_complete',False)):
        return
    loc=dict(ordinal=ordinal,source_id=identifier,page=n,row=index)
    observed=False
    phase='list'
    def hold_for_tab_review(exc):
        # The target is already bound to the admitted immutable ID. Do not
        # navigate, close or dismiss a source tab with unconfirmed edits.
        bridge_ok(w,'source_id_hold',**loc,error_code=exc.code,detail=getattr(exc,'detail',None) or {'stage':getattr(exc,'stage','record_recovery')})
        exc.record_held=True
        print('Source ID review: ordinal=%d code=%s; tab preserved'%(ordinal,exc.code),flush=True)
    def recover():
        try:
            if not w._open_reception(page,c,allow_login_redirect=True):
                raise w.Stop('session_expired','blocked')
            if live_list(w,page,n)!=ids:raise w.Stop('source_id_list_changed','blocked')
        except w.ReadinessTimeout as exc:
            # Once a chart is bound, persist the failure before exiting.
            # If the list itself cannot be recovered, stop safely instead of
            # restarting the whole chart in a timer loop.
            if observed or phase=='record':
                bridge_ok(w,'source_id_hold',**loc,error_code='readiness_timeout_record_recovery')
            exc.retry_exhausted=True
            raise
        except w.Stop as exc:
            if exc.code in _TAB_REVIEW and (observed or phase=='record'):
                hold_for_tab_review(exc)
            raise
    def restart_attachment(exc,attempt):
        # A failed download is never counted or skipped. Bind the failure to
        # the admitted ID before requesting the next safe browser generation.
        detail=getattr(exc,'detail',None)
        reason=detail.get('reason') if isinstance(detail,dict) else None
        if not isinstance(reason,str) or not re.fullmatch(r'[a-z0-9_]{1,100}',reason):
            reason='local_retries_exhausted' if getattr(exc,'stage','')=='attachment_download_exhausted' else 'download_unconfirmed'
        bridge_ok(w,'source_id_hold',**loc,error_code='timeline_download_unconfirmed',
                  detail={'stage':'attachment_download','section':'coordinated_restart',
                          'reason':reason,'attempt':attempt+1})
        print('Source ID attachment recovery requested: ordinal=%d reason=%s'%(ordinal,reason),flush=True)
        raise w.Stop('attachment_download_restart','error')
    def restart_record(code,stage,attempt):
        bridge_ok(w,'source_id_hold',**loc,error_code=code,
                  detail={'stage':stage,'section':'coordinated_restart',
                          'reason':code,'attempt':attempt+1})
        print('Source ID record recovery requested: ordinal=%d code=%s'%(ordinal,code),flush=True)
        raise w.Stop('record_generation_restart','error')
    def handle_wait(exc,attempt):
        stage=getattr(exc,'stage','record_browser_wait' if phase=='record' else 'source_id_live_page')
        if not isinstance(exc,w.ReadinessTimeout):
            exc=w.ReadinessTimeout(stage,n,index)
        print('Source ID UI retry: ordinal=%d stage=%s attempt=%d'%(ordinal,stage,attempt+1),flush=True)
        if stage=='attachment_download_exhausted' and phase=='record':
            restart_attachment(exc,attempt)
        if stage=='history_tab' and phase=='record':
            # Do not consume a failing record or continue a potentially
            # stale browser generation. The durable ID and exact location
            # are checked by the bridge before the coordinator is notified.
            bridge_ok(w,'source_id_hold',**loc,error_code='readiness_timeout_history_tab',
                      detail={'stage':'history_tab','reason':'coordinated_restart','attempt':attempt+1})
            print('Source ID history tab recovery requested: ordinal=%d'%ordinal,flush=True)
            raise w.Stop('history_tab_restart','error')
        if phase=='record' and record_timeout(exc):
            code='readiness_timeout_'+re.sub(r'[^a-z0-9_]','_',stage.lower())[:60]
            restart_record(code,stage,attempt)
        if attempt==3 or getattr(exc,'local_retry_exhausted',False):
            if not record_timeout(exc):
                if observed or phase=='record':
                    bridge_ok(w,'source_id_hold',**loc,error_code='readiness_timeout_record_recovery')
                exc.retry_exhausted=True
                raise exc
            code='readiness_timeout_'+re.sub(r'[^a-z0-9_]','_',stage.lower())[:60]
            detail=getattr(exc,'detail',None)
            detail=dict(detail) if isinstance(detail,dict) else {}
            detail.update({'stage':stage,'attempt':attempt+1})
            bridge_ok(w,'source_id_hold',**loc,error_code=code,detail=detail)
            print('Source ID review: ordinal=%d code=%s'%(ordinal,code),flush=True)
            recover()
            return True
        w.wait_to_retry()
        recover()
        return False
    for attempt in range(4):
        phase='list'
        try:
            if w.page_number(page)!=n or not w._ready_rows(page) or row_ids(w,page)!=ids:
                if live_list(w,page,n)!=ids:raise w.Stop('source_id_list_changed','blocked')
            snapshot=w._page_snapshot(page);cells=w._row_cells(page,index)
            # Check the durable status before opening a profile at all.
            current=bridge_ok(w,'source_id_live_page',page=n,ids=list(ids))['targets']
            live=next((x for x in current if x['source_id']==identifier),None)
            if live is None:raise w.Stop('source_id_unconfirmed','blocked')
            if live['status']=='complete':
                if not live['record_id'] or not live['native_verified']:raise w.Stop('source_id_mapping_missing','blocked')
                return
            if (live['finance_status']=='pending' and live['error_code']=='finance_review_pending'
                    and live.get('media_complete',False)):
                return
            phase='record'
            w._guard_previous_name_keys(page,snapshot,index=index)
            revisit=live['status']=='incomplete'
            marker=w.uuid.uuid4().hex
            row=w.patient_rows(page).nth(index)
            row.evaluate("(row, marker) => row.setAttribute('data-masiha-verified-row', marker)",marker)
            bound=w.patient_rows(page).and_(page.locator(f'[data-masiha-verified-row="{marker}"]'))
            if bound.count()!=1 or row.and_(bound).count()!=1:raise w.Stop('source_id_list_changed','blocked')
            phase_start=w.time.monotonic()
            p,personal,_=w._read_profile_tabs(page,index,cells,open_history=False,complete_menu=True,row=bound)
            check_panel(w,p,identifier)
            profile=w._mobile_profile(personal,cells)
            proof={'source_id':identifier,'page_ids':ids,'row_key':w.row_identity(cells)[0],
                   'row_hash':w._identity_hash([identifier,*snapshot[index]]),'canonical':canonical,'profile':profile}
            check_row(w,page,index,proof)
            if not profile:raise w.Stop('source_id_profile_unconfirmed','blocked')
            bridge_ok(w,'source_id_observe',**loc,profile=profile,row_hash=proof['row_hash'])
            observed=True
            w.checkpoint('checkpoint_begin',canonical,n,index,revisit)
            while True:
                quota=w.bridge('reserve',run_id=w.RUN,source_key=canonical)
                if quota.get('ok'):break
                if quota.get('stop'):raise w.Stop('operator_pause','paused')
                if quota.get('limit'):raise w.Stop('total_limit','limit')
                w.time.sleep(1)
            check_row(w,page,index,proof)
            print('Source ID import: page=%d row=%d ordinal=%d attempt=%d'%(n,index+1,ordinal,attempt+1),flush=True)
            prepared=w.time.monotonic()
            error=w.import_record(page,c,storage,n,index,cells,revisit,proof=proof,expected_page=snapshot,prepared_profile=(p,personal,marker))
            print('Source ID timing: prepare=%.2fs extraction_save=%.2fs'%(prepared-phase_start,w.time.monotonic()-prepared),flush=True)
            if error and error!='finance_review_pending':raise w.Stop(error,'blocked')
            print('Source ID result: ordinal=%d status=%s'%(ordinal,error or 'complete'),flush=True)
            return
        except (w.ReadinessTimeout,BrowserTimeout) as exc:
            if handle_wait(exc,attempt):return
        except w.Stop as exc:
            if exc.code in _TAB_REVIEW:
                if phase=='record':hold_for_tab_review(exc)
                raise
            if exc.code in _LIST_MOVED:raise
            if (phase=='record' and exc.code=='timeline_download_unconfirmed'
                    and exc.status in ('error','blocked')):
                restart_attachment(exc,attempt)
            if phase=='record' and exc.status in ('error','blocked') and exc.code in RECORD_RESTART_CODES:
                restart_record(exc.code,phase,attempt)
            if is_local_media_retry(exc) and phase=='record':
                if attempt<3:
                    print('Source ID media retry: ordinal=%d code=%s attempt=%d'%(ordinal,exc.code,attempt+1),flush=True)
                    w.wait_to_retry()
                    recover()
                    continue
                detail=exc.detail if isinstance(exc.detail,dict) else {'stage':phase}
                detail=dict(detail,attempt=attempt+1)
                bridge_ok(w,'source_id_hold',**loc,error_code=exc.code,detail=detail)
                print('Source ID media review: ordinal=%d code=%s; other workers continue'%(ordinal,exc.code),flush=True)
                recover()
                return
            if exc.code not in _LIVE_HOLD:
                if not w._can_retry_record(exc):raise
                if attempt<3:
                    w.wait_to_retry();recover();continue
            bridge_ok(w,'source_id_hold',**loc,error_code=exc.code,detail=getattr(exc,'detail',None) or {'stage':getattr(exc,'stage',phase)})
            print('Source ID review: ordinal=%d code=%s'%(ordinal,exc.code),flush=True)
            recover();return
        except Exception as exc:
            # Browser waits outside Readiness (e.g. locator.count/evaluate)
            # are covered too. Never reinterpret parser, DB, identity,
            # unknown browser or transport failures as successful extraction.
            if w.browser_fault_kind(exc)!='ui_wait':raise
            if handle_wait(exc,attempt):return

def run(w,page,c,storage,r):
    state=bridge_ok(w,'source_id_live_init')
    count=int(state['count'])
    if count<0 or count!=int(r['total_limit']):raise w.Stop('source_id_target_count','blocked')
    # Zero is unlimited. Never declare success simply because a numeric bound
    # was reached; unlimited mode needs a verified end and a complete target set.
    attempted=set()
    limit_pages=(count+9)//10+max(3,(count+99)//100) if count else 100000
    def done(stats,end=False):
        captured=int(stats['captured']); completed=int(stats['completed'])
        return (count>0 and completed==count) or (end and captured==completed and int(stats['held'])==0 and int(stats['pending'])==0)
    for scan in range(2):
        before=bridge_ok(w,'source_id_live_progress')['progress']
        if done(before):raise w.Stop('source_id_target_complete','complete')
        end=False; moving=False
        for n in range(1,limit_pages+1):
            w.require_running()
            try:ids=live_list(w,page,n)
            except w.Stop as exc:
                if exc.code=='end_of_list':end=True;break
                raise
            for revision in range(4):
                result=bridge_ok(w,'source_id_live_page',page=n,ids=list(ids))
                print('Source ID live page: page=%d visible=%d admitted=%d'%(n,len(ids),int(result['captured'])),flush=True)
                try:
                    for target in result['targets']:
                        identifier=target['source_id']
                        if identifier in attempted:continue
                        live_record(w,page,c,storage,r,n,ids,target)
                        attempted.add(identifier)
                    current=live_list(w,page,n)
                    if current!=ids:
                        ids=current;continue
                    break
                except w.Stop as exc:
                    if exc.code not in _LIST_MOVED:raise
                    print('Source ID list moved: page=%d reconcile=%d'%(n,revision+1),flush=True)
                    if not w._open_reception(page,c,allow_login_redirect=True):raise w.Stop('session_expired','blocked')
                    ids=live_list(w,page,n)
            else:
                moving=True
                print('Source ID page still moving: page=%d; revisit in second pass'%n,flush=True)
            stats=bridge_ok(w,'source_id_live_progress')['progress']
            if done(stats):raise w.Stop('source_id_target_complete','complete')
            if count and int(stats['captured'])==count and len(attempted)>=count:
                raise w.Stop('source_id_review_pending','blocked')
        after=bridge_ok(w,'source_id_live_progress')['progress']
        if scan==1 and end and not moving and done(after,True):
            raise w.Stop('source_id_target_complete','complete')
        if count and int(after['captured'])==count and len(attempted)>=count:break
    final=bridge_ok(w,'source_id_live_progress')['progress']
    if done(final):raise w.Stop('source_id_target_complete','complete')
    raise w.Stop('source_id_review_pending','blocked')
