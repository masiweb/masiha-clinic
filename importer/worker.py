#!/usr/bin/env python3
"""User-operated server importer. Not an agent browser-control interface.
Read-only selectors observed in the clinic UI; no hidden APIs, stealth or CAPTCHA bypass.
Never log credentials, page text, URLs with session state, or patient data.
"""
import json,sys,subprocess,time,os,fcntl,re,pathlib,shutil,signal,hashlib,uuid,base64,binascii
from weakref import WeakKeyDictionary
from urllib.parse import unquote,urlparse,urlsplit,urljoin
from parser import extract_profile,latin,record_from_dom,row_identity,source_text,identity_text,mobile_candidates,ordered_mobiles,normalize_form_name,normalize_form_answer,clean
from media import MediaError,media_identity_hash,media_source_key,normalize_jalali_date,normalized_media_url,sniff_image_mime,image_extension,media_response_error
from login_mode import password_form, PasswordModeError
BASE=pathlib.Path(__file__).resolve().parent
class Stop(Exception):
 def __init__(self,code,status='error',detail=None):self.code=code;self.status=status;self.detail=detail

def bridge(op,**kw):
 try:
  p=subprocess.run(['php',str(BASE/'bridge.php')],input=json.dumps({'op':op,**kw}),text=True,capture_output=True,timeout=30)
 except subprocess.TimeoutExpired as exc:
  raise Stop('timeline_write_retry' if op=='timeline_save' else 'local_storage_error') from exc
 if p.returncode:raise Stop('local_storage_error')
 return json.loads(p.stdout)

def boghrat_host(url):
 try:
  origin=urlparse(url)
  if origin.scheme=='https' and origin.port in (None,443) and not (origin.username or origin.password):
   return origin.hostname
 except ValueError:
  pass
 return None

def _dismiss_subscription_notice(page):
 # Only the observed expiry notice, on the verified reception origin.
 # Click the visible backdrop itself, never the renewal button or underlying UI.
 if not _reception_route(page):return False
 notice=page.locator('div[role="button"]:visible').filter(has=page.locator('.mainEvent .timesUpDscr:visible').filter(has_text=re.compile(r'مدت\s*اعتبار\s*پنل\s*شما')))
 if not notice.count():return False
 if notice.count()!=1:raise Stop('subscription_notice_ambiguous','blocked')
 point=notice.evaluate(r"""root=>{
  const cards=[...root.querySelectorAll(':scope > .mainEvent')].filter(e=>e.getClientRects().length);
  if(cards.length!==1||getComputedStyle(root).position!=='fixed')return null;
  const r=root.getBoundingClientRect();
  if(r.width<innerWidth*.9||r.height<innerHeight*.9)return null;
  for(const [x,y] of [[12,12],[innerWidth-12,12],[12,innerHeight-12],[innerWidth-12,innerHeight-12],[24,innerHeight/2]]){
   if(document.elementFromPoint(x,y)===root)return {x,y};
  }
  return null;
 }""",timeout=2000)
 if point is None:raise Stop('subscription_notice_backdrop_unconfirmed','blocked')
 # Playwright's click checks the same backdrop hit target again before clicking.
 notice.click(position={'x':point['x'],'y':point['y']},timeout=2000)
 notice.wait_for(state='hidden',timeout=3000)
 print('Boghrat: subscription expiry notice dismissed',flush=True)
 return True

def visible_block(page,signing_in=False,allow_default_otp=False):
 host=boghrat_host(page.url)
 text=page.locator('body').all_inner_texts()
 text=text[0] if text else ''
 if any(v in text.lower() for v in ['verify you are human','checking your browser','unusual traffic','automated requests','access denied','تأیید کنید ربات نیستید','تایید کنید ربات نیستید','دسترسی شما مسدود']):raise Stop('human_verification','blocked')
 otp=page.locator('ng-otp-input:visible,input[autocomplete="one-time-code"]:visible').count()
 if otp and not (allow_default_otp and host=='account.boghrat.com' and page.get_by_role('button',name='ورود با رمز عبور',exact=True).is_visible()):
  raise Stop('verification_required','blocked')
 if not signing_in and (host=='account.boghrat.com' or
    (host=='app.boghrat.com' and (re.match(r'^/(auth|login|sign-in)(/|$)',urlparse(page.url).path) or
     page.locator('input[type="password"]:visible').count()))):
  raise Stop('session_expired','blocked')
 _dismiss_subscription_notice(page)
 return text

READINESS_SECONDS=10
HISTORY_TAB_READINESS_SECONDS=30
PERSONAL_TAB_READINESS_SECONDS=15
RECEPTION_READINESS_SECONDS=45
PAGINATION_READINESS_SECONDS=30
_BUSY='md-progress-linear,md-progress-circular,[role="progressbar"],[aria-busy="true"],.loading,.spinner,.skeleton,[data-loading="true"]'
_PLACEHOLDER=re.compile(r'\{\{|در حال بارگذاری|لطفا[ً]? صبر کنید|\bloading(?:\b|…) |^\s*(?:loading[. …]*|[. …-]+)\s*$',re.I|re.M)
_LOCATION=(1,0)


# Fixed reason codes only. Never print raw browser messages, URLs,
# locators, patient data or browser call logs.
def browser_fault_kind(exc):
 from playwright.sync_api import Error as BrowserError, TimeoutError as BrowserTimeout
 if isinstance(exc,Stop):
  if exc.code=='browser_transport_retry':return 'transport'
  if exc.code=='reception_tab_closed':return 'target_closed'
  if exc.code=='readiness_timeout':return 'ui_wait'
  return 'not_browser'
 if isinstance(exc,BrowserTimeout):return 'ui_wait'
 tb=exc.__traceback__
 from_playwright=isinstance(exc,BrowserError)
 while tb:
  if tb.tb_frame.f_globals.get('__name__','').startswith('playwright.'):
   from_playwright=True
  tb=tb.tb_next
 if not from_playwright:return 'not_browser'
 detail=str(exc).partition('\n')[0]
 if any(x in detail for x in ('Cannot find object to','Unknown new child','Connection closed while reading from the driver','Playwright connection closed','Object has been collected','Connection closed','Session closed')):
  return 'transport'
 if any(x in detail for x in ('Target page, context or browser has been closed','Target closed')):
  return 'target_closed'
 if any(x in detail for x in ('Execution context was destroyed','Cannot find context with specified id','Frame was detached','Element is not attached to the DOM','is interrupted by another navigation','Timeout')):
  return 'ui_wait'
 return 'unknown_browser'

class ReadinessTimeout(Stop):
 def __init__(self,stage,number=None,index=None):
  super().__init__('readiness_timeout','blocked')
  self.stage=stage
  self.number=_LOCATION[0] if number is None else number
  self.index=_LOCATION[1] if index is None else index


class Readiness:
 def __init__(self,stage,number=None,index=None):
  self.error=ReadinessTimeout(stage,number,index)
  self.name_error=None
  seconds={'personal_tab':PERSONAL_TAB_READINESS_SECONDS,'history_tab':HISTORY_TAB_READINESS_SECONDS,'reception_page':RECEPTION_READINESS_SECONDS,
           'patient_list_pagination':PAGINATION_READINESS_SECONDS,'patient_list':PAGINATION_READINESS_SECONDS,
           'source_id_live_page':PAGINATION_READINESS_SECONDS,'timeline':PAGINATION_READINESS_SECONDS}.get(stage,READINESS_SECONDS)
  self.end=time.monotonic()+seconds

 def remaining(self):
  remaining=self.end-time.monotonic()
  if remaining<=0:raise self.name_error or self.error
  return remaining

 def call(self,action,*args,**kwargs):
  from playwright.sync_api import TimeoutError as BrowserTimeout
  try:
   value=action(*args,timeout=max(1,int(self.remaining()*1000)),**kwargs)
  except Exception as exc:
   self.browser_failure(exc)
  self.remaining()
  return value

 def browser_failure(self,exc):
  if isinstance(exc,Stop):raise exc
  kind=browser_fault_kind(exc)
  if kind=='ui_wait':
   print('Browser UI retry: stage='+self.error.stage,flush=True)
   raise self.error from exc
  if kind=='transport':
   print('Browser channel retry: stage='+self.error.stage,flush=True)
   raise Stop('browser_transport_retry','error') from exc
  if kind=='target_closed':raise Stop('reception_tab_closed','blocked') from exc
  raise exc

 def until(self,probe):
  while True:
   self.remaining()
   try:value=probe()
   except Exception as exc:self.browser_failure(exc)
   remaining=self.remaining()
   if value:return value
   time.sleep(min(.05,remaining))


def _busy(root):
 return (root.and_(root.page.locator(f':is({_BUSY}):visible')).count()
         or root.locator(f':is({_BUSY}):visible').count())


def _ready_text(root,deadline,min_chars=12,previous=None,accept=None):
 if root.count()!=1 or not root.is_visible() or _busy(root):return None
 current=deadline.call(root.inner_text)
 if _PLACEHOLDER.search(current) or current==previous:return None
 if accept is not None:return current if accept(current) else None
 return current if _EMPTY_SECTION.fullmatch(current.strip()) or len(current.strip())>=min_chars else None


def stable_text(loc,min_chars=12,previous=None,*,deadline=None,accept=None):
 deadline=deadline or Readiness('section_content')
 return deadline.until(lambda:_ready_text(loc,deadline,min_chars,previous,accept))


def panel(page,deadline=None):
 deadline=deadline or Readiness('profile_popup')
 result=page.locator('.mt-panel:visible').filter(has=page.get_by_role('button',name='person اطلاعات شخصی',exact=True))
 deadline.call(result.first.wait_for,state='visible')
 if result.count()!=1:raise Stop('profile_panel_changed')
 return result


def _profile_tab(p,label,icon,*,accept=None,deadline=None):
 deadline=deadline or Readiness('history_tab' if icon=='history' else 'personal_tab')
 exact=p.get_by_role('button',name=re.compile(r'^\s*(?:'+re.escape(icon)+r'\s*)?'+r'\s+'.join(map(re.escape,label.split()))+r'\s*$'))
 tab=exact.first
 deadline.call(tab.wait_for,state='visible')
 if exact.count()!=1:raise Stop('profile_tab_ambiguous')
 active=(any(deadline.call(tab.get_attribute,attr)=='true' for attr in ('aria-selected','aria-pressed'))
         or deadline.call(tab.evaluate, "e=>!!e.closest('.tabBtnCont.selected,[aria-selected=\"true\"],[aria-pressed=\"true\"]')") )
 before=deadline.call(p.inner_text)
 if not active:deadline.call(tab.click)
 if accept is None:
  accept=_history_ready if icon=='history' else lambda _:bool(_section_content(p,exclude_controls=True))
 return stable_text(p,previous=before if not active and icon=='history' else None,deadline=deadline,accept=accept)


def _history_ready(text):
 from parser import extract_history_summary
 if any(_EMPTY_SECTION.fullmatch(line.strip()) for line in text.splitlines()):return True
 parsed=extract_history_summary(text,verified_only=True)
 return bool(parsed['events'] or parsed['financial_lines'])


_ZERO_FINANCE_FIELDS={'service_revenue_toman','goods_revenue_toman','payments_toman',
                      'refunds_toman','discounts_toman','difference_toman'}

def _history_verified_empty(text):
 from parser import extract_history_summary
 parsed=extract_history_summary(text,verified_only=True)
 if parsed['events'] or parsed['transactions']:return False
 summary=parsed['financial_summary']
 if summary and all(summary.get(k)==0 for k in _ZERO_FINANCE_FIELDS) and all(v==0 for v in summary.values()):
  return True
 return not any(summary.values()) and any(_EMPTY_SECTION.fullmatch(line.strip()) for line in text.splitlines())

def _history_filter_text(root,box,before,deadline):
 # A checked filter can leave an explicitly empty/zero ledger unchanged.
 # Missing amounts are NOT treated as zero. Never accept a busy placeholder.
 last=None;since=0
 def ready():
  nonlocal last,since
  visible_block(root.page)
  text=_ready_text(root,deadline,min_chars=1,accept=_history_ready)
  checked=box.count()==1 and deadline.call(box.get_attribute,'aria-checked')=='true'
  if not checked or text is None:
   last=None;return None
  empty=(not root.locator('li[role="button"].active:visible').count() and _history_verified_empty(text))
  if text==before and not empty:
   last=None;return None
  if text!=last:
   last=text;since=time.monotonic();return None
  return text if time.monotonic()-since>=.35 else None
 return deadline.until(ready)

def _section_links(root):
 return root.locator('a[href]').evaluate_all('(es)=>es.filter(e=>e.getClientRects().length).map(e=>({url:e.href,text:e.innerText}))')


def _section_content(root,exclude_controls=False):
 return root.evaluate("""(el,exclude)=>{
  const tree=document.createTreeWalker(el,NodeFilter.SHOW_TEXT),parts=[];
  while(tree.nextNode()){
   const node=tree.currentNode,p=node.parentElement;
   if(p.getClientRects().length&&getComputedStyle(p).visibility==='visible'&&
     !p.closest('li[role="button"],script,style')&&
     (!exclude||!p.closest('button,[role="tab"],md-tab-item')))parts.push(node.textContent.trim());
  }
  return parts.filter(Boolean).join(' ');
 }""",exclude_controls)


def _section_step(root,direction,stage,accept):
 paginator=root.locator('li[role="button"].active:visible')
 if not paginator.count():return False
 arrow='keyboard_arrow_left' if direction>0 else 'keyboard_arrow_right'
 control=root.locator('li[role="button"]:visible').filter(has_text=arrow)
 if paginator.count()!=1 or control.count()!=1:raise Stop('history_pagination_unconfirmed')
 require_running()
 deadline=Readiness(stage+'_pagination')
 if 'disable' in (deadline.call(control.get_attribute,'class') or '') or deadline.call(control.get_attribute,'aria-disabled')=='true':return False
 previous=_section_content(root,exclude_controls=True)
 label=deadline.call(paginator.inner_text)
 deadline.call(control.click)
 def ready():
  return (paginator.count()==1 and deadline.call(paginator.inner_text)!=label
          and _section_content(root,exclude_controls=True)!=previous
          and _ready_text(root,deadline,min_chars=1,accept=accept))
 return deadline.until(ready)


def _typed_history_text(root, rendered):
 # Only visible DOM card boundaries establish type. A payment with a time
 # or code is still independent unless the source explicitly supplies a code.
 cards=root.evaluate(r"""root=>{
  const selector='.ehr-appointment-block,.ehr-payment-block,[data-card-type="appointment"],[data-card-type="payment"],[data-card-type="sale"]';
  return [...root.querySelectorAll(selector)].filter(e=>e.checkVisibility({visibilityProperty:true}) &&
    !e.parentElement.closest(selector)).map(e=>[
      e.matches('[data-card-type="sale"]')?'sale':e.matches('.ehr-payment-block,[data-card-type="payment"]')?'payment':'appointment',e.innerText.trim()]);
 }""")
 if not cards:return rendered
 result=['[[masiha:history_page]]']
 position=0
 for kind,body in cards:
  index=rendered.find(body,position) if body else -1
  if index<0:raise Stop('history_pagination_unconfirmed')
  result.extend((rendered[position:index],f'[[masiha:{kind}]]',body,'[[masiha:card_end]]'))
  position=index+len(body)
 return '\n'.join((*result,rendered[position:]))


def _clinical_diagnostic(reason,stage,card_type,**counts):
 # Only callers using fixed categories and numeric counts may emit this.
 print(json.dumps(dict(reason=reason,stage=stage,card_type=card_type,page=_LOCATION[0],
                       row=_LOCATION[1]+1,**counts),sort_keys=True),flush=True)


def _history_pages(root,min_chars=12,on_page=None,*,first=None,stage='history',accept=None,transform=None):
 pages=[];links=[];seen=set()
 while True:
  previous=_section_step(root,-1,stage,accept)
  if not previous:break
  first=previous
 current=first if first is not None else stable_text(root,min_chars=min_chars,deadline=Readiness(stage+'_content'),accept=accept)
 while True:
  content=_section_content(root)
  if content in seen:raise Stop('history_pagination_unconfirmed')
  seen.add(content)
  pages.append(transform(root,current) if transform else current)
  if on_page:on_page(root,len(pages))
  links.extend(_section_links(root))
  current=_section_step(root,1,stage,accept)
  if not current:return pages,links


def _profile_identity(cells):
 # Ignore displayed row number; preserve all identifying columns.
 if len(cells)!=6:raise Stop('columns_changed')
 return tuple(re.sub(r'\s+',' ',str(x)).strip() for x in cells[1:5])

# Read visible name text without treating adjacent tag chips as name characters.
# Preserve inline runs and explicit line breaks so comparison can normalize
# display spacing independently of the reception key and stored name.
_NAME_DOM_JS = r"""
 const visible=e=>!e.closest('[hidden],[aria-hidden="true"]') &&
   e.checkVisibility({visibilityProperty:true,opacityProperty:true});
 const nameText=e=>{
  if(!visible(e))return '';
  // Retain Chromium's original rendered whitespace where no additional
  // exclusions are required. Existing reception snapshots use that text.
  if(!e.querySelector('.hashtags,[aria-hidden="true"]') &&
     ![...e.querySelectorAll('*')].some(child=>getComputedStyle(child).opacity==='0'))
   return e.innerText.trim();
  const read=node=>{
   if(node.nodeType===Node.TEXT_NODE)return node.textContent;
   if(node.nodeType!==Node.ELEMENT_NODE || node.matches('.hashtags,script,style') || !visible(node))return '';
   if(node.tagName==='BR')return '\n';
   const text=[...node.childNodes].map(read).join('');
   return /^(block|flex|grid|list-item)$/.test(getComputedStyle(node).display) ? '\n'+text+'\n' : text;
  };
  return read(e).trim();
 };
"""

_PROFILE_HEADER_JS = r"""panel=>{
""" + _NAME_DOM_JS + r"""
 const layouts=[...panel.querySelectorAll('.gray')].filter(e=>
   e.querySelector(':scope > .infoBox, :scope > b.darkMustard'));
 if(!layouts.length)return {status:'legacy'};
 const active=layouts.filter(visible);
 if(!active.length)return {status:'hidden'};
 if(active.length!==1)return {status:'ambiguous'};
 const headers=[...active[0].querySelectorAll(':scope > b.darkMustard')];
 if(!headers.length)return {status:'missing'};
 if(headers.length!==1)return {status:'ambiguous'};
 if(!visible(headers[0]))return {status:'hidden'};
 const name=nameText(headers[0]);
 return name ? {status:'present',name} : {status:'empty'};
}"""

_PROFILE_HONORIFIC=re.compile(r'^(?:آقای|خانم|آقا) ')

def _profile_name_matches(profile,row):
 def comparable(value):
  # Half-spaces are equivalent to display spaces only in this comparison.
  value=identity_text(source_text(value).replace('‌',' '))
  return ' '.join(clean(value).split()).casefold()
 candidate=comparable(profile)
 expected=comparable(row)
 return bool(candidate and expected and (candidate==expected or
             _PROFILE_HONORIFIC.sub('',candidate,count=1)==expected))

def _name_failure(code,stage,reason):
 error=Stop(code,'blocked',{'stage':stage,'reason':reason})
 error.stage=stage
 return error

def _profile_header(panel):
 return panel.evaluate(_PROFILE_HEADER_JS)

def _verify_profile_header(header,row_name):
 state=header['status']
 if state=='legacy':return
 if state!='present' or _PLACEHOLDER.search(header.get('name','')):
  raise _name_failure('profile_name_unconfirmed','personal_tab',
                      state if state!='present' else 'placeholder')
 if not _profile_name_matches(header['name'],row_name):
  raise _name_failure('profile_name_conflict','personal_tab','row_profile_disagreement')

def _personal_tab_diagnostic(p,row_name):
 detail={'stage':'personal_tab','reason':'diagnostic_unavailable'}
 try:
  if p.count()!=1:return {'stage':'personal_tab','reason':'profile_panel_missing','panel_count':p.count()}
  detail['panel_visible']=bool(p.is_visible())
  tab=p.get_by_role('button',name=re.compile(r'^\s*(?:person\s*)?اطلاعات\s*شخصی\s*$'))
  detail['tab_count']=tab.count()
  if detail['tab_count']==1:
   detail['tab_active']=bool(tab.first.evaluate("e=>!!e.closest('.tabBtnCont.selected,[aria-selected=\"true\"],[aria-pressed=\"true\"]')") )
  header=_profile_header(p)
  detail['header_status']=header.get('status','unknown')
  detail['header_matches']=(_profile_name_matches(header.get('name',''),row_name) if header.get('status')=='present' else None)
  text=p.inner_text()
  detail['busy']=bool(_busy(p))
  detail['placeholder']=bool(_PLACEHOLDER.search(text))
  detail['section_chars']=len(_section_content(p,exclude_controls=True))
  if detail['tab_count']!=1:detail['reason']='tab_not_found'
  elif detail['busy']:detail['reason']='busy'
  elif detail['placeholder']:detail['reason']='placeholder'
  elif detail['header_status'] not in ('present','legacy'):detail['reason']='header_'+str(detail['header_status'])
  elif detail['header_matches'] is False:detail['reason']='header_name_mismatch'
  elif detail['section_chars']==0:detail['reason']='section_empty'
  else:detail['reason']='content_not_stable'
 except Exception:
  pass
 return detail


def _read_profile_tabs(page,index,cells,open_history=True,complete_menu=False,row=None):
 identity=_profile_identity(cells)
 if _profile_identity(_row_cells(page,index))!=identity:raise Stop('list_changed_resume_review')
 if row is None:row=patient_rows(page).nth(index)
 if complete_menu:
  _patient_menu_action(page,row,r'(?:مشاهده )?اطلاعات کامل(?: بیمار| مراجع(?:ه[\s‌]*کننده)?)?|اطلاعات کامل پرونده بیمار')
 popup=Readiness('profile_popup')
 if not complete_menu:popup.call(row.locator('button[aria-label="info"]').click)
 p=panel(page,popup)
 _,row_name,national,mobile=row_identity(cells)
 deadline=Readiness('personal_tab')
 last=None
 since=0
 def personal_ready(text):
  nonlocal last,since
  header=_profile_header(p)
  if header['status']!='legacy':
   try:_verify_profile_header(header,row_name)
   except Stop as exc:
    deadline.name_error=exc
    last=None
    return False
   deadline.name_error=None
   content=_section_content(p,exclude_controls=True)
   current=(header['name'],content)
   if current!=last:
    last=current;since=time.monotonic()
    return False
   if time.monotonic()-since<.35:return False
  else:
   deadline.name_error=None
   last=None
  content=_section_content(p,exclude_controls=True)
  profile=extract_profile(text)
  return bool((complete_menu and (profile['national_id'] or profile['mobile'])) or content)
 try:
  personal=_profile_tab(p,'اطلاعات شخصی','person',accept=personal_ready,deadline=deadline)
 except ReadinessTimeout as exc:
  # The generic placeholder gate can prevent the acceptance probe from
  # running at all. Once the personal tab was opened, diagnose its header.
  if p.count()==1 and p.is_visible():
   _verify_profile_header(_profile_header(p),row_name)
  exc.detail=_personal_tab_diagnostic(p,row_name)
  print('Personal tab readiness diagnostic: '+json.dumps(exc.detail,ensure_ascii=False,sort_keys=True),flush=True)
  raise
 if 'اطلاعات شخصی' not in personal:raise Stop('content_not_ready')
 profile=extract_profile(personal)
 if not complete_menu and ((national and profile['national_id'] and national!=profile['national_id']) or
     (not national and mobile and profile['mobile'] and mobile!=profile['mobile'])):
  raise Stop('profile_identity_mismatch','blocked' if complete_menu else 'error')
 links=p.locator('a[href]').evaluate_all('(es)=>es.filter(e=>e.getClientRects().length).map(e=>({url:e.href,text:e.innerText}))')
 if open_history:_profile_tab(p,'سوابق ویزیت و پرداخت','history')
 visible_block(page)
 return p,personal,links

def patient_rows(page):
 return page.locator('tr:visible').filter(has=page.locator('button[aria-label="more_vert"],button[aria-label="info"]'))

PATIENT_CELLS_JS = r"""rows=>{
""" + _NAME_DOM_JS + r"""
 return rows.map(row=>{
  const cells=[...row.querySelectorAll(':scope > td')];
  const values=cells.map(cell=>cell.innerText.trim());
  if(cells.length!==6)return values;
  const cell=cells[1];
  const names=[...cell.querySelectorAll('.patient-name')];
  if(names.length){
   values[1]=names.length===1 && !names[0].closest('.hashtags') ? nameText(names[0]) : '';
  }else if(cell.querySelector('.hashtags')){
   // An unscoped name beside separate chips is safe only when the cell
   // has one text group or one visible element supplying the name.
   const elements=[...cell.children].filter(e=>!e.matches('.hashtags,br') && visible(e));
   const directText=[...cell.childNodes].some(n=>n.nodeType===Node.TEXT_NODE && n.textContent.trim());
   values[1]=elements.length>1 || (elements.length && directText) ? '' : nameText(cell);
  }else{
   values[1]=nameText(cell);
  }
  return values;
 });
}"""

def _require_row_name(name):
 if not identity_text(name).strip() or _PLACEHOLDER.search(name):
  raise _name_failure('reception_row_name_unconfirmed','patient_list',
                      'placeholder' if name else 'missing_hidden_or_ambiguous')


def signature(page):
 rows=patient_rows(page).evaluate_all(PATIENT_CELLS_JS)
 if any(len(row)!=6 for row in rows):raise Stop('columns_changed','blocked')
 for row in rows:_require_row_name(row[1])
 return json.dumps([row[:5] for row in rows],ensure_ascii=False)

def _ready_rows(page,previous=None,*,deadline=None):
 if deadline:deadline.name_error=None
 visible_block(page)
 body=page.locator('body')
 if body.count()!=1 or _busy(body):return False
 try:rows=json.loads(signature(page))
 except Stop as exc:
  if deadline is None or exc.code!='reception_row_name_unconfirmed':raise
  deadline.name_error=exc
  return False
 if not rows:
  # Confirm an explicit empty table message, never infer emptiness from missing rows.
  empty=page.locator('tr:visible, [role="status"]:visible').all_inner_texts()
  return 'empty' if any(_EMPTY_SECTION.fullmatch(text.strip()) for text in empty) else False
 try:page_number(page)
 except Stop:return False
 return (rows!=previous and all(len(row)==5 and row[1] and any(row[2:]) and
         not _PLACEHOLDER.search(' '.join(row)) for row in rows))


def wait_rows(page,previous=None,*,deadline=None):
 deadline=deadline or Readiness('patient_list')
 if isinstance(previous,str):previous=json.loads(previous)
 return deadline.until(lambda:_ready_rows(page,previous,deadline=deadline))


def page_number(page):
 n=page.locator('li[role="button"].active:visible').all_inner_texts()
 if len(n)!=1:raise Stop('pagination_changed')
 try:return int(n[0].translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789')))
 except ValueError:raise Stop('pagination_changed')


def turn_page(page,wanted):
 # Only visible pagination controls are used; no guessed endpoint or id enumeration.
 try:current=page_number(page)
 except Stop:
  if _ready_rows(page)=='empty':raise Stop('end_of_list','complete')
  raise
 while current!=wanted:
  direction=1 if wanted>current else -1
  require_running()
  deadline=Readiness('patient_list_pagination',wanted)
  previous=json.loads(signature(page))
  marker=uuid.uuid4().hex
  def mark_previous():
   patient_rows(page).evaluate_all(
    "(rows, marker) => rows.forEach(row => row.setAttribute('data-masiha-list-page', marker))",marker)
  digits=''.join('['+d+'۰۱۲۳۴۵۶۷۸۹'[int(d)]+'٠١٢٣٤٥٦٧٨٩'[int(d)]+']' for d in str(wanted))
  visible=page.locator('li[role="button"]:visible').filter(has_text=re.compile(r'^\s*'+digits+r'\s*$'))
  direct=None
  if visible.count()==1:move=visible
  else:
   # The visible ellipsis is the source's native direct-page control.
   # Scope to the active paginator, never guess an endpoint or mutate Angular.
   pager=page.locator('li[role="button"].active:visible').locator('..')
   side='left' if direction>0 else 'right'
   ellipsis=pager.locator(f"span.pg-hellip[ng-click=\"directGo('{side}')\"]:visible")
   if ellipsis.count()>1:raise Stop('pagination_mismatch')
   if ellipsis.count()==1:
    direct=ellipsis
    move=ellipsis
   else:
    arrow='keyboard_arrow_left' if direction>0 else 'keyboard_arrow_right'
    nxt=page.locator('li[role="button"]:visible').filter(has_text=arrow)
    if nxt.count()!=1 or 'disable' in (deadline.call(nxt.get_attribute,'class') or ''):
     if direction>0 and nxt.count()==1:raise Stop('end_of_list','complete')
     raise Stop('pagination_mismatch')
    deadline.error.number=current+direction
    move=nxt

  def ready():
   visible_block(page)
   try:new=page_number(page)
   except Stop:return False
   if new!=deadline.error.number:return False
   unchanged=page.locator(f'[data-masiha-list-page="{marker}"]:visible').count()
   return new if _ready_rows(page,previous if unchanged else None,deadline=deadline) is True else False
  mark_previous()
  try:
   visible_block(page)
   deadline.call(move.click)
   if direct is not None:
    side_name='Right' if side=='right' else 'Left'
    field=pager.locator(f'li[ng-if="ctrl.more{side_name}"] input.pg-directGo[ng-show="ctrl.{side}Direct"][ng-enter="set(ctrl.directGo)"][aria-hidden="false"]:visible')
    deadline.call(field.wait_for,state='visible')
    if field.count()!=1:raise Stop('pagination_mismatch')
    low=deadline.call(field.get_attribute,'min') or ''
    high=deadline.call(field.get_attribute,'max') or ''
    if not low.isdecimal() or not high.isdecimal() or int(low)!=1 or int(high)<current:
     raise Stop('pagination_mismatch')
    if wanted>int(high):
     # The UI declares the last valid page. Close the input without submitting.
     deadline.call(field.press,'Tab')
     raise Stop('end_of_list','complete')
    if wanted<int(low):raise Stop('pagination_mismatch')
    deadline.call(field.fill,str(wanted))
    deadline.call(field.press,'Enter')
    print(f'Pagination direct jump: {current} -> {wanted}',flush=True)
   current=deadline.until(ready)
   # Angular may retain an input until it loses focus. Blur only the
   # paginator input, never another control or the selected patient row.
   if direct is not None:
    focused=page.locator('input.pg-directGo:focus')
    if focused.count()==1:deadline.call(focused.press,'Tab')
  finally:
   page.locator(f'[data-masiha-list-page="{marker}"]').evaluate_all(
    "rows => rows.forEach(row => row.removeAttribute('data-masiha-list-page'))")


def _row_cells(page,index):
 rows=patient_rows(page)
 if not 0<=index<rows.count():raise Stop('list_changed_resume_review')
 found=rows.nth(index).evaluate_all(PATIENT_CELLS_JS)
 if len(found)!=1:raise Stop('list_changed_resume_review','blocked')
 cells=found[0]
 if len(cells)!=6:raise Stop('columns_changed','blocked')
 _require_row_name(cells[1])
 return cells


def _manual_profile_running(profile):
 # Reuse only the same user's known local manual Chromium instance and exact account profile.
 expected=('--user-data-dir='+str(profile)).encode()
 for proc in pathlib.Path('/proc').iterdir():
  if not proc.name.isdigit():continue
  try:
   if proc.stat().st_uid!=os.getuid():continue
   args=(proc/'cmdline').read_bytes().split(b'\0')
   if expected in args and b'--remote-debugging-address=127.0.0.1' in args and b'--remote-debugging-port=9222' in args and not any(a.startswith(b'--type=') for a in args):
    return True
  except OSError:continue
 return False

def sign_in(page,c,reuse_session=False,*,reception_deadline=None):
 on_account = reuse_session and boghrat_host(page.url)=='account.boghrat.com'
 if reuse_session and not on_account:
  if _open_reception(page,c,allow_login_redirect=True,deadline=reception_deadline):
   print('Boghrat existing browser session verified',flush=True)
   return
  on_account = boghrat_host(page.url)=='account.boghrat.com'
 if on_account:
  # Keep the actual SSO tab so an outstanding challenge can be completed in noVNC.
  visible_block(page,signing_in=True,allow_default_otp=True)
 login=Readiness('login_page')
 if not on_account:
  login.call(page.goto,c['login_url'],wait_until='commit')

 authorized=page.get_by_role('link',name='ورود به پنل کاربری',exact=True)
 password_switch=page.get_by_role('button',name='ورود با رمز عبور',exact=True)
 def login_view():
  host=boghrat_host(page.url)
  if host=='app.boghrat.com':return 'app'
  if host!='account.boghrat.com':raise Stop('unexpected_login_origin','blocked')
  visible_block(page,signing_in=True,allow_default_otp=True)
  if authorized.is_visible():return 'chooser'
  if password_switch.is_visible() or page.locator('input[type="password"]:visible').count():
   return 'form'
 view=login.until(login_view)
 def signed_in():
  host=boghrat_host(page.url)
  if host=='app.boghrat.com':return True
  if host!='account.boghrat.com':raise Stop('unexpected_login_origin','blocked')
  visible_block(page,signing_in=True)
 if view=='chooser':
  redirect=Readiness('login_session_chooser')
  redirect.call(authorized.click)
  redirect.until(signed_in)
 elif view=='form':
  if not c.get('password'):raise Stop('manual_login_required','blocked')
  form=Readiness('login_password_form')
  try:
   fields=password_form(page,lambda current:visible_block(current,signing_in=True,allow_default_otp=True),
                        timeout=form.remaining(),call=form.call)
  except PasswordModeError as exc:
   if exc.code in {'password_form_not_available','login_form_changed'}:raise form.error from exc
   raise Stop(exc.code,'blocked') from exc
  if fields is not None:
   user,password=fields
   button=page.get_by_role('button',name='ورود',exact=True)
   redirect=Readiness('login_submit')
   redirect.call(user.fill,c['username'])
   redirect.call(password.fill,c['password'])
   redirect.call(button.click)
   redirect.until(signed_in)

 _open_reception(page,c)

def _reception_route(page):
 return (boghrat_host(page.url)=='app.boghrat.com' and
         re.match(r'^/clinic/secretary/reception(?:/|$)',urlparse(page.url).path) is not None)


def _reception_browser_error(exc):
 # Emit only fixed Playwright/Chromium phrases, never the URL, dialog text or call log.
 detail=str(exc).partition('\n')[0]
 for reason in ('net::ERR_ABORTED','Download is starting','is interrupted by another navigation',
                'Execution context was destroyed','Cannot find context with specified id',
                'Target page, context or browser has been closed','Timeout'):
  if reason in detail:return reason
 return 'unclassified'


def _open_reception(page,c,allow_login_redirect=False,*,deadline=None):
 from playwright.sync_api import Error as BrowserError
 deadline=deadline or Readiness('reception_page')
 _guard_source_dialogs(page)
 clinic=page.locator('md-select[aria-label^="appClinic:"]:visible')
 all_patients=page.get_by_role('button',name='supervisor_account تمامی مراجعین',exact=True)
 overlay=page.locator('md-dialog:visible,dialog[open]:visible,[aria-modal="true"]:visible,'
                      '.ehr-modal-header:visible,.view-ehr-documents:visible,.raven-sidebar.show:visible form-fill:visible,._md-open-menu-container._md-active:visible').or_(
                      page.locator('.mt-panel:visible').filter(has=page.get_by_role(
                       'button',name='person اطلاعات شخصی',exact=True)))

 def reception_ready():
  host=boghrat_host(page.url)
  if host=='account.boghrat.com':
   visible_block(page,signing_in=True,allow_default_otp=allow_login_redirect)
   if allow_login_redirect:return 'login'
   raise Stop('session_lost_after_login','blocked')
  if host!='app.boghrat.com':return None
  try:visible_block(page)
  except Stop as exc:
   if exc.code=='session_expired' and allow_login_redirect:return 'login'
   raise
  if not _reception_route(page) or clinic.count()!=1:return None
  if overlay.count():return 'covered'
  clinic_name=(deadline.call(clinic.get_attribute,'aria-label') or '').removeprefix('appClinic:').strip()
  if clinic_name!=c['clinic_name'].strip():raise Stop('clinic_mismatch','blocked')
  if _ready_rows(page,deadline=deadline):return 'rows'
  if all_patients.is_visible() and not patient_rows(page).count() and not _busy(page.locator('body')):
   return 'button'

 def probe():
  try:return reception_ready()
  except BrowserError as exc:
   if _reception_browser_error(exc) in {'Execution context was destroyed','Cannot find context with specified id'}:
    return None
   raise

 try:
  if page.is_closed():raise Stop('reception_tab_closed','blocked')
  state=None
  if _reception_route(page) or boghrat_host(page.url)=='account.boghrat.com':
   def restored():
    result=probe()
    if result:return result
    if not _reception_route(page) and boghrat_host(page.url)!='account.boghrat.com':
     return 'navigated_away'
   state=deadline.until(restored)
  if state=='covered':
   # Every recovery path shares this cleanup; never blindly reload through
   # an open reader or accept an unexpected confirmation.
   if _recover_reader_popups(page,deadline):
    state=deadline.until(restored)
   if state=='covered':
    raise Stop('recovery_popup_requires_review','blocked')
  if state in {None,'navigated_away'}:
   print('Boghrat: opening reception',flush=True)
   try:
    deadline.call(page.goto,c['source_url'],wait_until='commit')
   except BrowserError as exc:
    reason=_reception_browser_error(exc)
    print(f'Boghrat reception navigation: Page.goto: {reason}',flush=True)
    if reason not in {'net::ERR_ABORTED','Download is starting','is interrupted by another navigation'}:
     raise
    # A competing navigation can still reach reception or SSO. A download
    # or dismissed beforeunload can leave the old document in place.
   def uncovered():
    result=probe()
    return result if result!='covered' else None
   state=deadline.until(uncovered)
  if state=='login':return False
  if state=='button':
   visible_block(page)
   deadline.call(all_patients.click)
   wait_rows(page,deadline=deadline)
  return True
 except BrowserError as exc:
  kind=browser_fault_kind(exc)
  if page.is_closed() or kind=='target_closed':raise Stop('reception_tab_closed','blocked') from exc
  if kind=='transport':raise Stop('browser_transport_retry','error') from exc
  if kind=='ui_wait':raise deadline.error from exc
  raise Stop('reception_browser_error','blocked') from exc
 except ReadinessTimeout as exc:
  if exc.__cause__ is not None:
   print(f'Boghrat reception readiness: {_reception_browser_error(exc.__cause__)}',flush=True)
  raise


def _ehr_filter_count(page,label):
 try:
  state=page.evaluate(r'''args=>{
   const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden';};
   const norm=s=>(s||'').replace(/[\s‌:：]/g,'').trim();
   const target=norm(args.label);
   const digits={'۰':'0','۱':'1','۲':'2','۳':'3','۴':'4','۵':'5','۶':'6','۷':'7','۸':'8','۹':'9','٠':'0','١':'1','٢':'2','٣':'3','٤':'4','٥':'5','٦':'6','٧':'7','٨':'8','٩':'9'};
   const matches=[...document.querySelectorAll('.ehrFilterCont md-checkbox')].filter(visible).filter(e=>norm(e.querySelector('._md-label span')?.innerText||e.innerText)===target);
   if(matches.length!==1)return {matches:matches.length,count:null};
   const raw=norm(matches[0].querySelector('._md-label b')?.innerText||'').replace(/[۰-۹٠-٩]/g,c=>digits[c]||c);
   if(!/^\d+$/.test(raw))return {matches:1,count:null};
   return {matches:1,count:Number(raw)};
  }''',{'label':label})
 except Exception:
  return None
 if not isinstance(state,dict) or state.get('matches')!=1 or state.get('count') is None:
  return None
 return int(state['count'])


def _media_scan_done(record_id,scope_key,expected=None):
 state=bridge('media_scan_state',run_id=RUN,record_id=record_id)
 return any(x.get('scope_key')==scope_key and x.get('status')=='complete'
            and int(x['saved_count'])==int(x['expected_count'])
            and (expected is None or int(x['expected_count'])==expected) for x in state.get('scans',[]))

def _mark_scan(record_id,scope_key,scope,event_no,expected,found,saved,status='complete',error_code=''):
 result=bridge('media_scan',run_id=RUN,record_id=record_id,scope_key=scope_key,source_scope=scope,event_no=event_no,expected_count=expected,found_count=found,saved_count=saved,status=status,error_code=error_code)
 if result.get('stop'):raise Stop('operator_pause','paused')
 if not result.get('ok'):raise Stop('media_scan_save_failed')


def _scan_result(failures):
 return '_'.join(dict.fromkeys(failures))

def _patient_menu_action(page,row,label):
 # This is a read-only, row-bound menu action. A transient UI error must
 # be retried through the record identity checks, not by repeating a click
 # against an unverified menu.
 deadline=Readiness('record_menu')
 menu=expanded=active=None
 def recover_owned_menu():
  if page.is_closed():raise Stop('reception_tab_closed','blocked')
  browser=page.context.browser
  if browser is None or not browser.is_connected():raise Stop('manual_browser_unavailable','blocked')
  visible_block(page)
  if not _reception_route(page):raise Stop('record_popup_origin_changed','blocked')
  if menu is None:return
  if menu.count() or expanded.count():
   if expanded.count()!=1 or menu.count()>1 or active.count()!=active.and_(menu).count():
    raise Stop('record_menu_state_unconfirmed','blocked')
   # Close only the proven row-owned menu. No generic dialog dismissal.
   cleanup=Readiness('record_menu_close')
   page.keyboard.press('Escape')
   cleanup.call(menu.wait_for,state='hidden')
   cleanup.call(expanded.wait_for,state='hidden')
  if active.count():raise Stop('record_menu_state_unconfirmed','blocked')
 try:
  more=row.locator('button[aria-label="more_vert"]:visible')
  deadline.call(more.first.wait_for,state='visible')
  if more.count()!=1:raise Stop('record_menu_missing')
  owner=deadline.call(more.get_attribute,'aria-owns')
  if not owner or not re.fullmatch(r'[\w-]+',owner):raise Stop('record_menu_missing')
  trigger=more.and_(row.locator(f'[aria-owns="{owner}"]'))
  menu=page.locator(f'[id="{owner}"]:visible')
  active=page.locator('._md-open-menu-container._md-active:visible')
  expanded=trigger.and_(row.locator('[aria-expanded="true"]'))
  if menu.count() or active.count():raise Stop('record_menu_state_unconfirmed','blocked')
  pattern=re.compile(r'^\s*(?:[a-z_]+\s+)?(?:'+label+r')\s*$')
  action=menu.get_by_role('menuitem',name=pattern)
  deadline.call(trigger.click)
  deadline.call(expanded.wait_for,state='visible')
  deadline.call(menu.first.wait_for,state='visible')
  if menu.count()!=1:raise Stop('record_menu_state_unconfirmed','blocked')
  deadline.call(action.first.wait_for,state='visible')
  if expanded.count()!=1:raise Stop('list_changed_resume_review','blocked')
  if action.count()!=1:raise Stop('record_menu_action_unconfirmed')
  deadline.call(action.click)
 except ReadinessTimeout:
  recover_owned_menu()
  raise
 except Stop as exc:
  # Never turn identity, access or unrecognized menu failures into a retry.
  if exc.code not in ('record_menu_missing','record_menu_action_unconfirmed'):raise
  recover_owned_menu()
  raise ReadinessTimeout('record_menu') from exc
 except Exception as exc:
  if browser_fault_kind(exc) not in ('ui_wait',):raise
  if page.is_closed():raise
  browser=page.context.browser
  if browser is None or not browser.is_connected():raise
  recover_owned_menu()
  print('Record menu wait failed: type='+type(exc).__name__+' reason='+_reception_browser_error(exc),flush=True)
  raise ReadinessTimeout('record_menu') from exc


def _open_patient_file(page,row):
 # Observe only popups originating from this page, not other workers' tabs.
 popups=[]
 def opened(p):popups.append(p)
 page.on('popup',opened)
 try:
  _patient_menu_action(page,row,r'مشاهده پرونده(?: بیمار)?')
  if popups:raise Stop('record_file_opened_new_page','blocked')
  try:
   Readiness('record_file_popup').call(page.locator('.view-ehr-documents:visible').wait_for,state='visible')
  except Stop:raise
  except Exception as exc:
   # Only known transient browser waits qualify. Unknown exceptions,
   # channel faults and security failures go to their own recovery paths.
   if browser_fault_kind(exc)!='ui_wait':raise
   if page.is_closed():raise
   browser=page.context.browser
   if browser is None or not browser.is_connected():raise
   if popups:raise Stop('record_file_opened_new_page','blocked') from exc
   if boghrat_host(page.url)!='app.boghrat.com':
    visible_block(page)
    raise Stop('record_popup_origin_changed','blocked') from exc
   visible_block(page)
   print('Record popup wait failed: type='+type(exc).__name__+' reason='+_reception_browser_error(exc),flush=True)
   raise ReadinessTimeout('record_file_popup') from exc
  if popups:raise Stop('record_file_opened_new_page','blocked')
  if boghrat_host(page.url)!='app.boghrat.com':raise Stop('record_popup_origin_changed','blocked')
 finally:
  try:page.remove_listener('popup',opened)
  except Exception:pass

def _click_visible_tab(page,pattern,code):
 rx=re.compile(pattern)
 # Boghrat EHR categories are md-checkbox filters, not always tabs/buttons.
 # Match the visible label exactly and only activate it when unchecked.
 filters=page.locator('.ehrFilterCont md-checkbox:visible')
 matches=[]
 for i in range(min(filters.count(),20)):
  item=filters.nth(i)
  try:
   label=item.locator('._md-label span').inner_text(timeout=1000)
   if rx.search(label):matches.append(item)
  except Exception:pass
 if len(matches)==1:
  item=matches[0]
  if item.get_attribute('aria-checked')!='true':
   item.click();page.wait_for_timeout(350)
  return
 if len(matches)>1:raise Stop(code)
 root=page.locator('.view-ehr-documents:visible')
 candidates=root.locator('[role="tab"]:visible,md-tab-item:visible,button[aria-controls]:visible,'
                         'button[aria-selected]:visible,button[aria-pressed]:visible').filter(has_text=rx)
 if candidates.count()!=1:raise Stop(code)
 if not any(candidates.get_attribute(attr)=='true' for attr in ('aria-selected','aria-pressed')):
  candidates.click(timeout=5000)
  page.wait_for_timeout(350)

def _mark_gallery_root(page,expected_count=None):
 # content-visibility:auto can suppress an off-screen card's image geometry.
 # Temporarily materialize only known photo cards; restore styles after reading.
 changed=page.locator('.view-ehr-documents .ehr-document-card').evaluate_all(r"""cards=>{
  const saved=[];
  for(const card of cards){
   if(getComputedStyle(card).contentVisibility!=='auto')continue;
   card.setAttribute('data-masiha-gallery-materialized','1');
   saved.push(card.getAttribute('style'));
   card.style.setProperty('content-visibility','visible','important');
  }
  return saved;
 }""")
 try:return _discover_gallery_root(page,expected_count)
 finally:
  if changed:
   page.locator('[data-masiha-gallery-materialized="1"]').evaluate_all(r"""(cards,styles)=>{
    if(cards.length!==styles.length){cards.forEach(c=>{c.style.removeProperty('content-visibility');c.removeAttribute('data-masiha-gallery-materialized')});return}
    cards.forEach((card,i)=>{if(styles[i]===null)card.removeAttribute('style');else card.setAttribute('style',styles[i]);card.removeAttribute('data-masiha-gallery-materialized')});
   }""",changed)

def _discover_gallery_root(page,expected_count=None):
 meta=page.evaluate(r'''args=>{
  const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden';};
  const clear=()=>{
   document.querySelectorAll('[data-masiha-gallery-root="1"]').forEach(e=>e.removeAttribute('data-masiha-gallery-root'));
   document.querySelectorAll('[data-masiha-gallery-scroll="1"]').forEach(e=>e.removeAttribute('data-masiha-gallery-scroll'));
  };
  const mark=(root,selected,expected,layout)=>{
   clear();
   root.setAttribute('data-masiha-gallery-root','1');
   const nodes=[root,...root.querySelectorAll('*')];
   const candidates=nodes.filter(e=>e.scrollHeight>e.clientHeight+25&&e.clientHeight>50);
   const actualScrollers=candidates.filter(e=>/auto|scroll/.test(getComputedStyle(e).overflowY));
   const pool=actualScrollers.length?actualScrollers:candidates;
   const sc=pool.sort((a,b)=>(b.scrollHeight-b.clientHeight)-(a.scrollHeight-a.clientHeight))[0]||root;
   sc.setAttribute('data-masiha-gallery-scroll','1');
   return {images:selected.length,expected:expected==null?selected.length:expected,
    width:Math.round(root.getBoundingClientRect().width),scrollHeight:sc.scrollHeight,
    clientHeight:sc.clientHeight,layout};
  };

  // Current EHR layout: original files are rendered as blob-backed images in
  // .ehr-document-card .imgCont. AI/action icons live elsewhere in each card
  // and must never be counted as patient photographs.
  const modern=[...document.querySelectorAll('.view-ehr-documents')].filter(visible);
  if(modern.length===1){
   const root=modern[0];
   const cards=[...root.querySelectorAll('.ehr-document-card')].filter(visible);
   if(cards.length){
    const photos=[...root.querySelectorAll('.ehr-document-card .imgCont img')].filter(img=>{
     const r=img.getBoundingClientRect();
     return r.width>0&&r.height>0&&visible(img)&&!img.closest('.medicalDescribeBtnCont')&&!img.classList.contains('no-viewer');
    });
    const expected=args.expected_count==null?Math.max(photos.length,cards.length):args.expected_count;
    return mark(root,photos,expected,'ehr-document-card');
   }
  }

  // Legacy layout: a narrow right-side gallery strip beside the EHR panel.
  const norm=s=>(s||'').replace(/[\s‌:：]/g,'');
  const heads=[...document.querySelectorAll('button,[role="tab"],md-tab-item,span,div')].filter(e=>norm(e.innerText||e.textContent).includes('عکسها'));
  let best=null,bestScore=-1,expected=0;
  for(const h of heads){let p=h;for(let depth=0;depth<10&&p;p=p.parentElement,depth++){
   const r=p.getBoundingClientRect();const imgs=[...p.querySelectorAll('img')].filter(visible);
   if(imgs.length&&r.width>=120&&r.width<=520&&r.right>=window.innerWidth*.55){
    const box=h.parentElement||h;const digitMap={'۰':'0','۱':'1','۲':'2','۳':'3','۴':'4','۵':'5','۶':'6','۷':'7','۸':'8','۹':'9','٠':'0','١':'1','٢':'2','٣':'3','٤':'4','٥':'5','٦':'6','٧':'7','٨':'8','٩':'9'};
    const labels=[...box.querySelectorAll('span,small,strong,b,div')].map(e=>(e.innerText||e.textContent||'').trim()).filter(t=>/^[0-9۰-۹٠-٩]+$/.test(t));
    const badge=labels.map(t=>Number(t.replace(/[۰-۹٠-٩]/g,c=>digitMap[c]||c))).find(n=>Number.isFinite(n)&&n>0);
    const score=imgs.length*100-depth;if(score>bestScore){best=p;bestScore=score;expected=badge||imgs.length;}
   }
  }}
  if(!best)return null;
  const selected=[...best.querySelectorAll('img')].filter(visible);
  return mark(best,selected,expected||selected.length,'legacy');
}''',{'expected_count':expected_count})
 if not meta:raise Stop('gallery_panel_not_found')
 root=page.locator('[data-masiha-gallery-root="1"]')
 if root.count()!=1:raise Stop('gallery_panel_ambiguous')
 scroller=page.locator('[data-masiha-gallery-scroll="1"]')
 if scroller.count()==1:
  stable=0;last_count=-1
  for _ in range(80):
   stats=scroller.evaluate('''el=>{el.scrollTop=Math.min(el.scrollHeight,el.scrollTop+Math.max(120,el.clientHeight*.75));return {top:el.scrollTop,height:el.scrollHeight,client:el.clientHeight};}''')
   page.wait_for_timeout(200)
   count=root.locator('.ehr-document-card .imgCont img' if meta.get('layout')=='ehr-document-card' else 'img').count()
   if count==last_count and stats['top']+stats['client']>=stats['height']-4:stable+=1
   else:stable=0
   last_count=count
   if stable>=6:break
  scroller.evaluate('(el)=>{el.scrollTop=0}')
  page.wait_for_timeout(500)
 if meta.get('layout')=='ehr-document-card':
  # Scroll each known card rather than assuming a single outer scroll container.
  # This triggers lazy rendering even when the gallery uses nested scroll areas.
  cards=root.locator('.ehr-document-card')
  if expected_count is not None and cards.count()<=expected_count:
   for i in range(cards.count()):
    card=cards.nth(i)
    if card.locator('.imgCont img').count()!=1 or not card.locator('.imgCont img').first.is_visible():
     try:
      card.scroll_into_view_if_needed(timeout=1500)
      page.wait_for_timeout(250)
     except Exception as exc:
      if browser_fault_kind(exc)!='ui_wait':raise

  root.locator('[data-masiha-gallery-image]').evaluate_all("es=>es.forEach(e=>e.removeAttribute('data-masiha-gallery-image'))")
  images=root.locator('img').evaluate_all(r'''es=>{
   const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden';};
   return es.filter(img=>img.matches('.ehr-document-card .imgCont img')&&!img.closest('.medicalDescribeBtnCont')&&!img.classList.contains('no-viewer')&&visible(img)).map(img=>{
    const r=img.getBoundingClientRect();let p=img,date='';
    for(let d=0;d<6&&p&&p!==img.closest('[data-masiha-gallery-root]');d++,p=p.parentElement){
     const t=(p.innerText||p.textContent||'').replace(/\s+/g,' ');
     const m=t.match(/[0-9۰-۹٠-٩]{4}\s*[\/.-]\s*[0-9۰-۹٠-٩]{1,2}\s*[\/.-]\s*[0-9۰-۹٠-٩]{1,2}/);
     if(m){date=m[0];break;}
    }
    const key='g'+es.indexOf(img);img.setAttribute('data-masiha-gallery-image',key);
    return {index:es.indexOf(img),marker:key,src:img.currentSrc||img.src||img.getAttribute('data-src')||img.getAttribute('ng-src')||'',date,alt:img.alt||'',w:img.naturalWidth||0,h:img.naturalHeight||0,boxW:Math.round(r.width),boxH:Math.round(r.height)};
   });
  }''')
 else:
  images=root.locator('img').evaluate_all(r'''es=>es.map((img,i)=>{
   const r=img.getBoundingClientRect();let p=img,date='';
   for(let d=0;d<6&&p&&p!==img.closest('[data-masiha-gallery-root]');d++,p=p.parentElement){const t=(p.innerText||p.textContent||'').replace(/\s+/g,' ');const m=t.match(/[0-9۰-۹٠-٩]{4}\s*[\/.-]\s*[0-9۰-۹٠-٩]{1,2}\s*[\/.-]\s*[0-9۰-۹٠-٩]{1,2}/);if(m){date=m[0];break;}}
   return {index:i,src:img.currentSrc||img.src||img.getAttribute('data-src')||img.getAttribute('ng-src')||'',date,alt:img.alt||'',w:img.naturalWidth||0,h:img.naturalHeight||0,boxW:Math.round(r.width),boxH:Math.round(r.height)};
  }).filter(x=>x.boxW>0&&x.boxH>0)''')
 return meta,images,root

def _gallery_original(page,thumb,thumbnail_url,root_marker='data-masiha-gallery-root'):
 page.locator('[data-masiha-gallery-original="1"]').evaluate_all(
  "elements=>elements.forEach(element=>element.removeAttribute('data-masiha-gallery-original'))")
 link=thumb.evaluate("""img=>{
  const a=img.closest('a[href]');
  return a&&(a.hasAttribute('download')||/دانلود|download|original/i.test(
   (a.getAttribute('aria-label')||'')+' '+(a.title||'')))?a.href:'';
 }""")
 if link and link!=thumbnail_url:
  thumb.evaluate("img=>img.closest('a').setAttribute('data-masiha-gallery-original','1')")
  return link
 loaded_blob=thumb.evaluate("""(img,url)=>{
  const src=img.currentSrc||img.src||'';
  return img.complete&&img.naturalWidth>0&&src===url&&
   (src.startsWith('blob:https://app.boghrat.com/')||src.startsWith('data:image/'));
 }""",thumbnail_url)
 if loaded_blob:return thumbnail_url
 action=thumb.evaluate("""img=>!!img.closest('button,[role="button"],[ng-click],[data-ng-click],[onclick]')""")
 if not action:
  # Boghrat's thumbnail is itself the original downloadable image in this
  # layout (equivalent to the user's Save image as… action). Use the exact
  # authenticated, visible image URL; byte signature and origin are checked
  # again by _save_visible_image.
  loaded=thumb.evaluate("""(img,url)=>img.complete&&img.naturalWidth>0&&(img.currentSrc||img.src)===url""",thumbnail_url)
  if loaded:return thumbnail_url
  raise Stop('gallery_original_unconfirmed')
 candidates=page.locator('.view-ehr-documents img:visible, [role="dialog"]:visible img:visible')
 inspect=r"""(images,{original,marker})=>{
  const root=document.querySelector('['+marker+'="1"]');
  const found=images.filter(i=>!root?.contains(i)&&i.naturalWidth>0&&i.currentSrc&&i.currentSrc!==original);
  return found.map(i=>i.currentSrc);
 }"""
 before=candidates.evaluate_all(inspect,{'original':thumbnail_url,'marker':root_marker})
 thumb.click(timeout=5000)
 for _ in range(20):
  # Require one new visible source outside the thumbnail strip.
  url=candidates.evaluate_all(r"""(images,{before,thumbnail,marker})=>{
   const root=document.querySelector('['+marker+'="1"]');
   const fresh=images.filter(i=>!root?.contains(i)&&i.naturalWidth>0&&i.currentSrc&&
     i.currentSrc!==thumbnail&&!before.includes(i.currentSrc));
   if(fresh.length!==1)return '';
   fresh[0].setAttribute('data-masiha-gallery-original','1');
   return fresh[0].currentSrc;
  }""",{'before':before,'thumbnail':thumbnail_url,'marker':root_marker})
  if url:return url
  page.wait_for_timeout(150)
 raise Stop('gallery_original_unconfirmed')

def _fetch_approved_media(page,raw_url,source_url):
 try:current=normalized_media_url(raw_url,source_url)
 except MediaError as exc:raise Stop(exc.code)
 for _ in range(6):
  try:response=page.context.request.get(current,timeout=30000,max_redirects=0,headers={'Referer':'https://app.boghrat.com/','Accept':'image/*,application/pdf,*/*;q=0.5'})
  except Exception as exc:
   if browser_fault_kind(exc) in ('transport','target_closed'):raise
   raise Stop('media_download_failed') from exc
  if response.status in (301,302,303,307,308):
   location=response.headers.get('location') or response.headers.get('Location')
   if hasattr(response,'dispose'):response.dispose()
   if not location:raise Stop('media_redirect_missing_location')
   try:current=normalized_media_url(urljoin(current,location),source_url)
   except MediaError as exc:raise Stop('media_redirect_'+exc.code)
   continue
  try:normalized_media_url(response.url,source_url)
  except MediaError as exc:
   if hasattr(response,'dispose'):response.dispose()
   raise Stop('media_final_origin_'+exc.code)
  if not response.ok:
   try:
    err=media_response_error(response.body()) if hasattr(response,'body') else 'unsupported_image_signature'
    status=response.status
    if err in {'unsupported_image_signature','media_xml_response'}:
     err={401:'media_access_denied',403:'media_access_denied',404:'media_not_found',429:'media_rate_limited'}.get(status,'media_http_error' if err=='unsupported_image_signature' else err)
   finally:
    if hasattr(response,'dispose'):response.dispose()
   raise Stop(err)
  return response
 raise Stop('media_redirect_limit')

_IMAGE_CAPTURE={}

def _end_image_capture(page):
 entry=_IMAGE_CAPTURE.pop(page,None)
 if entry:
  try:page.remove_listener('response',entry[1])
  except Exception:pass

def _begin_image_capture(page,source_url):
 _end_image_capture(page)
 responses={}
 def remember(response):
  try:
   if response.request.resource_type!='image':return
   if response.request.frame!=page.main_frame:return
   url=normalized_media_url(response.url,source_url)
   # Check all redirects in the request chain, not just the final URL.
   request=response.request
   urls=[]
   while request:
    urls.append(normalized_media_url(request.url,source_url))
    request=request.redirected_from
   for key in urls:
    if len(responses)>=512 and key not in responses:responses.pop(next(iter(responses)))
    responses[key]=response
  except Exception:pass
 page.on('response',remember)
 _IMAGE_CAPTURE[page]=(responses,remember)

def _loaded_visible_image_bytes(page,url):
 entry=_IMAGE_CAPTURE.get(page)
 if not entry:return None
 response=entry[0].get(url)
 if response is None:return None
 visible=page.evaluate(r"""url=>{
  const roots=[...document.querySelectorAll('[data-masiha-gallery-root="1"],[data-masiha-visit-root="1"],[data-masiha-doc-root="1"],[data-masiha-profile-photo-root="1"]')];
  return roots.some(root=>[...root.querySelectorAll('img')].some(e=>{
   const r=e.getBoundingClientRect();
   return r.width>0&&r.height>0&&getComputedStyle(e).visibility!=='hidden'&&e.complete&&e.naturalWidth>0&&(e.currentSrc||e.src)===url;
  }));
 }""",url)
 if not visible:return None
 if not response.ok:
  raise Stop({401:'media_access_denied',403:'media_access_denied',404:'media_not_found',429:'media_rate_limited'}.get(response.status,'media_http_error'))
 try:
  length=response.headers.get('content-length','')
  if length.isdigit() and int(length)>10*1024*1024:raise Stop('media_file_too_large')
  data=response.body()
 except Stop:raise
 except Exception as exc:
  if browser_fault_kind(exc) in ('transport','target_closed'):raise
  return None
 if not data or len(data)>10*1024*1024:raise Stop('media_file_too_large' if data else 'media_empty_response')
 try:sniff_image_mime(data)
 except MediaError as exc:raise Stop(exc.code)
 return data

def _visible_media_bytes(page,raw_url,source_url):
 # Blob/data URLs are browser-local objects, not arbitrary remote endpoints.
 # Only the exact URL exposed by a currently visible image or download link is accepted.
 raw=str(raw_url or '').strip()
 if not raw:raise Stop('invalid_media_url')
 if raw.startswith(('blob:','data:')):
  if urlparse(page.url).scheme!='https' or urlparse(page.url).hostname!='app.boghrat.com':
   raise Stop('invalid_media_url')
  if raw.startswith('blob:') and not raw.startswith('blob:https://app.boghrat.com/'):
   raise Stop('invalid_media_url')
  if len(raw)>15*1024*1024:raise Stop('media_file_too_large')
  try:
   result=page.evaluate(r"""async ({url,max})=>{
    const visible=e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0&&getComputedStyle(e).visibility!=='hidden';};
    const roots=[...document.querySelectorAll('[data-masiha-gallery-root="1"],[data-masiha-visit-root="1"],[data-masiha-doc-root="1"],[data-masiha-profile-photo-root="1"],[data-masiha-section-download="1"],[data-masiha-gallery-original="1"]')];
    const found=roots.some(root=>[root,...root.querySelectorAll('img,a[href]')].some(e=>visible(e)&&(
     e.tagName==='IMG'?(e.currentSrc===url||e.src===url):(e.href===url&&(e.hasAttribute('download')||e.dataset.masihaGalleryOriginal==='1'||/دانلود|download/i.test((e.innerText||'')+' '+(e.title||'')+' '+(e.getAttribute('aria-label')||'')))))));
    if(!found)return {error:'media_not_visible'};
    if(url.startsWith('blob:')&&new URL(url).origin!==location.origin)return {error:'invalid_media_url'};
    if(url.startsWith('data:')&&!/^data:(?:image\/(?:jpeg|png|webp|gif|tiff|bmp|x-ms-bmp)|application\/pdf);base64,/i.test(url))return {error:'unsupported_image_signature'};
    const res=await fetch(url);if(!res.ok)return {error:'media_download_failed'};
    const blob=await res.blob();if(!blob.size)return {error:'media_empty_response'};if(blob.size>max)return {error:'media_file_too_large'};
    return await new Promise(resolve=>{const reader=new FileReader();reader.onerror=()=>resolve({error:'media_download_failed'});reader.onload=()=>resolve({data:String(reader.result).split(',',2)[1]});reader.readAsDataURL(blob);});
   }""",{'url':raw,'max':10*1024*1024})
   if result.get('error'):raise Stop(result['error'])
   data=base64.b64decode(result['data'],validate=True)
  except Stop:raise
  except Exception as exc:
   if browser_fault_kind(exc) in ('transport','target_closed'):raise
   raise Stop('media_download_failed') from exc
  digest=hashlib.sha256(data).hexdigest()
  return data,hashlib.sha256(('browser-media:'+digest).encode()).hexdigest(),''
 try:url=normalized_media_url(raw,source_url);identity=media_identity_hash(url,source_url)
 except MediaError as exc:raise Stop(exc.code)
 if urlparse(page.url).scheme!='https' or urlparse(page.url).hostname!='app.boghrat.com':
  raise Stop('invalid_media_url')
 data=_loaded_visible_image_bytes(page,url)
 if data is not None:
  print('Media source: loaded browser response',flush=True)
  return data,identity,urlsplit(url).path.rsplit('/',1)[-1]
 response=_fetch_approved_media(page,url,source_url)
 try:
  size=response.headers.get('content-length','')
  if size.isascii() and size.isdecimal() and int(size)>10*1024*1024:
   raise Stop('media_file_too_large')
  try:data=response.body()
  except Exception as exc:
   if browser_fault_kind(exc) in ('transport','target_closed'):raise
   raise Stop('media_download_failed') from exc
  disposition=response.headers.get('content-disposition','')
  encoded=re.search(r"filename\*\s*=\s*UTF-8''([^;]+)",disposition,re.I)
  plain=re.search(r'filename\s*=\s*(?:"([^"]+)"|([^;]+))',disposition,re.I)
  original=unquote(encoded[1]) if encoded else ((plain[1] or plain[2]).strip() if plain else unquote(urlsplit(url).path.rsplit('/',1)[-1]))
  original=original.replace('\\','/').rsplit('/',1)[-1]
 finally:
  if hasattr(response,'dispose'):response.dispose()
 return data,identity,original

def _stage_profile_photo(page,panel,source_url,directory):
 # Identify only the portrait inside the authenticated personal-information
 # panel. Boghrat has used several DOM wrappers; shape/border-radius is not
 # identity evidence and must never be required.
 marker='data-masiha-profile-photo-root'
 selectors=(
  'div.pipe2x img:visible',
  '.profile-photo img:visible,.profilePhoto img:visible',
  '.patient-photo img:visible,.patientPhoto img:visible',
  '.person-photo img:visible,.personPhoto img:visible',
  '[class*="avatar"] img:visible,[class*="portrait"] img:visible',
  'img:visible',
 )
 def inspect():
  return panel.evaluate(r"""(root,marker)=> {
   const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
    return r.width>=16&&r.height>=16&&s.display!=='none'&&s.visibility!=='hidden'&&s.opacity!=='0';};
   const bad=e=>{
    const text=[e.alt,e.title,e.getAttribute('aria-label'),e.className,
      e.parentElement?.className].join(' ').toLowerCase();
    const src=e.currentSrc||e.getAttribute('src')||e.getAttribute('data-src')||e.getAttribute('ng-src')||'';
    return /logo|icon|placeholder|default.?avatar|no.?image|anonymous|empty.?photo/.test(text)||
      /(?:^|[/_-])(?:placeholder|default[-_]?avatar|no[-_]?image|anonymous)(?:[./_-]|$)/i.test(src);
   };
   const selectors=[
    ['div.pipe2x img',120],
    ['.profile-photo img,.profilePhoto img,.patient-photo img,.patientPhoto img,.person-photo img,.personPhoto img',110],
    ['[class*="avatar"] img,[class*="portrait"] img',100],
    ['img[alt*="تصویر"],img[alt*="عکس"],img[title*="تصویر"],img[title*="عکس"]',90],
    ['img',0]
   ];
   let candidates=[];
   for(const [selector,priority] of selectors){
    const found=[...root.querySelectorAll(selector)].filter(e=>visible(e)&&!bad(e)&&
      !e.closest('button,a,[role="button"],.medicalDescribeBtnCont'));
    if(found.length){
     candidates=found.map(e=>{
      const r=e.getBoundingClientRect(),src=e.currentSrc||e.getAttribute('src')||
       e.getAttribute('data-src')||e.getAttribute('ng-src')||'';
      return {e,priority,area:r.width*r.height,src};
     });
     break;
    }
   }
   if(!candidates.length){
    const host=root.querySelector('div.pipe2x,.profile-photo,.profilePhoto,.patient-photo,.patientPhoto,.person-photo,.personPhoto,[class*="avatar"],[class*="portrait"]');
    const imgs=[...root.querySelectorAll('img')].filter(visible);
    return {count:0,absent:!host||imgs.length===0||imgs.every(bad)};
   }
   candidates.sort((a,b)=>b.priority-a.priority||b.area-a.area);
   const top=candidates[0],same=candidates.filter(x=>x.priority===top.priority&&
     Math.abs(x.area-top.area)<Math.max(400,top.area*.15));
   if(same.length!==1)return {count:same.length,ambiguous:true};
   root.setAttribute('data-masiha-profile-photo-root','1');
   const e=top.e;
   const lazy=e.getAttribute('data-src')||e.getAttribute('ng-src')||e.getAttribute('data-original')||'';
   if(!(e.currentSrc||e.getAttribute('src'))&&lazy)e.setAttribute('src',lazy);
   return {count:1,url:e.currentSrc||e.getAttribute('src')||'',
      complete:!!e.complete,naturalWidth:e.naturalWidth||0,
      naturalHeight:e.naturalHeight||0,alt:e.alt||'',boxWidth:Math.round(e.getBoundingClientRect().width),
      boxHeight:Math.round(e.getBoundingClientRect().height)};
  }""",marker)
 try:
  deadline=time.monotonic()+12
  last_code='profile_photo_not_ready'
  for attempt in range(3):
   require_running()
   try:
    info=inspect()
    if info and info.get('ambiguous'):
     return {'status':'warning','code':'profile_photo_ambiguous'}
    if not info or not info.get('count'):
     return {'status':'absent'} if info and info.get('absent') else {'status':'warning','code':'profile_photo_not_ready'}
    attempt_deadline=min(deadline,time.monotonic()+4)
    while time.monotonic()<attempt_deadline and (not info.get('url') or not info.get('complete') or
          info.get('naturalWidth',0)<1 or info.get('naturalHeight',0)<1):
     require_running()
     page.wait_for_timeout(250)
     info=inspect()
     if not info or not info.get('count'):break
    if info and info.get('ambiguous'):
     return {'status':'warning','code':'profile_photo_ambiguous'}
    if not info or not info.get('count'):
     if info and info.get('absent'):return {'status':'absent'}
     last_code='profile_photo_not_ready'
     continue
    raw=info.get('url','').strip()
    if not raw:
     last_code='profile_photo_not_ready'
     continue
    if raw.lower().startswith('data:image/svg+xml'):
     return {'status':'absent'}
    if not info.get('complete') or info.get('naturalWidth',0)<1 or info.get('naturalHeight',0)<1:
     last_code='profile_photo_not_ready'
     continue
    data,_,_=_visible_media_bytes(page,raw,source_url)
    mime=sniff_image_mime(data)
    if mime not in ('image/jpeg','image/png','image/webp'):
     return {'status':'warning','code':'profile_photo_format'}
    if not 0<len(data)<=10*1024*1024:
     return {'status':'warning','code':'profile_photo_size'}
    path=pathlib.Path(directory)/('portrait-'+uuid.uuid4().hex+'.part')
    fd=os.open(str(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'wb') as f:f.write(data)
    return {'status':'ready','temp_path':str(path),'sha256':hashlib.sha256(data).hexdigest()}
   except (Stop,MediaError) as exc:
    if isinstance(exc,Stop) and (exc.status!='error' or exc.code=='browser_transport_retry'):raise
    last_code=exc.code
    if exc.code in ('media_svg_placeholder','media_html_response','media_xml_response'):
     return {'status':'absent' if exc.code=='media_svg_placeholder' else 'warning',
             'code':'profile_photo_download'}
    if exc.code not in ('media_download_failed','media_http_error','media_empty_response',
                        'media_not_found','media_rate_limited','media_link_expired',
                        'media_signature_mismatch','media_not_ready','media_not_visible'):
     return {'status':'warning','code':'profile_photo_download'}
   except Exception as exc:
    if browser_fault_kind(exc) in ('transport','target_closed'):raise
    last_code='profile_photo_download'
   if attempt<2 and time.monotonic()<deadline:
    page.wait_for_timeout(350*(attempt+1))
  return {'status':'warning','code':'profile_photo_not_ready' if last_code=='profile_photo_not_ready' else 'profile_photo_download'}
 finally:
  try:panel.evaluate("(e,marker)=>e.removeAttribute(marker)",marker)
  except Exception:pass


def _save_visible_image(page,raw_url,record_id,record_source_key,source_url,storage,scope,event_no,appointment_code,source_date,index,appointment_identity=''):
 require_running()
 data,identity,original=_visible_media_bytes(page,raw_url,source_url)
 require_running()
 if not data:raise Stop('media_empty_response')
 if len(data)>10*1024*1024:raise Stop('media_file_too_large')
 try:mime=sniff_image_mime(data)
 except MediaError as exc:raise Stop(exc.code)
 sha=hashlib.sha256(data).hexdigest();date=normalize_jalali_date(source_date)
 source_key=media_source_key(record_source_key,scope,event_no,date,sha,appointment_code or appointment_identity)
 ext=image_extension(mime)
 original=original or f'file_{index+1}.{ext}'
 if pathlib.Path(original).suffix.lower().lstrip('.') not in ({ext,'jpeg'} if ext=='jpg' else {ext,'tiff'} if ext=='tif' else {ext}):original=pathlib.Path(original).stem+'.'+ext
 temp_root=pathlib.Path(storage)/'importer'/'media'/'tmp';temp_root.mkdir(mode=0o700,parents=True,exist_ok=True)
 if shutil.disk_usage(temp_root).free-len(data)<536870912:raise Stop('disk_space','space')
 temp=temp_root/(uuid.uuid4().hex+'.part')
 try:
  fd=os.open(str(temp),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
  with os.fdopen(fd,'wb') as f:f.write(data)
  result=bridge('media_save',run_id=RUN,record_id=record_id,source_key=source_key,source_scope=scope,event_no=event_no,appointment_code=appointment_code,source_date_jalali=date,source_identity_hash=identity,original_name=original,content_sha256=sha,temp_path=str(temp))
 except Stop:
  try:temp.unlink(missing_ok=True)
  except Exception:pass
  raise
 except Exception:
  try:temp.unlink(missing_ok=True)
  except Exception:pass
  raise Stop('media_local_save_failed')
 if not result.get('ok'):
  if result.get('stop'):
   temp.unlink(missing_ok=True)
   if result.get('error')=='media_storage_limit':raise Stop('media_storage_limit','space')
   raise Stop('operator_pause','paused')
  temp.unlink(missing_ok=True)
  raise Stop(result.get('error') or 'media_archive_write_failed')
 if result.get('status')=='error':raise Stop('media_attach_failed')
 time.sleep(0.25)
 return result

def _save_visible_image_retry(page,raw_url,record_id,record_source_key,source_url,storage,scope,event_no,appointment_code,source_date,index,appointment_identity=''):
 transient={'media_download_failed','media_http_error','media_empty_response','media_rate_limited',
            'media_not_visible','gallery_image_not_ready','gallery_image_source_missing',
            'profile_photo_ambiguous','profile_photo_not_ready','profile_photo_download',
            'profile_photo_format','profile_photo_size',
            'visit_image_source_missing','document_source_missing'}
 for attempt in range(3):
  require_running()
  try:
   return _save_visible_image(page,raw_url,record_id,record_source_key,source_url,storage,
                              scope,event_no,appointment_code,source_date,index,appointment_identity)
  except Stop as exc:
   if exc.status!='error' or exc.code not in transient or attempt==2:raise
   print('Media retry: scope=%s item=%s attempt=%s code=%s'%(scope,index+1,attempt+2,exc.code),flush=True)
   page.wait_for_timeout(400*(attempt+1))


def _recoverable_media_error(exc):
 return exc.status=='error' and exc.code in {'unsupported_image_signature','media_html_response','media_xml_response','media_empty_response','media_file_too_large','media_download_failed','media_http_error','unapproved_media_origin','invalid_media_url','gallery_image_source_missing','gallery_image_not_ready','visit_image_source_missing','media_archive_write_failed','media_attach_failed','document_source_missing','media_not_visible','media_svg_placeholder','media_access_denied','media_link_expired','media_signature_mismatch','media_not_found','media_rate_limited'}

def scan_gallery(page,record_id,record_source_key,source_url,storage):
 photo_count=_ehr_filter_count(page,'عکس ها')
 if photo_count is None:raise Stop('gallery_count_unavailable','blocked')
 if photo_count<0 or photo_count>10000:raise Stop('gallery_count_invalid','blocked')
 scope_key='gallery:original'
 if _media_scan_done(record_id,scope_key,photo_count):
  return {'skipped':True,'saved':0,'expected':photo_count,'empty':photo_count==0}
 if photo_count==0:
  _mark_scan(record_id,'gallery','gallery',None,0,0,0,'complete','')
  return {'skipped':False,'saved':0,'expected':0,'empty':True,'partial':False}

 # Angular may update the filter count before the last image card is painted.
 # Take two independent DOM snapshots; never treat a short snapshot as complete.
 meta=images=root=None
 for discovery in range(3):
  require_running()
  try:
   meta,images,root=_mark_gallery_root(page,photo_count)
  except Stop as exc:
   if exc.code!='gallery_panel_not_found' or discovery==2:
    raise
   _click_visible_tab(page,r'^\s*عکس[\s‌]*ها\s*$','gallery_tab_missing')
   continue
  meta_expected=int(meta.get('expected') if meta.get('expected') is not None else photo_count)
  if len(images)==photo_count and meta_expected==photo_count:
   break
  if discovery<2:
   # The All timeline may expose fewer images than the dedicated Photos area.
   filters=page.locator('.ehrFilterCont md-checkbox:visible').filter(has=page.locator('._md-label span',has_text=re.compile(r'^\s*عکس[\s‌]*ها\s*$')))
   if filters.count()==1 and filters.get_attribute('aria-checked')=='false':
    _click_visible_tab(page,r'^\s*عکس[\s‌]*ها\s*$','gallery_tab_missing')
   page.wait_for_timeout(1200)
 
 expected=photo_count
 found=len(images)
 failures=[]
 if meta_expected!=expected or found!=expected:
  failures.append('gallery_count_mismatch')
 # The category count is the authority. Never import extra cards from a
 # neighbouring/combined panel if the DOM exposes more than the source count.
 candidates=images[:expected]
 saved=0
 try:
  for item in candidates:
   raw=item.get('src','')
   # Re-resolve the exact DOM image immediately before reading its bytes.
   thumb=root.locator('[data-masiha-gallery-image="'+item['marker']+'"]') if item.get('marker') else root.locator('img').nth(int(item['index']))
   if thumb.count()!=1:
    failures.append('gallery_image_source_missing');continue
   try:
    thumb.scroll_into_view_if_needed(timeout=5000)
    url='';ready=False
    for attempt in range(150):
     if attempt%5==0:require_running()
     state=thumb.evaluate("""el=>({url:el.currentSrc||el.getAttribute('src')||el.getAttribute('data-src')||el.getAttribute('ng-src')||el.getAttribute('data-original')||'',complete:el.complete,width:el.naturalWidth||0,height:el.naturalHeight||0})""")
     url=state.get('url') or ''
     if url and state.get('complete') and state.get('width',0)>0 and state.get('height',0)>0:
      ready=True
      break
     page.wait_for_timeout(200)
   except Exception as exc:
    if browser_fault_kind(exc)!='ui_wait':raise
    url=raw;ready=False
   if not url:
    failures.append('gallery_image_source_missing');continue
   if not ready:
    failures.append('gallery_image_not_ready')
    print(f"Media file not ready: gallery item {int(item['index'])+1}",flush=True)
    continue
   date=normalize_jalali_date(item.get('date',''))
   try:
    require_running()
    original=_gallery_original(page,thumb,url)
    _save_visible_image_retry(page,original,record_id,record_source_key,source_url,storage,'gallery',None,'',date,int(item['index']))
    saved+=1
   except Stop as exc:
    if exc.code!='gallery_original_unconfirmed' and not _recoverable_media_error(exc):raise
    failures.append(exc.code)
    print(f"Media file failed: gallery item {int(item['index'])+1} {exc.code}",flush=True)
   finally:
    _dismiss_ehr_dialogs(page)
  if saved!=expected and 'gallery_count_mismatch' not in failures:
   failures.append('gallery_count_mismatch')
  status='partial' if failures else 'complete'
  _mark_scan(record_id,scope_key,'gallery',None,expected,found,saved,status,_scan_result(failures))
 except Stop as exc:
  try:
   detail={'expected':expected,'found':found,'saved':saved,'stage':'gallery_scan'}
   if isinstance(exc.detail,dict):detail.update(exc.detail)
   exc.detail=detail
   _mark_scan(record_id,scope_key,'gallery',None,expected,found,saved,'partial',exc.code)
  except Exception:
   pass
  raise
 return {'skipped':False,'saved':saved,'expected':expected,'found':found,
         'partial':bool(failures),'empty':False,'error':_scan_result(failures)}



def _visible_download_links(root):
 return root.locator('a[href]').evaluate_all(r"""es=>es.filter(a=>{
  const r=a.getBoundingClientRect();const label=(a.innerText||a.textContent||'')+' '+(a.getAttribute('aria-label')||'')+' '+(a.title||'');
  return r.width>0&&r.height>0&&(a.hasAttribute('download')||/دانلود|download/i.test(label));
 }).map(a=>{let p=a,date='';for(let d=0;d<4&&p;d++,p=p.parentElement){const m=(p.innerText||'').match(/[0-9۰-۹٠-٩]{4}\s*[\/.-]\s*[0-9۰-۹٠-٩]{1,2}\s*[\/.-]\s*[0-9۰-۹٠-٩]{1,2}/);if(m){date=m[0];break;}}return {src:a.href,date};})""")

def _document_root(page):
 marked=page.evaluate(r"""() => {
  const panel=document.querySelector('.view-ehr-documents');
  if(!panel)return false;
  const norm=s=>(s||'').replace(/[\s‌:：]/g,'');
  const visible=e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0;};
  const heads=[...panel.querySelectorAll('h1,h2,h3,h4,strong,div,span')].filter(e=>visible(e)&&/^(مدارک|مدارکپرونده)$/.test(norm(e.innerText)));
  const found=new Set();
  for(const h of heads){let p=h;for(let d=0;d<5&&p&&p!==panel;d++,p=p.parentElement){
   if(p.closest('.ehrFilterCont'))break;
   if([...p.querySelectorAll('a[href]')].some(a=>visible(a)&&(a.hasAttribute('download')||/دانلود|download/i.test((a.innerText||'')+' '+(a.title||'')+' '+(a.getAttribute('aria-label')||''))))){found.add(p);break;}
  }}
  const roots=[...found].filter(p=>![...found].some(q=>q!==p&&p.contains(q)));
  if(roots.length!==1)return false;
  panel.querySelectorAll('[data-masiha-doc-root]').forEach(e=>e.removeAttribute('data-masiha-doc-root'));
  roots[0].setAttribute('data-masiha-doc-root','1');return true;
 }""")
 return page.locator('[data-masiha-doc-root="1"]') if marked else None

def _document_browser(page,count):
 # New source UI: one list item per document, one download link for the selected item.
 # Never use the viewer iframe URL or a guessed backend path.
 ehr=page.locator('.view-ehr-documents:visible')
 filters=ehr.locator('.ehrFilterCont md-checkbox:visible').filter(has=page.locator('._md-label span',has_text=re.compile(r'^\s*مدارک\s*$')))
 if ehr.count()!=1 or filters.count()!=1 or filters.get_attribute('aria-checked')!='true':return None
 sidebar=ehr.locator('.ehr-document-browser__sidebar:visible')
 if sidebar.count()!=1:return None
 items=sidebar.locator('.ehr-document-browser__item:visible')
 if items.count()!=count:return None
 return ehr,items

def _document_browser_link(page,ehr,items,index):
 require_running()
 item=items.nth(index)
 item.scroll_into_view_if_needed(timeout=5000)
 if 'is-active' not in (item.get_attribute('class') or '').split():item.click(timeout=5000)
 deadline=time.monotonic()+10
 previous=None
 while time.monotonic()<deadline:
  require_running()
  active=ehr.locator('.ehr-document-browser__item.is-active:visible')
  viewer=ehr.locator('.ehr-document-browser__viewer:visible')
  link=viewer.locator('a.ehr-document-browser__download:visible')
  if active.count()==1 and 'is-active' in (item.get_attribute('class') or '').split() and viewer.count()==1 and link.count()==1:
   value=link.evaluate(r"""e=>({src:e.href,valid:e.hasAttribute('download')||/دانلود|download/i.test((e.innerText||'')+' '+(e.title||'')+' '+(e.getAttribute('aria-label')||'')+' '+(e.querySelector('md-icon,i.material-icons')?.textContent||''))})""")
   if value['valid'] and value['src'] and not value['src'].startswith('javascript:'):
    if previous==value:
     viewer.evaluate("e=>e.setAttribute('data-masiha-doc-root','1')")
     return value['src']
    previous=value
   else:previous=None
  page.wait_for_timeout(350)
 raise Stop('document_source_missing')

def _scan_document_browser(page,record_id,record_source_key,source_url,storage,count):
 end=time.monotonic()+30
 browser=None
 while time.monotonic()<end:
  require_running()
  browser=_document_browser(page,count)
  if browser is not None:break
  # The legacy list may already be visible; let its existing path handle it.
  if _document_root(page) is not None:return None
  page.wait_for_timeout(400)
 if browser is None:return None
 ehr,items=browser;saved=0;failures=[]
 for index in range(count):
  try:
   raw=_document_browser_link(page,ehr,items,index)
   # A selected card is independently visited, even if its URL matches another.
   _save_visible_image_retry(page,raw,record_id,record_source_key,source_url,storage,'documents',None,'','',index)
   saved+=1
  except Stop as exc:
   if not _recoverable_media_error(exc):raise
   failures.append(exc.code)
  finally:
   try:ehr.locator('[data-masiha-doc-root]').evaluate_all("es=>es.forEach(e=>e.removeAttribute('data-masiha-doc-root'))")
   except Exception:pass
 error=_scan_result(failures)
 _mark_scan(record_id,'documents','documents',None,count,count,saved,'partial' if saved!=count else 'complete',error)
 return {'skipped':False,'saved':saved,'expected':count,'found':count,'empty':False,'partial':saved!=count,'error':error}

def scan_documents(page,record_id,record_source_key=None,source_url=None,storage=None):
 count=_ehr_filter_count(page,'مدارک')
 if _media_scan_done(record_id,'documents',count):
  return {'skipped':True,'saved':0,'expected':count,'empty':count==0}
 if count is None:raise Stop('documents_count_unavailable')
 if count==0:
  _mark_scan(record_id,'documents','documents',None,0,0,0,'complete','')
  return {'skipped':False,'saved':0,'expected':0,'empty':True}
 # A direct visible download link is safe to fetch only when the document area is unambiguous.
 if record_source_key and source_url and storage:
  if _document_root(page) is None:_click_visible_tab(page,r'^\s*مدارک\s*$','documents_tab_missing')
  modern=_scan_document_browser(page,record_id,record_source_key,source_url,storage,count)
  if modern is not None:return modern
  links=[]
  end=time.monotonic()+15
  while time.monotonic()<end:
   require_running()
   root=_document_root(page)
   links=_visible_download_links(root) if root is not None else []
   unique={}
   for item in links:
    if item.get('src'):unique.setdefault(item['src'],item)
   links=list(unique.values())
   if len(links)==count:break
   time.sleep(.4)
  saved=0;failures=[]
  if links:
   candidates=links[:count]
   for index,item in enumerate(candidates):
    try:
     _save_visible_image_retry(page,item['src'],record_id,record_source_key,source_url,storage,'documents',None,'',item.get('date',''),index)
     saved+=1
    except Stop as exc:
     if not _recoverable_media_error(exc):raise
     failures.append(exc.code)
     print(f'Media file failed: documents item {index+1} {exc.code}',flush=True)
   if len(links)!=count:failures.append('documents_link_count_mismatch')
   _mark_scan(record_id,'documents','documents',None,count,len(links),saved,'partial' if failures else 'complete',_scan_result(failures))
   return {'skipped':False,'saved':saved,'expected':count,'empty':False,'partial':bool(failures),'error':_scan_result(failures)}
  _mark_scan(record_id,'documents','documents',None,count,len(links),0,'partial','documents_link_count_mismatch')
 else:
  _mark_scan(record_id,'documents','documents',None,count,0,0,'partial','documents_download_pending')
 return {'skipped':False,'saved':0,'expected':count,'empty':False,'partial':True,'error':'documents_download_pending'}


def scan_patient_media(page,record_id,record_source_key,source_url,storage):
 # Gallery and documents are independent evidence scopes. A problem in one
 # must never prevent attempting the other, while neither may be marked done.
 gallery_errors={
  'gallery_count_unavailable','gallery_count_invalid','gallery_panel_not_found',
  'gallery_panel_ambiguous','gallery_tab_missing',
 }
 document_errors={'documents_count_unavailable','documents_tab_missing'}
 def run_scope(scope,fn,known_errors):
  try:
   result=fn(page,record_id,record_source_key,source_url,storage)
   return result
  except Stop as exc:
   if exc.status not in ('error','blocked') or exc.code not in known_errors:
    raise
   detail=exc.detail if isinstance(exc.detail,dict) else {}
   return {'partial':True,'saved':int(detail.get('saved') or 0),
           'expected':detail.get('expected'),'found':detail.get('found'),
           'error':exc.code}

 gallery=run_scope('gallery',scan_gallery,gallery_errors)
 documents=run_scope('documents',scan_documents,document_errors)
 incomplete=[]
 for scope,result in (('gallery',gallery),('documents',documents)):
  if result.get('partial'):
   incomplete.append({'scope':scope,'expected':result.get('expected'),
                      'found':result.get('found'),'saved':result.get('saved',0),
                      'error':result.get('error') or 'incomplete'})
 if incomplete:
  detail={'stage':'media_scan','scopes':incomplete}
  code='gallery_scan_incomplete' if gallery.get('partial') else 'documents_scan_incomplete'
  raise Stop(code,'blocked',detail)
 print('Patient media scan: gallery=%s/%s documents=%s/%s' % (
  gallery.get('saved',0),gallery.get('expected',0),documents.get('saved',0),documents.get('expected',0)),flush=True)
 return {'gallery':gallery,'documents':documents}


_EHR_DIALOG_TARGETS=r"""(ehr, {main,visit})=>{
 const semantic='md-dialog,dialog[open],[role="dialog"]';
 const boundary=semantic+',.mt-panel';
 const visible=e=>{
  const r=e.getBoundingClientRect(),s=getComputedStyle(e);
  return r.width>0&&r.height>0&&s.visibility==='visible';
 };
 const x='.mt-panel-close';
 const close=x+',button[aria-label="Close" i],button[aria-label="بستن"]';
 if(main){
  const shell=ehr.closest(boundary);
  for(let root=ehr;root&&!root.matches('body,html');root=root.parentElement){
   const owned=[...root.querySelectorAll('.ehr-modal-header')].filter(h=>{
    const owner=h.closest(boundary);
    return visible(h)&&(!owner||owner.contains(ehr))&&
     (ehr.contains(h)||(!h.closest('.view-ehr-documents')&&(shell||h.parentElement===ehr.parentElement)));
   });
   if(owned.length){
    const controls=owned.length===1?[...owned[0].querySelectorAll(x)].filter(visible):[];
    return {dialog:ehr,control:controls.length===1?controls[0]:null};
   }
   if(root===shell)break;
  }
  return {dialog:ehr,control:null};
 }
 // Portals require explicit ownership from inside the active EHR.
 const portals=[ehr,...ehr.querySelectorAll('[aria-owns]')].filter(visible).flatMap(e=>
  (e.getAttribute('aria-owns')||'').split(/\s+/).filter(Boolean).map(id=>document.getElementById(id)));
 const dialogs=[...new Set([...ehr.querySelectorAll(semantic),...portals])].filter(d=>
  d&&d.matches(semantic)&&visible(d)&&!d.contains(ehr)&&!d.querySelector('.ehr-modal-header')&&
  (ehr.contains(d)||!d.closest('.view-ehr-documents')));
 const targets=dialogs.map(dialog=>{
  const controls=[...dialog.querySelectorAll(close+(visit?',button':''))].filter(c=>
   c.closest(semantic)===dialog&&visible(c)&&
   (c.matches(close)||(visit&&/^\s*بازگشت به تایم[\s‌]*لاین\s*$/.test(c.textContent))));
  const back=visit?controls.filter(c=>!c.matches(close)):[];
  return {dialog,controls:back.length?back:controls};
 }).filter(t=>t.controls.length||t.dialog.matches('md-dialog,dialog[open],[aria-modal="true"]'));
 // Select the innermost real dialog so duplicate wrappers cannot claim its control.
 const leaves=targets.filter(t=>!targets.some(o=>o!==t&&t.dialog.contains(o.dialog)));
 if(!leaves.length)return {};
 if(leaves.length!==1)return {dialog:leaves[0].dialog,control:null};
 const {dialog,controls}=leaves[0];
 return {dialog,control:controls.length===1?controls[0]:null};
}"""

def _dialog_diagnostics(dialog,control,code):
 try:
  details=dialog.evaluate("""(dialog,control)=>{
   const describe=e=>{
    if(!e)return null;
    const r=e.getBoundingClientRect(),s=getComputedStyle(e);
    const classes=['mt-panel','mt-panel-close','ehr-modal-header','view-ehr-documents','md-dialog-container','md-dialog-content'];
    const z=[];
    for(let p=e;p;p=p.parentElement){
     const n=getComputedStyle(p).zIndex;
     if(n!=='auto')z.push(Number(n));
    }
    return {tag:['DIV','SPAN','BUTTON','MD-DIALOG','DIALOG','SECTION','I','SVG'].includes(e.tagName)?e.tagName:'other',
     class:classes.filter(c=>e.classList.contains(c)),otherClassCount:[...e.classList].filter(c=>!classes.includes(c)).length,
     visibility:s.visibility,display:s.display,box:[r.x,r.y,r.width,r.height].map(Math.round),zIndex:z};
   };
   const r=control?.getBoundingClientRect();
   const hit=r?document.elementFromPoint(r.x+r.width/2,r.y+r.height/2):null;
   return {dialog:describe(dialog),control:describe(control),
    intercepted:hit?!control.contains(hit):null,hit:describe(hit)};
  }""",control)
 except Exception:
  details={}
 print('EHR dialog '+code+' '+json.dumps(details,separators=(',',':')),flush=True)


def _dismiss_dialog(dialog,control,code,deadline):
 if control:
  deadline.call(control.click)
  deadline.call(dialog.wait_for_element_state,'hidden')
  return
 _dialog_diagnostics(dialog,control,code)
 raise Stop(code)


def _close_ehr_target(ehr,*,main=False,visit=False,deadline=None,recovery=False):
 deadline=deadline or Readiness('patient_file_close' if main else 'nested_popup_close')
 target=deadline.call(ehr.evaluate_handle,_EHR_DIALOG_TARGETS,{'main':main,'visit':visit})
 dialog=target.get_property('dialog')
 control=target.get_property('control')
 try:
  if dialog.as_element() is None:return False
  action=control.as_element()
  if recovery:_assert_recovery_reader(dialog.as_element(),deadline)
  code=('record_file_close_unconfirmed' if action else 'record_file_close_ambiguous') if main else 'nested_dialog_close_unconfirmed'
  _dismiss_dialog(dialog.as_element(),action,code,deadline)
  return True
 finally:
  control.dispose()
  dialog.dispose()
  target.dispose()


def _dismiss_ehr_dialogs(page,*,visit=False):
 ehr=page.locator('.view-ehr-documents:visible')
 if not ehr.count():return False
 if ehr.count()!=1:raise Stop('record_file_panel_missing')
 dismissed=False
 for _ in range(12):
  if not _close_ehr_target(ehr,visit=visit):return dismissed
  dismissed=True
 raise Stop('nested_dialog_close_unconfirmed')


def _assert_recovery_reader(root,deadline):
 # Do not silently dismiss login/verification prompts, confirmation dialogs,
 # editors with unsaved changes, or a reader with an unconfirmed action.
 deadline.remaining()
 safe=root.evaluate(r"""r=>{
  const visible=e=>!!e.getClientRects().length&&getComputedStyle(e).visibility==='visible';
  const blocked='[role="alertdialog"],input[type="password"],input[autocomplete="one-time-code"],ng-otp-input,form.ng-dirty,ng-form.ng-dirty,[data-dirty="true"],[data-unsaved-changes="true"]';
  if(r.matches(blocked)||[...r.querySelectorAll(blocked)].some(visible))return false;
  const actions=[...r.querySelectorAll('button,[role="button"]')].filter(visible);
  return !actions.some(e=>/^(?:تایید|تأیید|بله|ذخیره تغییرات|تایید حذف|تأیید حذف|confirm|yes|save changes|delete)$/i.test((e.innerText||e.getAttribute('aria-label')||'').trim()));
 }""")
 deadline.remaining()
 if not safe:raise Stop('recovery_popup_requires_review','blocked')


def _close_profile_panel(profile,deadline):
 closer=profile.locator('.mt-panel-close:visible')
 if closer.count()!=1:raise Stop('profile_panel_changed')
 deadline.call(closer.click)
 deadline.call(profile.wait_for,state='hidden')


_FORM_READER = '.raven-sidebar.show:visible'
def _close_timeline_form(page,deadline):
 reader=page.locator(_FORM_READER).filter(has=page.locator('form-fill:visible'))
 if not reader.count():return False
 if reader.count()!=1:raise Stop('timeline_form_popup_ambiguous','blocked')
 _assert_recovery_reader(reader,deadline)
 close=reader.locator('.raven-sidebar-close:visible')
 if close.count()!=1:
  raise Stop('timeline_form_close_unconfirmed','blocked',{
   'stage':'record_recovery','reason':'close_control_count',
   'visible_close_count':close.count(),
   'all_close_count':reader.locator('.raven-sidebar-close').count(),
   'visible_form_count':reader.locator('form-fill:visible').count()})
 deadline.call(close.click)
 deadline.call(reader.wait_for,state='hidden')
 return True


_FORM_FIELDS_JS=r"""r=>{
 const vis=e=>!!e.getClientRects().length&&getComputedStyle(e).visibility==='visible';
 const body=r.closest('.raven-sidebarContent');
 if(body)body.scrollTop=body.scrollHeight;
 const groups=[...r.querySelectorAll('.formGen-items-cont')].filter(vis);
 const heads=[...r.querySelectorAll('h1,h2,h3,h4')].filter(vis).map(e=>e.innerText.trim());
 const rows=groups.flatMap(g=>[...g.children].filter(vis)).map(e=>{
  const labels=[...e.querySelectorAll('b.darkMustard')].filter(vis);
  if(labels.length!==1||[...e.querySelectorAll('input,textarea,select,img,canvas,[contenteditable="true"]')].some(vis))return null;
  const label=labels[0],parts=[];
  const tree=document.createTreeWalker(e,NodeFilter.SHOW_TEXT);
  while(tree.nextNode()){
   const node=tree.currentNode,p=node.parentElement;
   if(!p||!vis(p)||label.contains(p)||p.closest('script,style,[aria-hidden="true"]'))continue;
   if(p.closest('i.dscr')&&/^\s*\(?[-–—]?\)?\s*$/.test(p.closest('i.dscr').innerText.trim()))continue;
   const text=node.textContent.trim();
   if(text)parts.push(text);
  }
  return {label:label.innerText.trim(),answer:parts.join(' ').replace(/^\s*[:：]\s*/,'').trim()};
 });
 return {heads,rows};
}"""

def _structured_form_data(form,deadline):
 return deadline.call(form.evaluate,_FORM_FIELDS_JS)

def _admission(name):
 return re.sub(r'[\s‌]+','',normalize_form_name(name))=='فرمپذیرش'

def _admission_key(name):
 return re.sub(r'[\s‌]+',' ',clean(name)).rstrip(' ؟?：:').strip()

def _structured_form_fields(data,name,date=''):
 name=normalize_form_name(name)
 fields=[{'form_name':name,'field_name':'تاریخ ثبت فرم','field_value':date,'field_type':'date','is_meta':True}] if date else []
 seen=set()
 for order,row in enumerate(data['rows']):
  label=clean(row['label']).rstrip(':： ').strip()
  # Normalize punctuation the same way as the legacy text parser.
  label=re.sub(r'\s*؟$',' ؟',label)
  if not label or len(label)>160 or (label in seen and not _admission(name)) or len(row['answer'])>2000:raise Stop('timeline_form_field_unconfirmed','blocked')
  seen.add(label)
  fields.append({'form_name':name,'field_name':label,'field_value':normalize_form_answer(row['answer']),
     'field_type':'date' if 'تاریخ' in label else 'text','is_meta':False,'sort_order':order})
 return _merge_timeline_form_fields([],fields) if _admission(name) else fields

def _read_profile_structured_form(content,label):
 # Use the same DOM extractor for admission forms inside the full profile.
 form=content.locator('form-fill:visible')
 if not form.count():return None
 if form.count()!=1:raise Stop('profile_form_structure_unconfirmed','blocked')
 deadline=Readiness('profile_structured_form')
 checkbox=form.locator('.frmOnlyAnsweredCheckbox md-checkbox:visible')
 if checkbox.count()!=1:raise Stop('timeline_form_filter_unconfirmed','blocked')
 if deadline.call(checkbox.get_attribute,'aria-checked')=='true':deadline.call(checkbox.click)
 previous=None
 def ready():
  nonlocal previous
  if _busy(content) or deadline.call(checkbox.get_attribute,'aria-checked')!='false':return
  data=_structured_form_data(form,deadline)
  if not data or not data['rows'] or any(row is None for row in data['rows']):return
  if any(not row['label'] or '{{' in row['label']+row['answer'] for row in data['rows']):return
  if data!=previous:previous=data;return
  return data
 data=deadline.until(ready)
 return _structured_form_fields(data,label)


def _activate_timeline_control(control,deadline):
 # The reader restores content-visibility before returning its markers.
 # Scroll the date card first, then verify the exact marked control is visible.
 if control.count()!=1:raise Stop('timeline_not_ready')
 deadline.call(control.evaluate,"e=>e.closest('.ehr-date-card').scrollIntoView({block:'center',behavior:'instant'})")
 deadline.call(control.wait_for,state='visible')


def _read_timeline_form(ehr,item):
 page=ehr.page
 deadline=Readiness('timeline_form')
 if page.locator(_FORM_READER).count():raise Stop('timeline_form_popup_ambiguous','blocked')
 control=ehr.locator('[data-masiha-timeline-form="%d-%d"]'%(item['card_index'],item['form_index']))
 _activate_timeline_control(control,deadline)
 deadline.call(control.click)
 reader=page.locator(_FORM_READER).filter(has=page.locator('form-fill:visible'))
 deadline.call(reader.wait_for,state='visible')
 form=reader.locator('form-fill:visible')
 if form.count()!=1:raise Stop('timeline_form_structure_unconfirmed','blocked')
 checkbox=form.locator('.frmOnlyAnsweredCheckbox md-checkbox:visible')
 if checkbox.count()!=1:raise Stop('timeline_form_filter_unconfirmed','blocked')
 if deadline.call(checkbox.get_attribute,'aria-checked')=='true':
  deadline.call(checkbox.click)
 previous=None
 def ready():
  nonlocal previous
  if _busy(reader) or deadline.call(checkbox.get_attribute,'aria-checked')!='false':return
  # The entire rendered form exists in the scrollable DOM, including offscreen rows.
  # Scroll its actual container to the bottom to expose any lazy content.
  data=_structured_form_data(form,deadline)
  if not data or not data['rows'] or any(row is None for row in data['rows']):return
  if not any(normalize_form_name(h)==normalize_form_name(item['title']) for h in data['heads']):return
  if any(not row['label'] or '{{' in row['label']+row['answer'] for row in data['rows']):return
  if data!=previous:
   previous=data
   return
  return data
 data=deadline.until(ready)
 fields=_structured_form_fields(data,item['title'],item['date'])
 _close_timeline_form(page,Readiness('timeline_form_close'))
 print('Timeline form read: fields='+str(len(data['rows'])),flush=True)
 return fields


def _merge_timeline_form_fields(existing,added):
 # Native storage supports one submission per source record/template.
 # Keep distinct answers together. Unrelated templates keep their validation.
 admission={}
 for original in [*existing,*added]:
  if not _admission(original['form_name']):
   continue
  item=dict(original,form_name='فرم پذیرش')
  key=(bool(item.get('is_meta')),_admission_key(item['field_name']))
  if not key[1]:raise Stop('admission_form_review','blocked')
  value=item['field_value']
  if len(value)>2000:raise Stop('admission_form_review','blocked')
  if key[0]:
   if key[1]!='تاریخ ثبت فرم' or not normalize_jalali_date(value):raise Stop('admission_form_review','blocked')
   value=normalize_jalali_date(value)
  else:
   value=' | '.join(dict.fromkeys(v for v in map(normalize_form_answer,value.split(' | ')) if v))
  if key not in admission:
   item['field_value']=value
   admission[key]=item
  else:
   prior=admission[key];old=prior['field_value']
   if key[0]:prior['field_value']=max(old,value)
   else:
    combined=' | '.join(dict.fromkeys(v for v in (old.split(' | ')+value.split(' | ')) if v))
    if len(combined)>2000:raise Stop('admission_form_review','blocked')
    prior['field_value']=combined
    if ' | ' in combined:prior['field_type']='text'
 # Reapply the original strict merge for non-admission templates only.
 out=[x for x in existing if not _admission(x['form_name'])]+list(admission.values())
 for item in added:
  if _admission(item['form_name']):continue
  same=[x for x in out if x['form_name']==item['form_name'] and
        clean(x['field_name']).rstrip(':： ').strip()==clean(item['field_name']).rstrip(':： ').strip()]
  if len(same)>1:raise Stop('admission_form_review','blocked')
  if same:
   if same[0]['field_value']!=item['field_value']:
    if item.get('is_meta') and normalize_jalali_date(same[0]['field_value'])==normalize_jalali_date(item['field_value']):continue
    raise Stop('admission_form_review','blocked')
  else:out.append(item)
 return out


def _recover_reader_popups(page,deadline):
 # Scope closure to the verified application and a uniquely identified reader.
 # Owned nested dialogs first, then the main reader. Never click a global X.
 visible_block(page)
 if boghrat_host(page.url)!='app.boghrat.com':raise Stop('session_expired','blocked')
 profiles=page.locator('.mt-panel:visible').filter(has=page.get_by_role(
     'button',name='person اطلاعات شخصی',exact=True))
 ehr=page.locator('.view-ehr-documents:visible')
 if profiles.count()>1 or ehr.count()>1:raise Stop('recovery_popup_ambiguous','blocked')
 closed=False
 for _ in range(12):
  if _close_timeline_form(page,deadline):
   closed=True
   continue
  if ehr.count()==1:
   if _close_ehr_target(ehr,visit=True,deadline=deadline,recovery=True):
    closed=True
    continue
   _assert_recovery_reader(ehr,deadline)
   _close_ehr_target(ehr,main=True,deadline=deadline,recovery=True)
   closed=True
   continue
  if profiles.count()==1:
   profile=profiles.first
   if _close_ehr_target(profile,deadline=deadline,recovery=True):
    closed=True
    continue
   _assert_recovery_reader(profile,deadline)
   _close_profile_panel(profile,deadline)
   closed=True
   continue
  return closed
 raise Stop('recovery_popup_ambiguous','blocked')


def close_patient_file(page):
 ehr=page.locator('.view-ehr-documents:visible')
 if ehr.count()!=1:raise Stop('record_file_panel_missing')
 _dismiss_ehr_dialogs(page)
 _close_ehr_target(ehr,main=True)


RUN=0
_EMPTY_SECTION=re.compile(r'(?:هیچ\s+)?(?:موردی|مدرکی|فرمی|سابقه‌ای|اطلاعاتی)?\s*(?:یافت نشد|وجود ندارد|ثبت نشده(?: است)?)|بدون (?:مورد|سابقه)|no (?:records|results|items|data)(?: found)?|not found',re.I)
_DENIED_SECTION=re.compile(r'عدم دسترسی|اجازه دسترسی|اشتراک شما|access denied',re.I)
_SECTION_NAMES={
 'forms':r'فرم(?:[\s‌]*ها)?', 'medications':r'دارو(?:[\s‌]*ها)?',
 'treatment_plans':r'(?:طرح|برنامه)[\s‌]*درمان',
 'prescriptions':r'نسخه(?:[\s‌]*ها)?', 'services':r'خدمات',
 'treatment_history':r'سوابق[\s‌]*درمان', 'diagnoses':r'تشخیص(?:[\s‌]*ها)?',
 'notes':r'یادداشت(?:[\s‌]*ها)?',
 'chats':r'چت(?:[\s‌]*ها)?|گفت[\s‌]*و[\s‌]*گو(?:[\s‌]*ها)?|پیام(?:[\s‌]*ها)?',
}


def _timeout_location(exc):
 import traceback
 return ' > '.join(f'{frame.name}:{frame.lineno}' for frame in traceback.extract_tb(exc.__traceback__))


def _read_record_sections(root,page=None,*,scope='profile',status=None,report=None,targets=None,download=None,categories=None,structured_forms=None):
 from playwright.sync_api import TimeoutError as BrowserTimeout
 status={} if status is None else status
 report=report or (lambda stage,outcome:None)
 # Only activate navigation widgets and EHR filters. Labels on action buttons
 # such as adding a prescription or completing a form are not navigation.
 controls=root.locator('[role="tab"]:visible,md-tab-item:visible,button[aria-controls]:visible,'
                       'button[aria-selected]:visible,button[aria-pressed]:visible,button[aria-expanded]:visible,'
                       '.ehrFilterCont md-checkbox:visible')
 forms={};other={};links=[];incomplete=False
 discovered=set()
 for category,pattern in _SECTION_NAMES.items():
  if categories is not None and category not in categories:continue
  rx=re.compile(r'^\s*(?:[a-z_]+\s+)?(?:'+pattern+r')(?:\s*[:(]?\s*[0-9۰-۹٠-٩]+\s*\)?)?\s*$')
  if category=='forms':
   rx=re.compile(r'^\s*(?:assignment\s+)?فرم(?:[\s‌]*ها|\s+[^\n]{1,120})?\s*$',re.I)
  candidates=controls.filter(has_text=rx)
  if not candidates.count():
   # Preserve visibility of a legacy section whose button lacks evidence that
   # it opens a reader. The exact action is reviewed before it can be clicked.
   plain=root.locator('button:visible').filter(has_text=rx)
   stage=f'{scope}_{category}'
   if category=='forms' and categories=={'forms'} and plain.count():
    candidates=plain.filter(has_text=re.compile(r'فرم(?:‌|\s)+(?:پذیرش|تشکیل پرونده)'))
   if plain.count() and not candidates.count() and (targets is None or stage in targets):
    status[stage]='section_navigation_unconfirmed'
    discovered.add(stage)
    incomplete=True
    report(stage,status[stage])
  labels=list(dict.fromkeys(' '.join(label.split()) for label in candidates.all_inner_texts()))
  tabs=[]
  for label in labels:
   group=candidates.filter(has_text=re.compile(r'^\s*'+r'\s+'.join(map(re.escape,label.split()))+r'\s*$'))
   count=group.count() if scope=='profile' and category=='forms' and _admission(label) else 1
   tabs.extend((label,i,max(count,1)) for i in range(max(count,1)))
  for label,occurrence,total in tabs:
   if re.search(r'افزودن|ایجاد|ویرایش|جدید|حذف|ارسال|ثبت فرم|new|add|edit|delete|send',label,re.I):continue
   stage=f'{scope}_{category}'
   if category=='forms' and not re.fullmatch(r'فرم(?:[\s‌]*ها)?',label):
    stage+='_'+hashlib.sha256(label.encode()).hexdigest()[:10]
   if total>1:stage+='_'+str(occurrence+1)
   discovered.add(stage)
   if targets is not None and stage not in targets:continue
   matches=candidates.filter(has_text=re.compile(r'^\s*'+r'\s+'.join(map(re.escape,label.split()))+r'\s*$'))
   control=matches.nth(occurrence)
   require_running()
   report(stage,'started')
   deadline=Readiness(stage+'_tab')
   try:
    if matches.count()!=total:raise Stop('section_control_ambiguous')
    if page is not None and deadline.call(control.evaluate,"el=>el.matches('md-checkbox')"):
     label=deadline.call(control.locator('._md-label span').inner_text).strip()
     def count_ready():
      if _busy(root):return None
      count=_ehr_filter_count(page,label)
      return (count,) if count is not None else None
     if deadline.until(count_ready)[0]==0:
      status[stage]='empty'
      report(stage,'empty')
      continue
    target=deadline.call(control.get_attribute,'aria-controls')
    content=root.locator('[role="tabpanel"]:visible')
    if target:
     selector='[id='+json.dumps(target,ensure_ascii=False)+']:visible'
     content=root.locator(selector)
    # Boghrat legacy profile tabs use a selected tabBtnCont and render the
    # form inside mt-panel-body instead of a role=tabpanel.
    legacy_form=(scope=='profile' and category=='forms' and not target and
                 deadline.call(control.evaluate,"e=>!!e.closest('.tabBtnCont')"))
    if total>1 and not legacy_form and not target and control.get_attribute('aria-selected') is None:
     raise Stop('section_control_ambiguous')
    def legacy_selected():
     return control.count()==1 and control.evaluate(
       "e=>!!e.closest('.tabBtnCont.selected')",timeout=1000)
    active=any(deadline.call(control.get_attribute,attr)=='true' for attr in
               ('aria-selected','aria-expanded','aria-pressed','aria-checked'))
    if legacy_form:
     active=legacy_selected()
     content=root.locator('.mt-panel-body:visible')
    before=deadline.call(content.inner_text) if not active and content.count()==1 else None
    if not active:
     deadline.call(control.click)
     if total>1:
      deadline.until(lambda:matches.count()==total and not _busy(root) and
       (legacy_selected() if legacy_form else (content.count()==1 if target else control.get_attribute('aria-selected')=='true')))
      # Same-title tabs can display identical answers. Wait for rendering
      # and independently verify selection and structured fields.
      control.page.wait_for_timeout(350)
      before=None
    if not legacy_form and not target and content.count()!=1:
     # Filter checkboxes show existing timeline cards. Read the matching section
     # by its heading so other enabled filters cannot satisfy this section.
     headings=root.locator('h1:visible,h2:visible,h3:visible,h4:visible,[role="heading"]:visible').filter(has_text=rx)
     deadline.call(headings.first.wait_for,state='visible')
     content=headings.locator('..')
    file_errors=[]
    def visit_page(root,position):
     if structured_forms is not None and category=='forms' and scope=='profile':
      if total>1 and (matches.count()!=total or (legacy_form and not legacy_selected())):
       raise Stop('section_control_ambiguous')
      fields=_read_profile_structured_form(root,label)
      if total>1 and fields is None:
       from parser import extract_form_fields
       fields=extract_form_fields({label:root.inner_text()})
       if not any(not f.get('is_meta') for f in fields):raise Stop('profile_form_structure_unconfirmed','blocked')
      if fields is not None:
       name=normalize_form_name(label)
       if name in structured_forms:
        structured_forms[name]=_merge_timeline_form_fields(structured_forms[name],fields)
       else:structured_forms[name]=fields
     if download:file_errors.extend(download(root,stage,position))
    def section_ready(text):
     if not text.strip() or ' '.join(text.split())==label:return False
     if legacy_form:
      if not legacy_selected():return False
      headings=content.locator('h1:visible,h2:visible,h3:visible,h4:visible,[role="heading"]:visible')
      matching=sum(normalize_form_name(t)==normalize_form_name(label) for t in headings.all_inner_texts())
      return matching==1 or (not matching and _EMPTY_SECTION.fullmatch(text.strip()) is not None)
     return True
    def legacy_form_ready():
     if _busy(root) or content.count()!=1 or not content.is_visible():return None
     text=deadline.call(content.inner_text)
     # A blank answer represented by a dash is not a loading placeholder.
     if any(not re.fullmatch(r'[\s. …-]+',m.group()) for m in _PLACEHOLDER.finditer(text)):return None
     if text==before or not section_ready(text):return None
     return text
    first=deadline.until(legacy_form_ready if legacy_form else
     lambda:None if _busy(root) else _ready_text(content,deadline,previous=before,accept=section_ready))
    pages,section_links=_history_pages(content,min_chars=1,on_page=visit_page,first=first,stage=stage,accept=section_ready)
    body='\n\n'.join(pages).strip()
    if _DENIED_SECTION.search(body):raise Stop('section_access_unconfirmed')
    if _EMPTY_SECTION.fullmatch(body) and not section_links:
     outcome='empty'
    elif not body or ' '.join(body.split())==label:
     raise Stop('content_not_ready')
    else:
     destination=forms if category=='forms' else other
     if category=='forms' and _admission(label):
      if structured_forms is not None:
       from parser import extract_form_fields
       name=normalize_form_name(label)
       meta=[x for x in extract_form_fields({label:body}) if x.get('is_meta')]
       if name in structured_forms:
        structured_forms[name]=_merge_timeline_form_fields(structured_forms[name],meta)
      destination[label]='\n\n'.join(filter(None,[destination.get(label),body]))
     else:destination[label]=body
     links.extend(section_links)
     outcome=_scan_result(file_errors) or 'complete'
   except BrowserTimeout as exc:
    raise deadline.error from exc
   except Stop as exc:
    if exc.status!='error' or exc.code not in {'content_not_ready','history_pagination_unconfirmed',
      'section_control_ambiguous','section_control_missing','section_access_unconfirmed'}:raise
    outcome=exc.code
   status[stage]=outcome
   report(stage,outcome)
   incomplete |= outcome not in {'complete','empty'}
 if targets is not None:
  for stage in targets-discovered:
   if any(stage==f'{scope}_{category}' or stage.startswith(f'{scope}_{category}_')
          for category in _SECTION_NAMES):
    status[stage]='section_control_missing'
    report(stage,status[stage])
    incomplete=True
 return forms,other,links,incomplete


def _timeline_snapshot(ehr,history):
 from timeline_v2 import TIMELINE_JS, classify, scroll_timeline, select_all
 deadline=Readiness('timeline')
 deadline.until(lambda:select_all(ehr,deadline.call))
 previous=None
 stable_since=0
 def ready():
  nonlocal previous,stable_since
  # Walk the scroll container before materializing the entire timeline.
  if scroll_timeline(ehr,deadline.call):
   previous=None
   return
  snapshot=deadline.call(ehr.evaluate,TIMELINE_JS,False)
  if snapshot['pending'] or not snapshot['allSelected']:
   previous=None
   return
  result=classify(snapshot,history)
  if snapshot!=previous:
   previous=snapshot
   stable_since=time.monotonic()
   return
  if result['ready']:
   if deadline.call(ehr.evaluate,TIMELINE_JS,True)==snapshot:return result
   return
  issues=result['issues']
  if 'timeline_payment_type_unconfirmed' in issues:
   raise Stop('appointment_identity_conflict','blocked',result.get('details'))
  # Ownership checks are decisive only when loading and count checks have passed.
  if 'timeline_count_unconfirmed' in issues:return
  if 'timeline_attachment_ownership_unconfirmed' in issues:
   raise Stop('timeline_attachment_ownership_unconfirmed','blocked')
  if 'timeline_attachment_date_unconfirmed' in issues:
   raise Stop('timeline_attachment_date_unconfirmed','blocked')
  if 'timeline_appointment_identity_unconfirmed' in issues:
   # Angular may expose the card before its fingerprint binding is ready.
   # Do not accept an invalid code, but allow a bounded stabilization window.
   missing=any(d.get('reason') in {'missing_appointment_code','missing_appointment_date'} for d in result.get('details',()))
   if time.monotonic()-stable_since < (5 if missing else 2) and deadline.end-time.monotonic()>0.5:
    return
   raise Stop('appointment_identity_conflict','blocked',result.get('details'))
 return deadline.until(ready)


_ATTACHMENT_EVENT_MS=8000
_ATTACHMENT_BYTES_SECONDS=30
_ATTACHMENT_LIMIT=10*1024*1024

_SOURCE_DIALOGS=WeakKeyDictionary()


def _handle_source_dialog(dialog):
 handler=_SOURCE_DIALOGS.get(dialog.page)
 if handler is None:dialog.dismiss()
 else:handler(dialog)


def _guard_source_dialogs(page):
 # Playwright can auto-accept unhandled beforeunload prompts.
 if page not in _SOURCE_DIALOGS:
  _SOURCE_DIALOGS[page]=None
  page.on('dialog',_handle_source_dialog)


def _attachment_operation(method,*args):
 # Playwright's sync body/path APIs have no timeout. Bound their underlying
 # coroutine without interrupting the shared browser's event dispatcher.
 import asyncio
 return method.__self__._sync(asyncio.wait_for(
     getattr(method.__self__._impl_obj,method.__name__)(*args),_ATTACHMENT_BYTES_SECONDS))


def _attachment_url(url,source_url):
 if url.startswith(('blob:https://app.boghrat.com/','data:')):
  return
 try:normalized_media_url(url,source_url)
 except MediaError as exc:raise Stop(exc.code,'blocked') from exc


def _attachment_response(response,source_url):
 from email.message import Message
 for request in _redirect_chain(response.request):
  _attachment_url(request.url,source_url)
 if not response.ok or response.status==206:raise Stop('timeline_download_unconfirmed',detail={'reason':'http_response_unconfirmed'})
 size=response.headers.get('content-length','')
 if size.isascii() and size.isdecimal() and int(size)>_ATTACHMENT_LIMIT:
  raise Stop('media_file_too_large','blocked')
 headers=Message()
 headers['Content-Disposition']=response.headers.get('content-disposition','')
 name=headers.get_filename() or unquote(urlsplit(response.url).path.rsplit('/',1)[-1])
 data=_attachment_operation(response.body)
 # Full Chromium can expose its generated viewer HTML through the network
 # response API. Read the exact opened PDF URL in its own browser origin.
 if (response.headers.get('content-type','').split(';',1)[0].strip().lower()=='application/pdf'
     and re.search(rb"""<(?:iframe|embed)\b[^>]*type=['"]application/pdf['"][^>]*\binternalid=""",
                   data[:4096],re.I)):
  if response.request.method!='GET':raise Stop('timeline_download_unconfirmed',detail={'reason':'pdf_response_method_unconfirmed'})
  tab=response.request.frame.page
  encoded=_attachment_operation(tab.evaluate,r"""async ({url,max,timeout})=>{
   if(location.href.split('#')[0]!==url.split('#')[0])return null;
   const res=await fetch(url,{cache:'no-store',redirect:'error',signal:AbortSignal.timeout(timeout)});
   if(!res.ok||res.status===206||!res.body)return null;
   const reader=res.body.getReader(), chunks=[];
   let size=0;
   while(true){
    const {value,done}=await reader.read();
    if(done)break;
    size+=value.length;
    if(size>max){await reader.cancel();return null;}
    chunks.push(value);
   }
   return new Promise((resolve,reject)=>{
    const file=new FileReader();
    file.onload=()=>resolve(file.result.split(',',2)[1]);
    file.onerror=reject;
    file.readAsDataURL(new Blob(chunks));
   });
  }""",{'url':response.url,'max':_ATTACHMENT_LIMIT,'timeout':_ATTACHMENT_BYTES_SECONDS*1000})
  data=base64.b64decode(encoded) if encoded else b''
  if not data.startswith(b'%PDF-'):raise Stop('attachment_format_unconfirmed','blocked')
 return data,name


def _redirect_chain(request):
 while request:
  yield request
  request=request.redirected_from


def _stage_attachment(data,name,date,code,appointment_date,directory):
 from tempfile import NamedTemporaryFile
 if not data or len(data)>_ATTACHMENT_LIMIT:raise Stop('attachment_bytes_invalid','blocked')
 try:sniff_image_mime(data)
 except MediaError as exc:
  if not data.startswith((b'PK\x03\x04',b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1')):
   raise Stop('attachment_format_unconfirmed','blocked') from exc
 with NamedTemporaryFile(dir=directory,delete=False) as staged:
  staged.write(data)
 return {'temp_path':staged.name,'sha256':hashlib.sha256(data).hexdigest(),
         'name':name,'date':date,'code':code,'appointment_date':appointment_date}


def _direct_attachment(page,control,href,source_url):
 # Use only the exact visible href of a recognized attachment, never an
 # inferred URL or hidden API. GET does not navigate the reception tab.
 if not href.startswith('https://') or boghrat_host(page.url)!='app.boghrat.com':return None
 path=urlsplit(href).path
 if not control.evaluate(r'''e=>e.tagName==='A'&&!!e.getClientRects().length&&
    (e.hasAttribute('download')||e.hasAttribute('data-masiha-timeline-file')||/\.(pdf|jpe?g|png|webp|gif|tiff?|bmp|docx?|xlsx?|pptx?)$/i.test(new URL(e.href).pathname))'''):return None
 _attachment_url(href,source_url)
 from email.message import Message
 try:response=_fetch_approved_media(page,href,source_url)
 except Stop as exc:
  if exc.code in ('media_download_failed','media_http_error','media_not_found','media_access_denied','media_link_expired','media_signature_mismatch'):return None
  raise
 try:
  if response.status!=200:return None
  size=response.headers.get('content-length','')
  if size.isdecimal() and int(size)>_ATTACHMENT_LIMIT:raise Stop('media_file_too_large','blocked')
  data=response.body()
  if not data or len(data)>_ATTACHMENT_LIMIT:raise Stop('attachment_bytes_invalid','blocked')
  # HTML/XML error pages must not be staged as documents. Office containers
  # are recognized here only by signature; native PHP still verifies MIME.
  try:sniff_image_mime(data)
  except MediaError:
   if not data.startswith((b'PK\x03\x04',b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1')):return None
  headers=Message()
  headers['Content-Disposition']=response.headers.get('content-disposition','')
  name=headers.get_filename() or unquote(path.rsplit('/',1)[-1])
  return data,name
 finally:
  if hasattr(response,'dispose'):response.dispose()


def _attachment_payload(response,url):
 # Accept only actual document bytes; native storage performs independent MIME
 # validation. Do not treat an HTML login page or XML error as a document.
 from email.message import Message
 if response.status!=200:return None
 size=response.headers.get('content-length','')
 if size.isdecimal() and int(size)>_ATTACHMENT_LIMIT:raise Stop('media_file_too_large','blocked')
 data=response.body()
 if not data or len(data)>_ATTACHMENT_LIMIT:raise Stop('attachment_bytes_invalid','blocked')
 try:sniff_image_mime(data)
 except MediaError:
  if not data.startswith((b'PK\x03\x04',b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1')):return None
 headers=Message()
 headers['Content-Disposition']=response.headers.get('content-disposition','')
 name=headers.get_filename() or unquote(urlsplit(url).path.rsplit('/',1)[-1])
 return data,name or 'attachment'


def _capture_attachment_navigation(page,source_url,route,captured,errors):
 # Intercept only the real, main-frame GET initiated by the visible download
 # control. Keep the existing document by fulfilling the navigation with 204
 # after obtaining original bytes. No guessed URLs and no source writes.
 request=route.request
 try:owned=request.is_navigation_request() and request.frame==page.main_frame
 except Exception:owned=False
 if not owned or request.method!='GET' or not request.url.startswith('https://'):
  route.fallback();return
 if captured:
  route.abort();errors.append('timeline_download_unconfirmed');return
 response=None;followed=None;settled=False
 try:
  _attachment_url(request.url,source_url)
  response=route.fetch(max_redirects=0,timeout=12000)
  if response.status in (301,302,303,307,308):
   location=response.headers.get('location')
   if not location:raise Stop('media_redirect_missing_location','blocked')
   destination=normalized_media_url(urljoin(request.url,location),source_url)
   followed=_fetch_approved_media(page,destination,source_url)
  final=followed or response
  payload=_attachment_payload(final,final.url)
  if payload is None:
   # Do not intercept non-file responses as successes. Let the existing
   # verified restoration path handle normal navigation.
   route.fulfill(response=response);settled=True;return
  route.fulfill(status=204,body='');settled=True
  captured.append(payload)
  print('Attachment: navigation captured; chart retained',flush=True)
 except (Stop,MediaError) as exc:
  errors.append(exc.code)
 except Exception:
  errors.append('timeline_download_unconfirmed')
 finally:
  if not settled:
   try:route.abort()
   except Exception:pass
  for result in (followed,response):
   if result is not None:
    try:result.dispose()
    except Exception:pass


_SOURCE_EDIT_COUNTS_JS=r"""(r)=>{
 const doc=r.ownerDocument;
 const counts={file:0,checkbox:0,text:0,select:0,dirty:0,pagination:0};
 const pager=x=>{
  if(!x.matches('input.pg-directGo[type="text"]')||x.getAttribute('ng-enter')!=='set(ctrl.directGo)'||
     x.getAttribute('ng-model')!=='ctrl.directGo'||x.getAttribute('min')!=='1'||
     !/^[0-9]+$/.test(x.value)||!/^\d+$/.test(x.getAttribute('max')||''))return false;
  const side=x.getAttribute('ng-show');
  if(!['ctrl.leftDirect','ctrl.rightDirect'].includes(side))return false;
  const item=x.closest(side==='ctrl.leftDirect'?'li[ng-if="ctrl.moreLeft"]':'li[ng-if="ctrl.moreRight"]');
  const ul=item?.closest('ul');
  return !!ul&&ul.querySelectorAll('li[role="button"].active').length===1&&
    !x.closest('form,ng-form,.view-ehr-documents,form-fill,[contenteditable]');
 };
 for(const x of doc.querySelectorAll('input,textarea,select')){
  if(x.disabled||x.readOnly||!x.getClientRects().length)continue;
  if(x.matches('input[type=file]')){if(x.files.length)counts.file++;continue}
  if(x.matches('input[type=checkbox],input[type=radio]')){
   if(!x.closest('.ehrFilterCont')&&x.checked!==x.defaultChecked)counts.checkbox++;
   continue;
  }
  if(x.tagName==='SELECT'){
   if([...x.options].some(o=>o.selected!==o.defaultSelected)&&[...x.options].some(o=>o.defaultSelected))counts.select++;
   continue;
  }
  if(!x.matches('input[type=hidden],input[type=button],input[type=submit]')&&x.value!==x.defaultValue){
   if(pager(x))counts.pagination++;else counts.text++;
  }
 }
 counts.dirty=[...doc.querySelectorAll('form.ng-dirty,ng-form.ng-dirty,[data-dirty="true"],[data-unsaved-changes="true"],[contenteditable]:not([contenteditable="false"])')].filter(x=>x.getClientRects().length).length;
 return counts;
}"""

def source_edit_counts(page,deadline):
 counts=deadline.call(page.locator('body').evaluate,_SOURCE_EDIT_COUNTS_JS)
 if set(counts)!={'file','checkbox','text','select','dirty','pagination'} or any(type(v) is not int or v<0 for v in counts.values()):
  raise Stop('source_edit_state_unconfirmed','blocked')
 return counts

def assert_source_clean(page,deadline):
 counts=source_edit_counts(page,deadline)
 if any(v for k,v in counts.items() if k!='pagination'):
  print('Source edit guard: '+json.dumps(counts,separators=(',',':')),flush=True)
  raise Stop('attachment_source_edits_unconfirmed','blocked')
 if counts['pagination']:
  print('Source edit guard: verified navigation-only pagination input',flush=True)

def assert_safe_tab_replacement(page):
 # Preserve uncertain/edited source tabs. Never close them automatically.
 deadline=Readiness('tab_replacement_review')
 assert_source_clean(page,deadline)
 if page.locator('[role="alertdialog"]:visible').count():
  raise Stop('recovery_popup_requires_review','blocked')
 for reader in (
  page.locator('.mt-panel:visible').filter(has=page.get_by_role('button',name='person اطلاعات شخصی',exact=True)),
  page.locator('.view-ehr-documents:visible'),
  page.locator(_FORM_READER).filter(has=page.locator('form-fill:visible'))):
  if reader.count()>1:raise Stop('recovery_popup_ambiguous','blocked')
  if reader.count()==1:_assert_recovery_reader(reader,deadline)

def _timeline_file(page,control,date,code,source_url,directory,appointment_date='',*,restore,allow_undated=False):
 from playwright.sync_api import Error as BrowserError
 require_running()
 if not date and not allow_undated:raise Stop('attachment_date_unconfirmed','blocked')
 deadline=Readiness('attachment_control')
 deadline.call(control.scroll_into_view_if_needed)
 assert_source_clean(page,deadline)
 href,position=deadline.call(control.evaluate,r"""e=>{
  const position=[];
  for(let n=e;n;n=n.parentElement)position.push([n.scrollLeft,n.scrollTop]);
  return [e.tagName==='A'?e.href:'',[position,scrollX,scrollY]];
 }""")
 if href and not href.startswith('javascript:') and href.split('#')[0]!=page.url.split('#')[0]:
  _attachment_url(href,source_url)
  direct=_direct_attachment(page,control,href,source_url)
  if direct is not None:
   print('Attachment: direct visible link; chart retained',flush=True)
   return _stage_attachment(*direct,date,code,appointment_date,directory)

 context=page.context
 downloads=[];responses=[];popups=[];navigations=[];captured=[];capture_errors=[]
 left=False
 waiting=True
 unexpected_dialog=False
 until=time.monotonic()+_ATTACHMENT_EVENT_MS/1000
 def dialog(d):
  nonlocal left,unexpected_dialog
  if d.type=='beforeunload' and waiting and not left and not unexpected_dialog and time.monotonic()<until:
   left=True
   d.accept()
  else:
   unexpected_dialog=True
   d.dismiss()

 def navigation(frame):
  if frame==page.main_frame:navigations.append(frame.url)

 def response_received(response):
  if response.request.is_navigation_request() and not 300<=response.status<400:
   responses.append(response)

 def downloaded(download):
  downloads.append(download)

 def popup(tab):
  popups.append(tab)
  tab.on('download',downloaded)
  tab.on('dialog',_handle_source_dialog)

 scope=((page,'download',downloaded),
        (page,'popup',popup),(page,'framenavigated',navigation),
        (context,'response',response_received))
 _guard_source_dialogs(page)
 for emitter,event,listener in scope:emitter.on(event,listener)
 _SOURCE_DIALOGS[page]=dialog
 def capture_route(route):
  _capture_attachment_navigation(page,source_url,route,captured,capture_errors)
 page.route('**/*',capture_route)
 try:
  assert_source_clean(page,Readiness('attachment_source_guard'))
  control.click(timeout=min(5000,_ATTACHMENT_EVENT_MS),no_wait_after=True)
  def completed():
   if capture_errors:raise Stop(capture_errors[0],'blocked',detail={'reason':'navigation_capture_unconfirmed'} if capture_errors[0]=='timeline_download_unconfirmed' else None)
   if unexpected_dialog or len(downloads)>1 or len(popups)>1 or len(captured)>1:
    raise Stop('timeline_download_unconfirmed','blocked',detail={'reason':'unexpected_download_dialog' if unexpected_dialog else 'multiple_download_signals'})
   if captured:return None,None
   if downloads:return downloads[0],None
   for response in responses:
    try:frame=response.request.frame
    except BrowserError:continue
    if frame.page in [page,*popups] and frame==frame.page.main_frame:
     if (frame.page==page and navigations or frame.page in popups) and frame.url.split('#')[0]==response.url.split('#')[0]:
      return None,response
   return None
  while not (outcome:=completed()):
   if time.monotonic()>=until:raise Stop('timeline_download_unconfirmed',detail={'reason':'download_event_timeout'})
   page.wait_for_timeout(40)
  waiting=False
  download,response=outcome
  if captured:
   data,name=captured[0]
  elif download:
   try:
    _attachment_url(download.url,source_url)
    path=_attachment_operation(download.path)
    with path.open('rb') as original:
     data=original.read(_ATTACHMENT_LIMIT+1)
    if len(data)>_ATTACHMENT_LIMIT:raise Stop('media_file_too_large','blocked')
    name=download.suggested_filename
   except TimeoutError:
    _attachment_operation(download.cancel)
    raise
   finally:
    _attachment_operation(download.delete)
  else:
   data,name=_attachment_response(response,source_url)
  if unexpected_dialog or len(downloads)>1 or len(popups)>1 or len(captured)>1:
   raise Stop('timeline_download_unconfirmed','blocked',detail={'reason':'unexpected_download_dialog' if unexpected_dialog else 'multiple_download_signals'})
 except (BrowserError,TimeoutError,OSError) as exc:
  if browser_fault_kind(exc) in ('transport','target_closed'):raise
  raise Stop('timeline_download_unconfirmed',detail={'reason':'download_operation_timeout' if isinstance(exc,TimeoutError) else 'download_operation_error'}) from exc
 finally:
  page.unroute('**/*',capture_route)
  _SOURCE_DIALOGS[page]=None
  for emitter,event,listener in scope:emitter.remove_listener(event,listener)
  for tab in popups:
   tab.remove_listener('download',downloaded)
   if not tab.is_closed():tab.close()
  if navigations:
   print('Attachment: main tab navigated; restoring verified chart',flush=True)
   try:restore(position)
   except ReadinessTimeout as exc:
    # Preserve the fact that a verified chart was interrupted by a download.
    # Treat this as a record-specific failure, not a fresh global page timeout.
    failure=ReadinessTimeout('attachment_restore_'+exc.stage,exc.number,exc.index)
    failure.local_retry_exhausted=True
    raise failure from exc
  if popups or navigations:page.bring_to_front()

 # Native PHP independently verifies SHA-256, MIME and ownership.
 return _stage_attachment(data,name,date,code,appointment_date,directory)


def _attachment_markers(controls,*,timeline=False):
 return controls.evaluate_all("""(controls,timeline)=>controls.map(e=>[
  timeline?e.textContent:e.innerText,e.title,e.getAttribute('aria-label'),e.getAttribute('download'),
  e.tagName==='A'&&!/^(?:blob|data|javascript):/.test(e.href)?new URL(e.href).pathname:''
 ])""",timeline)


def _restore_attachment_position(locator,position):
 deadline=Readiness('timeline_position')
 restored=deadline.call(locator.evaluate,"""(e,[positions,x,y])=>{
  const nodes=[];
  for(let n=e;n;n=n.parentElement)nodes.push(n);
  if(nodes.length!==positions.length)return false;
  nodes.forEach((n,i)=>n.scrollTo({left:positions[i][0],top:positions[i][1],behavior:'instant'}));
  window.scrollTo({left:x,top:y,behavior:'instant'});
  return nodes.every((n,i)=>Math.abs(n.scrollLeft-positions[i][0])<1&&
    Math.abs(n.scrollTop-positions[i][1])<1)&&Math.abs(scrollX-x)<1&&Math.abs(scrollY-y)<1;
 }""",position)
 if not restored:raise Stop('timeline_position_unconfirmed','blocked')


def import_record(page,c,storage,number,index,cells,revisit,review=None,proof=None,expected_page=None,prepared_profile=None):
 from tempfile import TemporaryDirectory
 from timeline_v2 import merge_appointments, validate_history_finance, goods_sales_from_history
 key,_,national,mobile=row_identity(cells)
 proof=proof or review
 if not (national or mobile or (proof and proof.get('profile'))):raise Stop('patient_identity_conflict','blocked')
 report=lambda stage,outcome:progress(f'{stage} {outcome}',number,index)
 pending=storage/'importer'/'media'/'tmp'
 pending.mkdir(mode=0o700,parents=True,exist_ok=True)
 with TemporaryDirectory(dir=pending,prefix='timeline-') as staged:
  files=[]
  patient_page=_page_snapshot(page)
  if expected_page is not None and patient_page!=expected_page:
   raise Stop('list_changed_resume_review','blocked')
  verified_row=None
  source_id_proof=proof if proof and proof.get('source_id') else None
  if source_id_proof:
   from source_id_worker import check_row,check_panel
   # Use the verified account-bound row ID, independently of contact fields.
   import sys
   module=sys.modules[__name__]

  def assert_list():
   require_running()
   if page_number(page)!=number or _page_snapshot(page)!=patient_page:raise Stop('list_changed_resume_review','blocked')
   if source_id_proof:check_row(module,page,index,source_id_proof)

  def bind_row():
   nonlocal verified_row
   assert_list()
   marker=uuid.uuid4().hex
   patient_rows(page).nth(index).evaluate(
    "(row, marker) => row.setAttribute('data-masiha-verified-row', marker)",marker)
   verified_row=patient_rows(page).and_(page.locator(f'[data-masiha-verified-row="{marker}"]'))
   if verified_row.count()!=1:raise Stop('list_changed_resume_review','blocked')
   return verified_row

  def verify_open_profile(p,personal):
   if source_id_proof:check_panel(module,p,source_id_proof['source_id'])
   _verify_profile_header(_profile_header(p),row_identity(cells)[1])
   profile=extract_profile(personal)
   if proof and proof.get('profile'):
    if _mobile_profile(personal,cells)!=proof['profile']:
     raise Stop('profile_identity_mismatch','blocked')
   elif not ((national and profile['national_id']==national) or
             (not national and mobile and profile['mobile']==mobile)):
    raise Stop('patient_identity_conflict','blocked')
   return p,personal

  def verified_profile():
   assert_list()
   row_args={'row':bind_row()} if proof else {}
   p,personal,_=_read_profile_tabs(page,index,cells,open_history=False,complete_menu=True,**row_args)
   return verify_open_profile(p,personal)

  def restore_list():
   require_running()
   if not _open_reception(page,c,allow_login_redirect=True):raise Stop('session_expired','blocked')
   return_to_page(page,number)

  def file_row():
   if source_id_proof:check_row(module,page,index,source_id_proof)
   row=patient_rows(page).nth(index)
   if verified_row is None:return row
   if row.and_(verified_row).count()!=1:raise Stop('list_changed_resume_review','blocked')
   return verified_row

  if prepared_profile is not None:
   # The live ID worker opened and verified this exact profile. Reuse it,
   # checking its bound row, source ID and profile hash before extracting.
   if not source_id_proof:raise Stop('source_id_unconfirmed','blocked')
   assert_list()
   p,personal,marker=prepared_profile
   if not re.fullmatch(r'[a-f0-9]{32}',marker):raise Stop('source_id_unconfirmed','blocked')
   verified_row=patient_rows(page).and_(page.locator(f'[data-masiha-verified-row="{marker}"]'))
   if verified_row.count()!=1 or patient_rows(page).nth(index).and_(verified_row).count()!=1:
    raise Stop('list_changed_resume_review','blocked')
   verify_open_profile(p,personal)
  else:
   p,personal=verified_profile()
  require_running()
  profile_photo=_stage_profile_photo(page,p,c['source_url'],staged)
  if profile_photo.get('status')=='warning':
   raise Stop(profile_photo.get('code') or 'profile_photo_download')
  history_first=_profile_tab(p,'سوابق ویزیت و پرداخت','history')
  for name in ['نمایش بدهی لحظه ای','نمایش جزئیات']:
   box=p.get_by_role('checkbox',name=name,exact=True)
   if box.count()==1 and box.is_visible() and box.get_attribute('aria-checked')!='true':
    deadline=Readiness('history_balance_filter' if 'بدهی' in name else 'history_details_filter')
    before=deadline.call(p.inner_text)
    deadline.call(box.click)
    history_first=_history_filter_text(p,box,before,deadline)
  pages,_=_history_pages(p,first=history_first,accept=_history_ready,transform=_typed_history_text)
  history='\n\n'.join(pages)
  if _DENIED_SECTION.search(history):raise Stop('section_access_unconfirmed')
  class FormNavigated(Exception):
   pass

  form_pages={}
  form_files=set()
  def download_form(root,stage,position):
   controls=root.locator('a[download]:visible,button[aria-label*="دانلود"]:visible,button[title*="دانلود"]:visible')
   controls=controls.or_(root.locator('a[href]:visible,button:visible').filter(
    has_text=re.compile(r'دانلود|download',re.I)))
   text=root.inner_text()
   markers=_attachment_markers(controls)
   form_key=(stage,position)
   seen_form_pages.add(form_key)
   if form_pages.setdefault(form_key,(text,markers))!=(text,markers):
    raise Stop('profile_sections_unconfirmed','blocked')
   navigated=False
   def restore_form(_):
    nonlocal p,navigated
    restore_list()
    p,_=verified_profile()
    navigated=True
   for file_index,control in enumerate(controls.all()):
    file_key=(*form_key,file_index)
    if file_key in form_files:continue
    dates={normalize_jalali_date(d) for d in re.findall(
     r'[0-9۰-۹٠-٩]{4}\s*[/.-]\s*[0-9۰-۹٠-٩]{1,2}\s*[/.-]\s*[0-9۰-۹٠-٩]{1,2}',text)}
    date=next(iter(dates)) if len(dates)==1 else ''
    file=_timeline_file(page,control,date,'',c['source_url'],staged,restore=restore_form,allow_undated=not date)
    if not date:file['assignment_basis']='latest_patient_appointment_policy'
    files.append(file)
    form_files.add(file_key)
    if navigated:raise FormNavigated
   return []

  while True:
   structured_forms={}
   seen_form_pages=set()
   try:
    forms,_,_,incomplete=_read_record_sections(p,scope='profile',status={},report=report,download=download_form,categories={'forms'},structured_forms=structured_forms)
    break
   except FormNavigated:
    continue
  if incomplete or seen_form_pages!=form_pages.keys():raise Stop('profile_sections_unconfirmed')
  record=record_from_dom(cells,personal,history,[],number,index,c['source_url'],forms=forms,verified_only=True)
  # Retain form date metadata from the profile, but replace flattened
  # answer text with the verified field-by-field DOM extraction where present.
  if structured_forms:
   record['form_fields']=[x for x in record['form_fields'] if x.get('is_meta') or x['form_name'] not in structured_forms]
   for fields in structured_forms.values():
    record['form_fields']=_merge_timeline_form_fields(record['form_fields'],fields)
  record['form_fields']=_merge_timeline_form_fields(record['form_fields'],[])
  summary=record['history_summary']
  if not summary['events'] and not summary['financial_lines'] and not _EMPTY_SECTION.search(history):
   raise Stop('content_not_ready')
  if source_id_proof:check_panel(module,p,source_id_proof['source_id'])
  _close_verified_profile(page,p,index,cells)
  _open_patient_file(page,file_row())
  ehr=page.locator('.view-ehr-documents:visible')
  if source_id_proof:check_panel(module,ehr,source_id_proof['source_id'])
  result=_timeline_snapshot(ehr,summary['events'])
  for item in result.get('observations',()):
   _clinical_diagnostic(item['reason'],'timeline',item['card_type'],
                        **{k:v for k,v in item.items() if isinstance(v,int)})
  repeats=sum(event.get('code_representations',0)>1 and not event.get('appointment_code_conflict')
              for event in summary['events'])
  if repeats:_clinical_diagnostic('duplicate_code_representation','history','appointment',card_count=repeats)
  for item in result.get('forms',[]):
   for form_attempt in range(3):
    try:
     if source_id_proof:check_panel(module,ehr,source_id_proof['source_id'])
     added=_read_timeline_form(ehr,item)
     break
    except ReadinessTimeout as exc:
     if not source_id_proof or exc.stage!='timeline_form':raise
     if form_attempt==2:
      exc.local_retry_exhausted=True
      raise
     # Recover only the recognized read-only nested form, never a confirmation
     # or editor; leave the already verified chart and other extracted data open.
     visible_block(page)
     if page.locator(_FORM_READER).count() and not _close_timeline_form(page,Readiness('timeline_form_close')):
      raise Stop('timeline_form_close_unconfirmed','blocked')
     wait_to_retry()
     check_panel(module,ehr,source_id_proof['source_id'])
     if _timeline_snapshot(ehr,summary['events'])!=result:
      raise Stop('timeline_position_unconfirmed','blocked')
     print('Timeline form local retry: attempt='+str(form_attempt+2),flush=True)
   record['form_fields']=_merge_timeline_form_fields(record['form_fields'],added)
  controls=ehr.locator('[data-masiha-timeline-file]')
  markers=_attachment_markers(controls,timeline=True)
  try:
   appointments=merge_appointments(summary['events'],result['appointments'])
  except ValueError as exc:
   raise Stop(str(exc),'blocked',getattr(exc,'detail',None)) from exc
  history_finance_mismatch=False
  history_finance_detail={}
  try:validate_history_finance(summary, appointments)
  except ValueError as exc:
   if str(exc)!='financial_reconciliation_review':raise
   history_finance_mismatch=True
   history_finance_detail=getattr(exc,'detail',{})
  # Explicitly owned visit attachments first, then date-based assignments.
  # The same bytes already obtained for a verified visit must not get a
  # second, inferred visit association on that date.
  priority={'explicit':0,'single_appointment':1,'last_appointment_policy':2,'latest_patient_appointment_policy':4}
  explicit_files=set()
  for item in sorted(result['items'],key=lambda x:priority.get(x.get('assignment_basis'),3)):
   locator=ehr.locator('[data-masiha-timeline-file="%d-%d-%d"]' %
                       (item['card_index'],item['section_index'],item['file_index']))
   if locator.count()!=1:raise Stop('timeline_not_ready')
   def restore_timeline(position):
    restore_list()
    if source_id_proof:
     # On actual same-tab navigation, rebind the visible row by source ID and
     # verify the reopened EHR instead of revisiting unrelated profile tabs.
     bind_row()
    else:
     restored_profile,_=verified_profile()
     _close_verified_profile(page,restored_profile,index,cells)
    _open_patient_file(page,file_row())
    if source_id_proof:check_panel(module,ehr,source_id_proof['source_id'])
    if (_timeline_snapshot(ehr,summary['events'])!=result or
        _attachment_markers(controls,timeline=True)!=markers or locator.count()!=1):
     raise Stop('timeline_position_unconfirmed','blocked')
    _restore_attachment_position(locator,position)
   for attachment_attempt in range(3):
    try:
     _activate_timeline_control(locator,Readiness('attachment_control'))
     file=_timeline_file(page,locator,item['date'],item['appointment_code'],
                         c['source_url'],staged,item['appointment_date'],restore=restore_timeline,
                         allow_undated=item['assignment_basis']=='latest_patient_appointment_policy')
     break
    except (ReadinessTimeout,Stop) as exc:
     if not source_id_proof or getattr(exc,'local_retry_exhausted',False):raise
     if not (isinstance(exc,ReadinessTimeout) or _can_retry_record(exc)):raise
     # Only retry while the same chart, list and attachment control remain proven.
     # An unsafe or failed restoration is queued, not silently skipped.
     try:
      check_panel(module,ehr,source_id_proof['source_id'])
      assert_list()
      if locator.count()!=1 or _attachment_markers(controls,timeline=True)!=markers:
       raise Stop('timeline_position_unconfirmed','blocked')
     except Stop as verify_error:
      if verify_error.code in ('operator_pause','session_expired'):raise
      failure=ReadinessTimeout('attachment_position_unconfirmed',number,index)
      failure.local_retry_exhausted=True
      raise failure from exc
     if attachment_attempt==2:
      failure=ReadinessTimeout('attachment_download_exhausted',number,index)
      failure.local_retry_exhausted=True
      raise failure from exc
     print('Attachment local retry: attempt='+str(attachment_attempt+2),flush=True)
     wait_to_retry()
   content_key=(file['sha256'],item['date'],item['appointment_date'])
   basis=item.get('assignment_basis')
   file['assignment_basis']=basis or 'source_general'
   if basis=='latest_patient_appointment_policy':
    print('Attachment assignment: latest patient appointment policy; source date preserved if known',flush=True)
   if basis=='last_appointment_policy':
    if content_key in explicit_files:continue
    print('Attachment assignment: last verified appointment of day',flush=True)
   elif basis=='explicit':
    explicit_files.add(content_key)
   files.append(file)
  if source_id_proof:check_panel(module,ehr,source_id_proof['source_id'])
  close_patient_file(page)
  if verified_row is not None:
   original_row=file_row()
   if not source_id_proof:
    # Legacy contact-based matching still needs its previous final check.
    verified,personal_after,_=_read_profile_tabs(page,index,cells,open_history=False,complete_menu=True,row=original_row)
    _close_verified_profile(page,verified,index,cells)
    if proof.get('profile')!=_mobile_profile(personal_after,cells):
     raise Stop('profile_identity_mismatch','blocked')
    file_row()
   else:
    # EHR identity has just been checked; the same bound source row and
    # unchanged list are required before the account-scoped write.
    assert_list()
   original_row.evaluate("(row) => row.removeAttribute('data-masiha-verified-row')")
  require_running()
  if page_number(page)!=number or _page_snapshot(page)!=patient_page:
   raise Stop('list_changed_resume_review','blocked')
  identity={field:record[field] for field in ('source_key','name','national_id','mobile','profile','page','row')}
  review_args={}
  if proof and proof.get('profile'):
   verified=proof['profile']
   identity.update(source_key=proof['canonical'],national_id=verified['national'],mobile=verified['mobile'])
   identity['profile'].update(national_id=verified['national'],mobile=verified['mobile'],mobile_secondary=verified.get('mobile_secondary',''))
  if source_id_proof:
   check_row(module,page,index,source_id_proof)
   review_args['source_id_proof']={'source_id':source_id_proof['source_id'],'row_hash':source_id_proof['row_hash']}
  elif proof and 'row_hash' in proof:
   review_args['identity_observation']={'row_hash':proof['row_hash'],'source_key':proof['row_key']}
  if review:
   identity.update(source_key=review['canonical'],national_id=review['national'])
   review_args['identity_review']={field:review[field] for field in ('source_key','revision','version','row_key')}
  saved=bridge('timeline_save',run_id=RUN,identity=identity,appointments=appointments,
               goods_sales=goods_sales_from_history(summary['events']),
               transactions=summary['transactions'],snapshot=summary['financial_summary'],
               forms=record['form_fields'],files=files,revisit=revisit,profile_photo=profile_photo,
               history_finance_mismatch=history_finance_mismatch,history_finance_detail=history_finance_detail,**review_args)
  if saved.get('stop'):raise Stop('operator_pause','paused')
  finance_pending=bool(saved.get('finance_pending'))
  if finance_pending:
   diagnostic=saved.get('diagnostic','')
   ref=saved.get('case_ref','')
   if re.fullmatch(r'finance_[a-z_]+',diagnostic) and re.fullmatch(r'[a-f0-9]{32}',ref):
    print(f'Importer finance review case={ref} code={diagnostic}',flush=True)
  elif not saved.get('ok'):
   error=saved.get('error','local_storage_error')
   if error=='timeline_write_retry':raise Stop(error)
   raise Stop(error,'blocked',saved.get('detail') or ({'reason':saved['diagnostic']} if saved.get('diagnostic') else None))

  if source_id_proof:
   record_id=int(saved.get('record_id') or 0)
   if record_id<1:raise Stop('media_record_mapping_missing','blocked')
   # timelineSave has committed the verified patient/source-ID binding. Reopen
   # the exact row only for the two independent media areas, then close it
   # before the checkpoint can become complete.
   assert_list()
   bound_row=bind_row()
   _open_patient_file(page,bound_row)
   try:
    media_ehr=page.locator('.view-ehr-documents:visible')
    check_panel(module,media_ehr,source_id_proof['source_id'])
    scan_patient_media(page,record_id,identity['source_key'],c['source_url'],staged)
   finally:
    close_patient_file(page)
    if verified_row is not None:
     try:verified_row.evaluate("row=>row.removeAttribute('data-masiha-verified-row')")
     except Exception:pass
   assert_list()
   if not finance_pending:
    checkpoint('checkpoint_finish',identity['source_key'],number,index,revisit,
               new_record=bool(saved.get('new_record')))
  if finance_pending:return 'finance_review_pending'
  return ''


_RETRYABLE_RECORD_ERRORS={
 'profile_panel_changed','profile_tab_ambiguous','content_not_ready','timeline_not_ready',
 'timeline_download_unconfirmed','timeline_write_retry','profile_sections_unconfirmed','record_file_close_unconfirmed',
 'record_file_panel_missing','record_menu_action_unconfirmed','nested_dialog_close_unconfirmed','record_file_close_ambiguous',
 'history_pagination_unconfirmed','section_access_unconfirmed',
}


def _can_retry_record(exc):
 return exc.status=='error' and (exc.code in _RETRYABLE_RECORD_ERRORS or _recoverable_media_error(exc))


def require_running(previous=None):
 state=bridge('state',run_id=RUN,**({'previous_key':previous} if previous else {}))
 if state['run']['status']!='running':
  raise Stop('operator_pause','paused')
 if previous and not state.get('previous_exists'):
  raise Stop('previous_patient_unlinked','blocked')


def wait_to_retry():
 deadline=time.monotonic()+5
 while True:
  require_running()
  remaining=deadline-time.monotonic()
  if remaining<=0:return
  time.sleep(min(1,remaining))


def return_to_page(page,number):
 try:turn_page(page,number)
 except Stop as exc:
  if exc.code!='end_of_list':raise
  raise Stop('list_changed_resume_review') from exc


def verify_previous(page,number,index,previous):
 if index:
  actual=row_identity(_row_cells(page,index-1))[0]
 elif number>1:
  turn_page(page,number-1)
  actual=row_identity(_row_cells(page,patient_rows(page).count()-1))[0]
  return_to_page(page,number)
 else:
  actual=None
 if actual!=previous:raise Stop('list_changed_resume_review')
 require_running(actual)


def progress(action,number,index=None):
 row=f' row={index+1}' if index is not None else ''
 print(f'Importer {action} page={number}{row}',flush=True)


def _validate_target(page,number,index,key,previous,expected_page):
 if boghrat_host(page.url)!='app.boghrat.com':raise Stop('session_expired','blocked')
 visible_block(page)
 if isinstance(previous,tuple):
  prior_page,prior_row,prior_snapshot,prior_key=previous
  if prior_page!=number:return_to_page(page,prior_page)
  if page_number(page)!=prior_page or _page_snapshot(page)!=prior_snapshot or prior_row>=len(prior_snapshot):
   raise Stop('list_changed_resume_review')
  require_running(prior_key)
  if prior_page!=number:return_to_page(page,number)
 elif previous is False:
  require_running()
 else:
  verify_previous(page,number,index,previous)
 cells=_row_cells(page,index)
 if row_identity(cells)[0]!=key:raise Stop('list_changed_resume_review')
 if expected_page is not None and (page_number(page)!=number or _page_snapshot(page)!=expected_page):
  raise Stop('list_changed_resume_review')
 return cells


_STRUCTURAL_FAILURES={}

def run_record(page,c,storage,number,index,key,revisit=False,previous=None,expected_page=None,repair=False,review=None,proof=None):
 # Retry the exact verified row; retain the pending/incomplete checkpoint.
 # Do not retry a manual pause, identity/finance review, login or access block.
 for attempt in range(4):
  try:
   return _run_record_once(page,c,storage,number,index,key,revisit,previous,expected_page,repair,review,proof)
  except ReadinessTimeout as exc:
   if attempt==3:
    exc.retry_exhausted=True
    raise
   progress('automatic retry in 5s '+exc.stage,number,index)
   wait_to_retry()
   require_running()
   if not _open_reception(page,c,allow_login_redirect=True):raise Stop('session_expired','blocked')
   return_to_page(page,number)
   _check_snapshot(page,{number:expected_page},number) if expected_page is not None else None
   # checkpoint_begin is idempotent for a pending or incomplete record.
   # Repair mode cannot reset an already committed counted record.

def _run_record_once(page,c,storage,number,index,key,revisit=False,previous=None,expected_page=None,repair=False,review=None,proof=None):
 from playwright.sync_api import TimeoutError as BrowserTimeout
 global _LOCATION
 _LOCATION=(number,index)
 for attempt in range(2):
  progress('checking predecessor',number,index)
  raw_key=(proof or review or {}).get('row_key',key)
  cells=_validate_target(page,number,index,raw_key,previous,expected_page)
  if not attempt:checkpoint('checkpoint_begin',key,number,index,revisit,repair=repair)
  waited=False
  while True:
   quota=bridge('reserve',run_id=RUN,source_key=key)
   if quota.get('ok'):break
   if quota.get('limit'):raise Stop('total_limit','limit')
   if quota.get('stop'):raise Stop('run_stopped','paused')
   waited=True
   time.sleep(1)
  if waited:cells=_validate_target(page,number,index,raw_key,previous,expected_page)
  progress('retrying' if attempt else 'extracting',number,index)
  try:
   error=import_record(page,c,storage,number,index,cells,revisit,**({'review':review or proof} if review or (proof and proof.get('source_key')) else {}),
                       **({'proof':proof,'expected_page':expected_page} if proof else {}))
  except BrowserTimeout as exc:
   raise ReadinessTimeout('browser_'+_timeout_location(exc),number,index) from exc
  except Stop as exc:
   if exc.code in _IDENTITY_FAILURES or not _can_retry_record(exc):
    if exc.status=='paused' or isinstance(exc,ReadinessTimeout):raise
    checkpoint('checkpoint_finish',key,number,index,revisit,exc.code)
    raise
   error=exc.code
  if error=='finance_review_pending':return
  if not error or error in {'patient_identity_conflict','appointment_identity_conflict'}:break
  if not attempt:
   progress('waiting to retry',number,index)
   wait_to_retry()
  else:
   finish_record(key,number,index,revisit,error)
   structural=error.startswith('section_') and error.endswith(('browser_timeout','content_not_ready',
     'section_control_ambiguous','section_control_missing','section_navigation_unconfirmed','history_pagination_unconfirmed','section_access_unconfirmed')) or error in {
      'browser_timeout','record_file_panel_missing','profile_tab_ambiguous','timeline_not_ready','record_file_close_unconfirmed',
      'record_menu_action_unconfirmed'}
   previous_failure=_STRUCTURAL_FAILURES.get(RUN)
   if structural and previous_failure and previous_failure[0]==error and previous_failure[1]!=key:
    progress('repeated structural failure '+error,number,index)
    raise Stop('repeated_structural_failure','blocked')
   _STRUCTURAL_FAILURES[RUN]=(error,key) if structural else None
  require_running()
  visible_block(page)
  if error=='record_menu_action_unconfirmed':
   # The row menu was dismissed. Recheck the list and cursor before using it again.
   if page_number(page)!=number:raise Stop('list_changed_resume_review')
   _validate_target(page,number,index,raw_key,previous,expected_page)
  else:
   if not _open_reception(page,c,allow_login_redirect=True):raise Stop('session_expired','blocked')
   return_to_page(page,number)
  if attempt:return
 _STRUCTURAL_FAILURES.pop(RUN,None)
 finish_record(key,number,index,revisit,error)


def finish_record(key,number,index,revisit,error):
 linked=patient_states([key]).get(key,{}).get('linked')
 if not linked and not error:error='previous_patient_unlinked'
 checkpoint('checkpoint_finish',key,number,index,revisit,error)
 progress('queued incomplete '+error if error else 'finished',number,index)
 if error in {'patient_identity_conflict','appointment_identity_conflict'}:
  raise Stop(error,'blocked')
 if not linked:raise Stop('previous_patient_unlinked','blocked')


def checkpoint(op,key,number,index,revisit=False,error='',repair=False,new_record=None):
 args=dict(run_id=RUN,source_key=key,page=number,row=index,revisit=revisit,error_code=error,repair=repair)
 if new_record is not None:args['new_record']=bool(new_record)
 result=bridge(op,**args)
 if not result.get('ok'):
  if result.get('stop'):raise Stop('operator_pause','paused')
  raise Stop(result.get('error','local_storage_error'))


def _page_snapshot(page):
 return tuple(tuple(cells[1:]) for cells in json.loads(signature(page)))


def patient_states(rows):
 keys=list(rows)
 states={}
 for start in range(0,len(keys),200):
  require_running()
  states.update(bridge('patient_states',run_id=RUN,keys=keys[start:start+200])['patients'])
 return states


_IDENTITY_FAILURES={'patient_identity_conflict','profile_identity_mismatch'}
def _close_verified_profile(page,p,index,cells):
 _close_profile_panel(p,Readiness('profile_popup_close'))
 if _profile_identity(_row_cells(page,index))!=_profile_identity(cells):
  raise Stop('list_changed_resume_review')


def _case_revision(snapshots,locations):
 members=sorted(snapshots[number][index] for number,index in locations)
 return hashlib.sha256(json.dumps(members,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def _check_snapshot(page,snapshots,number):
 return_to_page(page,number)
 visible_block(page)
 if page_number(page)!=number or _page_snapshot(page)!=snapshots[number]:
  raise Stop('list_changed_resume_review')


def _identity_hash(value):
 return hashlib.sha256(json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def _national_key(national):
 if re.fullmatch(r'[0-9]{10}',national) and len(set(national))>1:
  return hashlib.sha256(('national:'+national).encode()).hexdigest()
 return None


def _check_quota():
 state=bridge('state',run_id=RUN)['run']
 if state['status']!='running':raise Stop('operator_pause','paused')
 if int(state['total_limit']) and int(state['processed'])>=int(state['total_limit']):
  raise Stop('total_limit','limit')


def _verified_snapshot(page,number):
 global _LOCATION
 _LOCATION=(number,0)
 _check_quota()
 turn_page(page,number)
 if wait_rows(page,deadline=Readiness('patient_list',number))=='empty':
  raise Stop('end_of_list','complete')
 snapshot=_page_snapshot(page)
 _check_snapshot(page,{number:snapshot},number)
 return snapshot


def _normalized_mobile(value):
 numbers=ordered_mobiles(value)
 return numbers[0] if 1<=len(numbers)<=2 else ''


_PROFILE_MOBILE_LABEL=re.compile(r'(?:شماره[ \t]+)?(?:موبایل|(?:تلفن[ \t]*)?همراه)(?=[ \t:：+0-9(]|$)')
_PROFILE_NATIONAL_LABEL=re.compile(r'کد[ \t]+ملی[ \t]*[:：]?')
_PROFILE_NAME_LABEL=re.compile(r'(?:نام و نام خانوادگی|نام بیمار)[ \t]*[:：]')
_PROFILE_FIELD_START=re.compile(
 r'^(?:کد[ 	]+ملی|نام و نام خانوادگی|نام بیمار|نام پدر|تاریخ تولد|'
 r'(?:شماره[ 	]+)?(?:موبایل|تلفن همراه|همراه)|تلفن منزل|معرف|ثبت در بقراط|ثبت در مطب|'
 r'وضعیت (?:تاهل|تأهل)|شغل|تحصیلات|قد|آدرس|بیماری[ 	]*های خاص)[ 	]*[:：]'
)



def _mobile_profile(personal,cells):
 def reject(reason):
  print('Source ID profile check: '+reason,flush=True)
  return None
 _,name,row_national,_=row_identity(cells)
 mobiles=ordered_mobiles(cells[4])
 if not 1<=len(mobiles)<=2:return reject('row_mobile_unconfirmed')
 mobile=mobiles[0]
 allowed=set(mobiles)
 fields=identity_text(personal).translate(str.maketrans('يك','یک'))
 lines=fields.splitlines()
 for line_no,line in enumerate(lines):
  if re.fullmatch(r'[+0-9().\-‐‑–— \t]+',line) and mobile_candidates(line)-allowed:return reject('profile_mobile_conflict')
  labels=list(_PROFILE_MOBILE_LABEL.finditer(line))
  for index,label in enumerate(labels):
   value=line[label.end():labels[index+1].start() if index+1<len(labels) else len(line)]
   value=re.split(r'(?:کد[ \t]+ملی|نام و نام خانوادگی|نام بیمار|تلفن منزل)[ \t]*[:：]',value,1)[0]
   if not value.strip(' \t:：') and line_no+1<len(lines):
    next_line=lines[line_no+1].lstrip()
    if re.match(r'[+0-9(]',next_line):value=next_line
   numbers=mobile_candidates(value)
   if numbers-allowed:return reject('profile_mobile_conflict')
   if re.search(r'[0-9]',value) and not numbers:return reject('profile_mobile_format')
 name_lines=source_text(personal).translate(str.maketrans('يك','یک')).splitlines()
 for line_no,line in enumerate(name_lines):
  label=_PROFILE_NAME_LABEL.search(line)
  if label is None:continue
  value=line[label.end():].strip()
  if not value and line_no+1<len(name_lines):
   continuation=name_lines[line_no+1].strip()
   if not _PROFILE_FIELD_START.match(continuation):value=continuation
  value=re.split(r'(?:کد[ \t]+ملی|(?:شماره[ \t]+)?(?:موبایل|تلفن همراه|همراه))[ \t]*[:：]',value,1)[0]
  if value.strip(' \t-—') and not _profile_name_matches(value,name):return reject('profile_name_conflict')
 national=''
 for match in _PROFILE_NATIONAL_LABEL.finditer(fields):
  value=re.match(r'[ \t]*(?:\n[ \t]*)?([0-9][0-9 .-]*)',fields[match.end():])
  if not value:continue
  candidate=re.sub(r'[^0-9]','',value[1])
  if not _national_key(candidate) or (national and national!=candidate):return reject('profile_national_unconfirmed')
  national=candidate
 if row_national and (not _national_key(row_national) or national and row_national!=national):return reject('row_national_conflict')
 result=dict(name=name,mobile=mobile,national=national or row_national)
 if len(mobiles)==2:result['mobile_secondary']=mobiles[1]
 return result


def _observe_profile(page,c,number,index,snapshot,cells):
 global _LOCATION
 _LOCATION=(number,index)
 _check_snapshot(page,{number:snapshot},number)
 current_cells=_row_cells(page,index)
 if tuple(current_cells[1:5])!=tuple(cells[1:5]):raise Stop('list_changed_resume_review','blocked')
 cells=current_cells
 marker=uuid.uuid4().hex
 patient_rows(page).nth(index).evaluate(
  "(row, marker) => row.setAttribute('data-masiha-verified-row', marker)",marker)
 row=patient_rows(page).and_(page.locator(f'[data-masiha-verified-row="{marker}"]'))
 try:
  panel,personal,_=_read_profile_tabs(page,index,cells,open_history=False,complete_menu=True,row=row)
  profile=_mobile_profile(personal,cells)
  _close_verified_profile(page,panel,index,cells)
  if patient_rows(page).nth(index).and_(row).count()!=1:raise Stop('list_changed_resume_review','blocked')
  row.evaluate("(row) => row.removeAttribute('data-masiha-verified-row')")
  return profile
 except Stop as exc:
  if exc.code not in _IDENTITY_FAILURES:raise
  if not _open_reception(page,c,allow_login_redirect=True):raise Stop('session_expired','blocked')
  _check_snapshot(page,{number:snapshot},number)
  return None


def _guard_previous_name_keys(page,snapshot,*,index=None):
 # A formerly contaminated contact key cannot silently start a second
 # checkpoint. This is a veto, never evidence for adopting a legacy key.
 raw_names=patient_rows(page).evaluate_all(
  "rows=>rows.map(row=>row.querySelector(':scope > td:nth-child(2)')?.innerText.trim()||'')")
 if len(raw_names)!=len(snapshot) or _page_snapshot(page)!=snapshot:
  raise Stop('list_changed_resume_review','blocked')
 aliases=set()
 for position,(raw,columns) in enumerate(zip(raw_names,snapshot)):
  if index is not None and position!=index:continue
  if raw and clean(raw)!=clean(columns[0]):
   legacy=row_identity(('',raw,*columns[1:]))[0]
   if legacy!=row_identity(('',*columns))[0]:aliases.add(legacy)
 if not aliases:return
 keys=sorted(aliases)
 result=bridge('legacy_name_state',run_id=RUN,keys=keys)
 if not result.get('ok'):raise Stop('local_storage_error')
 if result.get('found'):raise Stop('legacy_patient_name_key_review','blocked')


def _observe_page(page,c,number,snapshot):
 progress('identity scan',number)
 _guard_previous_name_keys(page,snapshot)
 rows=[]
 evidence=[]
 for index,columns in enumerate(snapshot):
  cells=('',*columns)
  source,name,national,old_mobile=row_identity(cells)
  numbers=ordered_mobiles(cells[4])
  mobile=numbers[0] if 1<=len(numbers)<=2 else ''
  contact=hashlib.sha256(('contact:'+name+'|'+old_mobile).encode()).hexdigest() if old_mobile else None
  profile=_observe_profile(page,c,number,index,snapshot,cells) if mobile else None
  evidence.append(profile)
  row=[_identity_hash(columns),source,contact,_national_key(national),mobile,profile]
  if len(numbers)>2:row.append('ambiguous_mobile')
  rows.append(row)
 _check_snapshot(page,{number:snapshot},number)
 result=bridge('identity_page',run_id=RUN,page=number,rows=rows)
 if result.get('stop'):raise Stop('operator_pause','paused')
 if result.get('limit'):raise Stop('total_limit','limit')
 return result['rows'],evidence,result


def _page_holds(rows,observation,cases):
 held=set()
 blocked_keys=set()
 case_keys={key for case in cases for key in [case['source_key'],*case['member_keys']]}
 for index,((_,_,_,canonical),related) in enumerate(zip(rows,observation['related'],strict=True)):
  aliases=set(observation['legacy'].get(str(index),[]))
  aliases.update(item[field] for item in related for field in
                 ('source_key','canonical_key','contact_key','mobile_key','national_key'))
  if not canonical or len(related)!=1 or observation['legacy'].get(str(index)) or aliases&case_keys:
   held.add(index)
   blocked_keys.update(aliases)
 return held,blocked_keys


def _resume_page(page,r,last,queued,cases):
 hints=[int(r['page_no'])]
 if last:hints.append(int(last['page_no']))
 hints.extend(int(entry['page_no']) for entry in queued)
 hints.extend(p for case in cases if case['decision']!='pending' and not case['applied_at']
              for p,_ in case['locations'])
 number=max(1,min(hints))
 if not last:return number if not int(r.get('processed',0)) else 1
 # Look backward only. A durable, linked checkpoint or predecessor can
 # anchor a moved cursor. Process the entire recovered page, including its prefix.
 keys={last['source_key'],last.get('previous_key'),
       *(entry.get('previous_key') for entry in queued)}-{None}
 states=patient_states(keys)
 while number>1:
  try:snapshot=_verified_snapshot(page,number)
  except Stop as exc:
   if exc.code!='end_of_list':raise
   if page_number(page)<number:
    bridge('identity_page_missing',run_id=RUN,page=number)
   number-=1
   continue
  for index,columns in reversed(list(enumerate(snapshot))):
   key,_,_,_=row_identity(('',*columns))
   mobile=_normalized_mobile(columns[3])
   mobile_key=hashlib.sha256(('mobile:'+mobile).encode()).hexdigest()
   key=mobile_key if mobile_key in keys else key
   if (key in keys and mobile and states.get(key,{}).get('linked')
       and states[key].get('predecessor_verified',True)
       and sum(_normalized_mobile(row[3])==mobile for row in snapshot)==1
       and not any(key in [case['source_key'],*case['member_keys']] for case in cases)):
    # Read the boundary page too if the checkpoint moved to its first row.
    return number if index else number-1
  number-=1
 return number


def _needs_import(state):
 return (not state.get('linked') or not state.get('archived') or state.get('repair')
         or state.get('status') in {'pending','incomplete'})


def _process_target(page,c,storage,number,index,key,proof,snapshot,predecessors):
 _check_quota()
 state=patient_states([key]).get(key,{})
 if state.get('finance_status')=='pending':return False
 secondary=proof['profile'].get('mobile_secondary','')
 extracting=_needs_import(state) or state.get('finance_status')=='retry_requested' or bool(secondary and state.get('secondary_mobile_hash')!=hashlib.sha256(secondary.encode()).hexdigest())
 if extracting:
  run_record(page,c,storage,number,index,key,state.get('status')=='incomplete',
             predecessors[-1] if predecessors else False,snapshot,
             repair=state.get('status')=='complete',proof=proof)
  _check_quota()
  state=patient_states([key]).get(key,{})
 if not _needs_import(state) and state.get('predecessor_verified',True):
  # Archived rows are only anchors after independently reading the personal profile.
  _validate_target(page,number,index,proof['row_key'],predecessors[-1] if predecessors else False,snapshot)
  predecessors.append((number,index,snapshot,key))
 return not _needs_import(state)


def traverse(page,c,storage,r):
 _check_quota()
 last=bridge('checkpoint_init',run_id=RUN)['checkpoint']
 queued=bridge('checkpoint_queue',run_id=RUN)['entries']
 queued.extend(bridge('finance_retry_locations',run_id=RUN)['entries'])
 cases=bridge('identity_cases',run_id=RUN)['cases']
 coverage=bridge('identity_coverage',run_id=RUN)
 upgrading=coverage['legacy']
 if coverage.get('retry_page'):queued.append({'page_no':coverage['retry_page']})
 number=1 if upgrading else _resume_page(page,r,last,queued,cases)
 start_page=int(r['page_no']) if not upgrading and not last and not int(r.get('processed',0)) else 1
 start_row=int(r['row_no']) if not upgrading and number==start_page and not last else 0
 predecessors=[]
 target_run=os.environ.get('MASIHA_IMPORT_TARGET_RUN','')
 target_pages=int(os.environ.get('MASIHA_IMPORT_PAGE_LIMIT','0')) if target_run==str(RUN) else 0
 while True:
  if target_pages and number>target_pages:break
  try:snapshot=_verified_snapshot(page,number)
  except Stop as exc:
   if exc.code=='end_of_list':
    if upgrading and number>1 and page_number(page)<number:
     bridge('identity_page_missing',run_id=RUN,page=number)
    break
   raise
  rows,evidence,observation=_observe_page(page,c,number,snapshot)
  cases=bridge('identity_cases',run_id=RUN)['cases']
  quarantined,blocked_keys=_page_holds(rows,observation,cases)
  predecessors[:]=[prior for prior in predecessors if prior[3] not in blocked_keys]
  progress('processing',number)
  _check_snapshot(page,{number:snapshot},number)
  if number==start_page and start_row>=len(rows):raise Stop('list_changed_resume_review','blocked')
  for index,(fingerprint,source,contact,canonical) in enumerate(rows):
   if number<start_page or index<start_row or index in quarantined:continue
   proof=dict(row_key=source,canonical=canonical,row_hash=fingerprint,profile=evidence[index])
   try:
    _process_target(page,c,storage,number,index,canonical,proof,snapshot,predecessors)
   except Stop as exc:
    if exc.code not in _IDENTITY_FAILURES:raise
    result=bridge('identity_exception',run_id=RUN,page=number,row=index,row_hash=fingerprint)
    if result.get('stop'):raise Stop('operator_pause','paused')
    if not result.get('ok'):raise Stop('local_storage_error')
    if not _open_reception(page,c,allow_login_redirect=True):raise Stop('session_expired','blocked')
    _check_snapshot(page,{number:snapshot},number)
  _check_quota()
  _check_snapshot(page,{number:snapshot},number)
  number+=1
  start_row=int(r['row_no']) if not upgrading and number==start_page and not last else 0
 identity_status=bridge('identity_review_list',run_id=RUN)
 if identity_status['unresolved']:
  raise Stop('identity_review_pending','blocked')
 if identity_status.get('technical'):
  raise Stop('identity_technical_pending','blocked')
 if bridge('finance_pending',run_id=RUN)['pending']:raise Stop('finance_review_pending','blocked')
 if bridge('checkpoint_queue',run_id=RUN)['entries']:raise Stop('reconciliation_incomplete','blocked')
 raise Stop('end_of_list','complete')


def _select_reception_tab(context):
 tabs=[tab for tab in context.pages if not tab.is_closed()]
 for eligible in (_reception_route,lambda tab:boghrat_host(tab.url)=='account.boghrat.com',
                  lambda tab:tab.url in {'about:blank','chrome://newtab/'}):
  page=next((tab for tab in tabs if eligible(tab)),None)
  if page is not None:break
 else:page=context.new_page()
 page.set_default_timeout(15000)
 _guard_source_dialogs(page)
 return page


def _start_reception_session(context,c):
 from playwright.sync_api import Error as BrowserError
 deadline=Readiness('reception_page')
 for attempt in range(2):
  deadline.remaining()
  page=_select_reception_tab(context)
  try:
   page.bring_to_front()
   sign_in(page,c,reuse_session=True,reception_deadline=deadline)
   return page
  except (Stop,BrowserError) as exc:
   if not page.is_closed():raise
   if attempt:raise Stop('reception_tab_closed','blocked') from exc


def main():
 target=BASE/'parallel_pilot.py'
 if not target.is_file():raise Stop('parallel_engine_unavailable','blocked')
 os.execv(sys.executable,[sys.executable,str(target)])
   # Exiting Playwright detaches CDP. Chromium and the tab remain available for login.
if __name__=='__main__':
 os.umask(0o077)
 try:main()
 except Stop as e:
  if isinstance(e,ReadinessTimeout):
   progress('readiness_timeout stage='+e.stage,e.number,e.index)
   if RUN:bridge('stop',run_id=RUN,status=e.status,code=e.code,stage=e.stage,page=e.number,row=e.index,auto_retry=not getattr(e,'retry_exhausted',False))
  elif RUN and e.status!='paused':bridge('stop',run_id=RUN,status=e.status,code=e.code)
  print('Importer stopped: '+e.code)
 except Exception as err:
  import traceback
  frames=[f for f in traceback.extract_tb(err.__traceback__) if f.filename.endswith('/worker.py') or f.filename.endswith('/parser.py')]
  where=(';'.join(f.name+':'+str(f.lineno) for f in frames))[:160] or 'unknown'
  print('Importer diagnostic: type='+type(err).__name__+' location='+where,flush=True)
  if RUN:
   try:bridge('stop',run_id=RUN,status='error',code='runtime_error')
   except Exception:pass
  print('Importer stopped: runtime_error');sys.exit(1)
