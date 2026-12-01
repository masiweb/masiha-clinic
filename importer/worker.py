#!/usr/bin/env python3
"""User-operated server importer. Not an agent browser-control interface.
Read-only selectors observed in the clinic UI; no hidden APIs, stealth or CAPTCHA bypass.
Never log credentials, page text, URLs with session state, or patient data.
"""
import json,sys,subprocess,time,os,fcntl,re,pathlib,shutil,signal,hashlib,uuid
from urllib.parse import urlparse,urlsplit,urljoin
from parser import record_from_dom
from media import MediaError,media_identity_hash,media_source_key,normalize_jalali_date,normalized_media_url,sniff_image_mime
from login_mode import password_form, PasswordModeError
BASE=pathlib.Path(__file__).resolve().parent
class Stop(Exception):
 def __init__(self,code,status='error'):self.code=code;self.status=status

def bridge(op,**kw):
 p=subprocess.run(['php',str(BASE/'bridge.php')],input=json.dumps({'op':op,**kw}),text=True,capture_output=True,timeout=30)
 if p.returncode:raise Stop('local_storage_error')
 return json.loads(p.stdout)

def visible_block(page):
 text=page.locator('body').inner_text(timeout=15000)
 if any(v in text.lower() for v in ['verify you are human','checking your browser','unusual traffic','automated requests','access denied','تأیید کنید ربات نیستید','تایید کنید ربات نیستید','دسترسی شما مسدود']):raise Stop('human_verification','blocked')
 # A login or OTP form after initial sign-in requires operator intervention.
 if page.locator('input[autocomplete="one-time-code"]:visible').count():raise Stop('verification_required','blocked')
 return text

def stable_text(loc,min_chars=12):
 end=time.monotonic()+20;last=None;stable=0
 while time.monotonic()<end:
  current=loc.inner_text()
  ready='{{' not in current and len(current.strip())>=min_chars
  if ready and current==last:stable+=1
  else:stable=0
  if stable>=2:return current
  last=current;time.sleep(.35)
 raise Stop('content_not_ready')

def panel(page):
 page.get_by_role('button',name='person اطلاعات شخصی',exact=True).wait_for(state='visible',timeout=20000)
 result=page.locator('.mt-panel:visible').filter(has=page.get_by_role('button',name='person اطلاعات شخصی',exact=True))
 if result.count()!=1:raise Stop('profile_panel_changed')
 return result

def patient_rows(page):
 return page.locator('tr:visible').filter(has=page.locator('button[aria-label="info"]'))

def signature(page):
 return patient_rows(page).evaluate_all('(rows)=>rows.map(r=>r.innerText).join("\\n")')

def wait_rows(page,previous=None):
 end=time.monotonic()+20
 while time.monotonic()<end:
  visible_block(page)
  if patient_rows(page).count() and (previous is None or signature(page)!=previous):return
  time.sleep(.4)
 try:
  tr=page.locator('tr:visible').count()
  td=page.locator('td:visible').count()
  info=page.locator('button[aria-label="info"]:visible').count()
  buttons=page.locator('button:visible').count()
  role_rows=page.locator('[role="row"]:visible').count()
  mat_rows=page.locator('mat-row:visible').count()
  md_rows=page.locator('md-row:visible').count()
  table=page.locator('table:visible').count()
  print(f'Patient list diagnostic: tr={tr} td={td} info={info} buttons={buttons} role_rows={role_rows} mat_rows={mat_rows} md_rows={md_rows} table={table}',flush=True)
  labels=page.locator('button[aria-label]:visible').evaluate_all('(els)=>{const m={};for(const e of els){const v=e.getAttribute("aria-label")||"";if(v)m[v]=(m[v]||0)+1;}return m;}')
  print('Patient list button aria: '+json.dumps(labels,ensure_ascii=False,sort_keys=True),flush=True)
  shapes=page.locator('tr:visible').evaluate_all('(rows)=>rows.slice(0,12).map((r,i)=>({i,td:r.querySelectorAll("td").length,th:r.querySelectorAll("th").length,buttons:r.querySelectorAll("button").length,aria:[...r.querySelectorAll("button")].map(b=>b.getAttribute("aria-label")).filter(Boolean),links:r.querySelectorAll("a").length}))')
  print('Patient list row shapes: '+json.dumps(shapes,ensure_ascii=False),flush=True)
  parents=page.locator('td:visible').evaluate_all('''cells=>{
    const count={};
    for(const c of cells){
      const p=c.parentElement;
      const g=p&&p.parentElement;
      const key=[p&&p.tagName,p&&p.className,g&&g.tagName,g&&g.className].map(x=>(x||'').toString().slice(0,120)).join('|');
      count[key]=(count[key]||0)+1;
    }
    return Object.entries(count).sort((a,b)=>b[1]-a[1]).slice(0,20);
  }''')
  print('Patient td parent shapes: '+json.dumps(parents,ensure_ascii=False),flush=True)
  button_cells=page.locator('td:visible').filter(has=page.locator('button')).evaluate_all('''cells=>cells.slice(0,40).map((c,i)=>{
    const p=c.parentElement,g=p&&p.parentElement;
    const bs=[...c.querySelectorAll('button')];
    return {
      i,
      parentTag:p&&p.tagName,
      parentClass:(p&&p.className||'').toString().slice(0,160),
      grandTag:g&&g.tagName,
      grandClass:(g&&g.className||'').toString().slice(0,160),
      siblingTd:p?p.querySelectorAll(':scope > td').length:0,
      buttons:bs.map(b=>({
        aria:b.getAttribute('aria-label'),
        title:b.getAttribute('title'),
        cls:(b.className||'').toString().slice(0,140),
        icon:[...b.querySelectorAll('md-icon,mat-icon,i')].map(x=>(x.getAttribute('aria-label')||x.getAttribute('fonticon')||x.className||'').toString().slice(0,100))
      }))
    };
  })''')
  print('Patient button cell shapes: '+json.dumps(button_cells,ensure_ascii=False),flush=True)
 except Exception as e:
  print('Patient list diagnostic failed: '+type(e).__name__,flush=True)
 raise Stop('patient_list_timeout')

def page_number(page):
 n=page.locator('li[role="button"].active:visible')
 if n.count()!=1:raise Stop('pagination_changed')
 try:return int(n.inner_text().translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹','0123456789')))
 except ValueError:raise Stop('pagination_changed')

def turn_page(page,wanted):
 # Only visible pagination controls are used; no guessed endpoint or id enumeration.
 current=page_number(page)
 while current<wanted:
  state=bridge('state',run_id=RUN)['run']
  if state['status']!='running':raise Stop('operator_pause','paused')
  visible=page.locator('li[role="button"]:visible').filter(has_text=re.compile('^'+str(wanted)+'$'))
  if visible.count()==1:visible.click()
  else:
   nxt=page.locator('li[role="button"]:visible').filter(has_text='keyboard_arrow_left')
   if nxt.count()!=1 or 'disable' in (nxt.get_attribute('class') or ''):raise Stop('end_of_list','complete')
   nxt.click()

  # Similar row text across pages is valid. Wait for the active paginator
  # number to advance, then wait only for visible patient rows.
  end=time.monotonic()+30;new=current
  while time.monotonic()<end:
   visible_block(page)
   try:new=page_number(page)
   except Stop:new=current
   if new>current:break
   time.sleep(.25)
  if new<=current:raise Stop('pagination_did_not_advance')
  wait_rows(page)
  current=new
  time.sleep(.6)
 if current!=wanted:raise Stop('pagination_mismatch')

def sign_in(page,c):
 # Login-first flow: authenticate on account.boghrat.com before opening reception.
 print('Boghrat login-first: opening login',flush=True)

 page.goto(c['login_url'],wait_until='domcontentloaded',timeout=45000)

 # The official SSO starts in mobile/OTP mode; switch to password mode using
 # its visible button, never request or attempt to solve a one-time code.
 try:
  fields=password_form(page,visible_block,timeout=30)
 except PasswordModeError as exc:
  raise Stop(exc.code,'blocked')

 if fields is not None:
  user,password=fields
  print('Boghrat login-first: password_form_ready',flush=True)
  user.fill(c['username'])
  password.fill(c['password'])
  button=page.get_by_role('button',name='ورود',exact=True)
  if button.count()!=1 or not button.is_visible():
   raise Stop('login_button_changed','blocked')
  button.click()
  print('Boghrat login-first: login_clicked',flush=True)
  end=time.monotonic()+45
  last_route=None
  while time.monotonic()<end:
   host=urlparse(page.url).hostname
   path=urlparse(page.url).path
   route=f'{host}{path}'
   if route!=last_route:
    print(f'Boghrat login-first after click: {route}',flush=True)
    last_route=route
   if host=='app.boghrat.com':
    break
   if host!='account.boghrat.com':
    raise Stop('unexpected_login_origin','blocked')
   if page.locator('ng-otp-input:visible').count():
    raise Stop('otp_required','blocked')
   visible_block(page)
   time.sleep(.5)
 if urlparse(page.url).hostname!='app.boghrat.com':
  raise Stop('login_not_completed','blocked')

 # Give the account frontend a moment to persist shared-domain auth cookies.
 time.sleep(2)

 try:
  names={
   x.get('name','')
   for x in page.context.cookies()
   if x.get('domain','').endswith('boghrat.com')
  }

  print(
   f'Boghrat auth cookies: '
   f'access={"boghrat-access-token" in names} '
   f'refresh={"boghrat-refresh-token" in names}',
   flush=True
  )
 except Exception:
  print('Boghrat auth cookies: check_failed',flush=True)

 print('Boghrat login-first: opening reception',flush=True)

 page.goto(
  c['source_url'],
  wait_until='domcontentloaded',
  timeout=45000
 )

 reception_end=time.monotonic()+40
 last_route=None

 while time.monotonic()<reception_end:
  host=urlparse(page.url).hostname
  path=urlparse(page.url).path
  route=f'{host}{path}'

  if route!=last_route:
   print(f'Boghrat reception route: {route}',flush=True)
   last_route=route

  if host=='account.boghrat.com':
   raise Stop('session_lost_after_login','blocked')

  if host!='app.boghrat.com':
   raise Stop('unexpected_origin','blocked')

  visible_block(page)

  clinic=page.locator('md-select[aria-label^="appClinic:"]')

  ready=(
   path.startswith('/clinic/secretary/reception')
   and clinic.count()==1
  )

  if ready:
   try:
    clinic.first.wait_for(state='visible',timeout=3000)
   except Exception:
    time.sleep(.5)
    continue

   clinic_name=(
    clinic.get_attribute('aria-label') or ''
   ).removeprefix('appClinic:').strip()

   if clinic_name!=c['clinic_name'].strip():
    raise Stop('clinic_mismatch','blocked')

   print('Boghrat reception: clinic_ready',flush=True)

   all_patients=page.get_by_role(
    'button',
    name='supervisor_account تمامی مراجعین',
    exact=True
   )

   all_patients.wait_for(state='visible',timeout=10000)
   all_patients.click()

   wait_rows(page)

   print(
    f'Boghrat reception: rows_ready count={patient_rows(page).count()}',
    flush=True
   )

   return

  time.sleep(.5)

 raise Stop('reception_not_ready','blocked')


def _media_scan_done(record_id,scope_key):
 state=bridge('media_scan_state',run_id=RUN,record_id=record_id)
 return any(x.get('scope_key')==scope_key and x.get('status')=='complete' for x in state.get('scans',[]))

def _mark_scan(record_id,scope_key,scope,event_no,expected,found,saved,status='complete',error_code=''):
 result=bridge('media_scan',run_id=RUN,record_id=record_id,scope_key=scope_key,source_scope=scope,event_no=event_no,expected_count=expected,found_count=found,saved_count=saved,status=status,error_code=error_code)
 if not result.get('ok'):raise Stop('media_scan_save_failed')

def _open_patient_file(page,row):
 before_pages=len(page.context.pages)
 more=row.locator('button[aria-label="more_vert"]')
 if more.count()!=1 or not more.is_visible():raise Stop('record_menu_missing')
 more.click()
 option=page.locator('button[aria-label*="مشاهده پرونده"]:visible')
 if option.count()!=1:
  option=page.locator('button:visible').filter(has_text=re.compile('مشاهده پرونده'))
 if option.count()!=1:raise Stop('record_file_action_missing')
 option.click()
 if len(page.context.pages)>before_pages:
  for opened in page.context.pages[before_pages:]:
   try:opened.close()
   except Exception:pass
  raise Stop('record_file_opened_new_page')
 page.get_by_text(re.compile(r'عکس[\s‌]*ها')).first.wait_for(state='visible',timeout=20000)
 if urlparse(page.url).hostname!='app.boghrat.com':raise Stop('record_popup_origin_changed','blocked')

def _click_visible_tab(page,pattern,code):
 rx=re.compile(pattern)
 candidates=page.locator('button:visible, [role="tab"]:visible, md-tab-item:visible').filter(has_text=rx)
 if candidates.count()==1:
  candidates.first.click();page.wait_for_timeout(350);return
 texts=page.get_by_text(rx)
 visible=[]
 for i in range(min(texts.count(),8)):
  try:
   if texts.nth(i).is_visible():visible.append(texts.nth(i))
  except Exception:pass
 if len(visible)!=1:raise Stop(code)
 visible[0].click();page.wait_for_timeout(350)

def _mark_gallery_root(page):
 meta=page.evaluate(r'''() => {
  const norm=s=>(s||'').replace(/[\s‌:：]/g,'');
  const heads=[...document.querySelectorAll('button,[role="tab"],md-tab-item,span,div')].filter(e=>norm(e.innerText||e.textContent).includes('عکسها'));
  let best=null,bestScore=-1,expected=0;
  for(const h of heads){let p=h;for(let depth=0;depth<10&&p;depth++,p=p.parentElement){
   const r=p.getBoundingClientRect();const imgs=[...p.querySelectorAll('img')].filter(i=>{const x=i.getBoundingClientRect();return x.width>0&&x.height>0;});
   if(imgs.length&&r.width>=120&&r.width<=520&&r.right>=window.innerWidth*.55){
    const box=h.parentElement||h;const digitMap={'۰':'0','۱':'1','۲':'2','۳':'3','۴':'4','۵':'5','۶':'6','۷':'7','۸':'8','۹':'9','٠':'0','١':'1','٢':'2','٣':'3','٤':'4','٥':'5','٦':'6','٧':'7','٨':'8','٩':'9'};const labels=[...box.querySelectorAll('span,small,strong,b,div')].map(e=>(e.innerText||e.textContent||'').trim()).filter(t=>/^[0-9۰-۹٠-٩]+$/.test(t));const badge=labels.map(t=>Number(t.replace(/[۰-۹٠-٩]/g,c=>digitMap[c]||c))).find(n=>Number.isFinite(n)&&n>0);
    const score=imgs.length*100-depth;if(score>bestScore){best=p;bestScore=score;expected=badge||imgs.length;}
   }
  }}
  if(!best)return null;
  document.querySelectorAll('[data-masiha-gallery-root="1"]').forEach(e=>e.removeAttribute('data-masiha-gallery-root'));
  document.querySelectorAll('[data-masiha-gallery-scroll="1"]').forEach(e=>e.removeAttribute('data-masiha-gallery-scroll'));
  best.setAttribute('data-masiha-gallery-root','1');
  const nodes=[best,...best.querySelectorAll('*')];const sc=nodes.filter(e=>e.scrollHeight>e.clientHeight+25&&e.clientHeight>50).sort((a,b)=>(b.scrollHeight-b.clientHeight)-(a.scrollHeight-a.clientHeight))[0]||best;
  sc.setAttribute('data-masiha-gallery-scroll','1');
  return {images:best.querySelectorAll('img').length,expected,width:Math.round(best.getBoundingClientRect().width),scrollHeight:sc.scrollHeight,clientHeight:sc.clientHeight};
}''')
 if not meta:raise Stop('gallery_panel_not_found')
 root=page.locator('[data-masiha-gallery-root="1"]')
 if root.count()!=1:raise Stop('gallery_panel_ambiguous')
 scroller=page.locator('[data-masiha-gallery-scroll="1"]')
 if scroller.count()==1:
  stable=0;last_count=-1
  for _ in range(40):
   stats=scroller.evaluate('''el=>{const before=el.scrollTop;el.scrollTop=Math.min(el.scrollHeight,before+Math.max(120,el.clientHeight*.8));return {top:el.scrollTop,height:el.scrollHeight,client:el.clientHeight};}''')
   page.wait_for_timeout(150)
   count=root.locator('img').count()
   if count==last_count and stats['top']+stats['client']>=stats['height']-4:stable+=1
   else:stable=0
   last_count=count
   if stable>=3:break
  scroller.evaluate('(el)=>{el.scrollTop=0}')
  page.wait_for_timeout(200)
 images=root.locator('img').evaluate_all(r'''es=>es.map((img,i)=>{
  const r=img.getBoundingClientRect();let p=img,date='';
  for(let d=0;d<6&&p;d++,p=p.parentElement){const t=(p.innerText||p.textContent||'').replace(/\s+/g,' ');const m=t.match(/(?:1[34][0-9۰-۹٠-٩]{2})\s*[\/.-]\s*[0-9۰-۹٠-٩]{1,2}\s*[\/.-]\s*[0-9۰-۹٠-٩]{1,2}/);if(m){date=m[0];break;}}
  return {index:i,src:img.currentSrc||img.src||img.getAttribute('data-src')||img.getAttribute('ng-src')||'',date,alt:img.alt||'',w:img.naturalWidth||0,h:img.naturalHeight||0,boxW:Math.round(r.width),boxH:Math.round(r.height)};
 }).filter(x=>x.boxW>0&&x.boxH>0)''')
 return meta,images,root

def _main_image_url(page):
 return page.evaluate(r'''() => {
  const root=document.querySelector('[data-masiha-gallery-root="1"]');
  const a=[...document.querySelectorAll('img')].filter(i=>!root?.contains(i)).map(i=>{const r=i.getBoundingClientRect();return {src:i.currentSrc||i.src||'',w:r.width,h:r.height,nw:i.naturalWidth,nh:i.naturalHeight,area:r.width*r.height};}).filter(x=>x.src&&x.w>250&&x.h>150&&x.nw>0);
  a.sort((x,y)=>y.area-x.area);return a[0]?.src||'';
}''')

def _fetch_approved_media(page,raw_url,source_url):
 try:current=normalized_media_url(raw_url,source_url)
 except MediaError as exc:raise Stop(exc.code)
 for _ in range(6):
  try:response=page.context.request.get(current,timeout=30000,max_redirects=0)
  except Exception:raise Stop('media_download_failed')
  if response.status in (301,302,303,307,308):
   location=response.headers.get('location') or response.headers.get('Location')
   if not location:raise Stop('media_redirect_missing_location')
   try:current=normalized_media_url(urljoin(current,location),source_url)
   except MediaError as exc:raise Stop('media_redirect_'+exc.code)
   continue
  try:normalized_media_url(response.url,source_url)
  except MediaError as exc:raise Stop('media_final_origin_'+exc.code)
  if not response.ok:raise Stop('media_http_error')
  return response
 raise Stop('media_redirect_limit')

def _save_visible_image(page,raw_url,record_id,record_source_key,source_url,storage,scope,event_no,appointment_code,source_date,index):
 response=_fetch_approved_media(page,raw_url,source_url)
 url=normalized_media_url(raw_url,source_url)
 data=response.body()
 if not data or len(data)>10*1024*1024:raise Stop('media_size_limit','space')
 try:mime=sniff_image_mime(data)
 except MediaError as exc:raise Stop(exc.code)
 sha=hashlib.sha256(data).hexdigest();date=normalize_jalali_date(source_date)
 source_key=media_source_key(record_source_key,scope,event_no,date,sha,appointment_code)
 try:identity=media_identity_hash(url,source_url)
 except MediaError as exc:raise Stop(exc.code)
 ext={'image/jpeg':'jpg','image/png':'png','image/webp':'webp'}[mime]
 original=urlsplit(url).path.rsplit('/',1)[-1] or f'image_{index+1}.{ext}'
 temp_root=pathlib.Path(storage)/'importer'/'media'/'tmp';temp_root.mkdir(mode=0o700,parents=True,exist_ok=True)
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
  if result.get('stop'):raise Stop('media_storage_limit','space')
  raise Stop('media_archive_write_failed')
 time.sleep(0.25)
 return result

def scan_gallery(page,record_id,record_source_key,source_url,storage):
 if _media_scan_done(record_id,'gallery'):return {'skipped':True,'saved':0}
 _click_visible_tab(page,r'عکس[\s‌]*ها','gallery_tab_missing')
 meta,images,root=_mark_gallery_root(page)
 expected=int(meta.get('expected') or len(images))
 if expected<0 or expected>10000:raise Stop('gallery_count_invalid')
 if expected!=len(images):
  _mark_scan(record_id,'gallery','gallery',None,expected,len(images),0,'partial','gallery_count_mismatch')
  raise Stop('gallery_count_mismatch')
 saved=0
 try:
  for item in images:
   raw=item.get('src','')
   if not raw:raise Stop('gallery_image_source_missing')
   thumb=root.locator('img').nth(int(item['index']))
   try:
    thumb.scroll_into_view_if_needed(timeout=8000);thumb.click(timeout=8000);page.wait_for_timeout(250)
   except Exception:pass
   url=_main_image_url(page) or raw
   date=normalize_jalali_date(item.get('date',''))
   _save_visible_image(page,url,record_id,record_source_key,source_url,storage,'gallery',None,'',date,int(item['index']))
   saved+=1
  _mark_scan(record_id,'gallery','gallery',None,expected,len(images),saved,'complete','')
 except Stop as exc:
  try:_mark_scan(record_id,'gallery','gallery',None,expected,len(images),saved,'partial',exc.code)
  except Exception:pass
  raise
 return {'skipped':False,'saved':saved,'expected':expected}

def _visit_section(page):
 meta=page.evaluate(r'''() => {
  const norm=s=>(s||'').replace(/[\s‌:：]/g,'');
  const heads=[...document.querySelectorAll('h1,h2,h3,div,span,strong,p')].filter(e=>norm(e.innerText||e.textContent).includes('مدارکوفرمها'));
  let best=null;
  for(const h of heads){let p=h,nearest=null;for(let depth=0;depth<10&&p;depth++,p=p.parentElement){
   const imgs=[...p.querySelectorAll('img')].filter(i=>{const r=i.getBoundingClientRect();return r.width>0&&r.height>0;});
   const r=p.getBoundingClientRect();if(imgs.length&&r.width>=180&&r.width<=1300&&r.height>=80){nearest=p;break;}
  }
  if(nearest){best=nearest;let p=nearest;for(let d=0;d<4&&p;d++,p=p.parentElement){if(/کد\s*نوبت/.test(p.innerText||'')){best=p;break;}}break;}}
  if(!best)return null;
  document.querySelectorAll('[data-masiha-visit-root="1"]').forEach(e=>e.removeAttribute('data-masiha-visit-root'));
  best.setAttribute('data-masiha-visit-root','1');
  const text=best.innerText||'';
  const codes=[...text.matchAll(/کد\s*نوبت\s*[:：]?\s*([0-9۰-۹٠-٩]+)/g)].map(m=>m[1]);
  const dates=[...text.matchAll(/(1[34][0-9۰-۹٠-٩]{2}\s*[\/.-]\s*[0-9۰-۹٠-٩]{1,2}\s*[\/.-]\s*[0-9۰-۹٠-٩]{1,2})/g)].map(m=>m[1]);
  return {images:best.querySelectorAll('img').length,code:codes[0]||'',date:dates[0]||''};
}''')
 if not meta:return None
 root=page.locator('[data-masiha-visit-root="1"]')
 if root.count()!=1:return None
 images=root.locator('img').evaluate_all(r'''es=>es.map((img,i)=>{const r=img.getBoundingClientRect();return {index:i,src:img.currentSrc||img.src||img.getAttribute('data-src')||img.getAttribute('ng-src')||'',w:img.naturalWidth||0,h:img.naturalHeight||0,boxW:Math.round(r.width),boxH:Math.round(r.height)};}).filter(x=>x.boxW>0&&x.boxH>0)''')
 meta['images']=images
 return meta,root

def _mark_visit_target(page,code,date,time_text,practitioner):
 return page.evaluate(r'''args=>{
  const map={'۰':'0','۱':'1','۲':'2','۳':'3','۴':'4','۵':'5','۶':'6','۷':'7','۸':'8','۹':'9','٠':'0','١':'1','٢':'2','٣':'3','٤':'4','٥':'5','٦':'6','٧':'7','٨':'8','٩':'9'};
  const norm=s=>(s||'').replace(/[۰-۹٠-٩]/g,c=>map[c]||c).replace(/[\u200c]/g,'').replace(/\s+/g,' ').trim();
  const normDate=s=>{const t=norm(s);const m=t.match(/(1[345]\d{2})\s*[\/.-]\s*(\d{1,2})\s*[\/.-]\s*(\d{1,2})/);return m?`${m[1]}/${m[2].padStart(2,'0')}/${m[3].padStart(2,'0')}`:t;};
  const code=norm(args.code),date=normDate(args.date),time=norm(args.time),practitioner=norm(args.practitioner);
  const visible=el=>{const r=el.getBoundingClientRect();return r.width>0&&r.height>0&&el.getClientRects().length>0;};
  const nodes=[...document.querySelectorAll('body *')].filter(el=>visible(el)&&(!code||norm(el.innerText||el.textContent).includes(code))&&((el.children.length===0)||(norm(el.innerText||el.textContent).length<=100)));
  const candidates=new Map();
  for(const node of nodes){
   let p=node;
   for(let depth=0;depth<9&&p&&p!==document.body;depth++,p=p.parentElement){
    if(!visible(p))continue;
    const r=p.getBoundingClientRect();if(r.width<150||r.height<55||r.height>650)continue;
    const t=norm(p.innerText||p.textContent);
    if(code&&!t.includes(code))continue;
    if(time&&!t.includes(time))continue;
    if(practitioner&&!t.includes(practitioner))continue;
    let dateFound=!date,outer=p;
    if(date){for(let d=0;d<6&&outer&&outer!==document.body;d++,outer=outer.parentElement){if(normDate(outer.innerText||outer.textContent).includes(date)){dateFound=true;break;}const or=outer.getBoundingClientRect();if(or.height>760||or.width>window.innerWidth*1.1)break;}}
    if(!dateFound)continue;
    const area=r.width*r.height;
    const old=candidates.get(p);
    if(!old||area<old.area)candidates.set(p,{el:p,area,text:(p.innerText||p.textContent||'').slice(0,400),width:Math.round(r.width),height:Math.round(r.height)});
    break;
   }
  }
  let list=[...candidates.values()].sort((a,b)=>a.area-b.area);
  list=list.filter(c=>!list.some(o=>o!==c&&c.el.contains(o.el)));
  if(list.length!==1)return null;
  const chosen=list[0];
  document.querySelectorAll('[data-masiha-visit-target=\"1\"]').forEach(e=>e.removeAttribute('data-masiha-visit-target'));
  chosen.el.setAttribute('data-masiha-visit-target','1');
  return {text:chosen.text,width:chosen.width,height:chosen.height,matches:list.length,codeMatched:!!code,dateMatched:!!date};
}''',{'code':code,'date':date,'time':time_text,'practitioner':practitioner})

def _return_to_visit_list(page):
 back=page.locator('button:visible').filter(has_text=re.compile(r'بازگشت به تایم[\s‌]*لاین'))
 if back.count()==1:
  back.first.click();page.wait_for_timeout(350);return
 page.keyboard.press('Escape');page.wait_for_timeout(350)

def scan_visit_images(page,record_id,record_source_key,source_url,storage,events):
 _return_to_visit_list(page)
 _click_visible_tab(page,r'نوبت[\s‌]*ها','visits_tab_missing')
 visit_tabs=page.locator('button:visible, [role="tab"]:visible, md-tab-item:visible').filter(has_text=re.compile(r'نوبت[\s‌]*ها'))
 expected_visits=0
 if visit_tabs.count()==1:
  tab_text=visit_tabs.first.inner_text()
  digits=re.findall(r'[0-9۰-۹٠-٩]+',tab_text)
  if digits:
   expected_visits=int(digits[-1].translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789')))
 if len(events)<expected_visits:raise Stop('visit_history_count_mismatch')
 if not events:return {'skipped':False,'saved':0,'visits':0}
 total_saved=0;scanned=0
 for event_no,event in enumerate(events):
  code=str(event.get('appointment_code') or '').translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789')).strip()
  date=normalize_jalali_date(str(event.get('date_jalali') or ''))
  identity=code or (date+' '+str(event.get('time') or '').strip()) or str(event_no)
  scope_key='appointment:'+hashlib.sha256(identity.encode('utf-8')).hexdigest()[:32]
  if _media_scan_done(record_id,scope_key):scanned+=1;continue
  if not code and not date:raise Stop('visit_event_without_key')
  before_pages=len(page.context.pages)
  target_meta=_mark_visit_target(page,code,date,str(event.get('time') or '').strip(),str(event.get('practitioner') or '').strip())
  if not target_meta:raise Stop('visit_entry_ambiguous')
  target=page.locator('[data-masiha-visit-target="1"]')
  before_text=page.locator('body').inner_text()
  try:target.click(timeout=8000)
  except Exception:
   child=target.locator('button:visible,[role="button"]:visible')
   if child.count()!=1:raise Stop('visit_entry_not_clickable')
   child.first.click(timeout=8000)
  page.wait_for_timeout(450)
  after_text=page.locator('body').inner_text()
  if after_text==before_text:raise Stop('visit_open_no_change')
  if len(page.context.pages)>before_pages:
   for opened in page.context.pages[before_pages:]:
    try:opened.close()
    except Exception:pass
   raise Stop('visit_opened_new_page')
  try:
   found=_visit_section(page)
   if found is None:
    body=page.locator('body').inner_text()
    normalized_body=body.translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789'))
    if code and code not in normalized_body:raise Stop('visit_detail_not_opened')
    _mark_scan(record_id,scope_key,'appointment',event_no,0,0,0,'complete','')
    scanned+=1;_return_to_visit_list(page);_click_visible_tab(page,r'نوبت[\s‌]*ها','visits_tab_missing');continue
   meta,root=found;images=meta['images'];saved=0
   observed_code=str(meta.get('code') or '').translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩','01234567890123456789')).strip()
   if observed_code and code and observed_code!=code:raise Stop('visit_code_mismatch')
   for item in images:
    raw=item.get('src','')
    if not raw:raise Stop('visit_image_source_missing')
    image_date=normalize_jalali_date(meta.get('date') or date)
    _save_visible_image(page,raw,record_id,record_source_key,source_url,storage,'appointment',event_no,code,image_date,int(item['index']))
    saved+=1
   _mark_scan(record_id,scope_key,'appointment',event_no,len(images),len(images),saved,'complete','')
   total_saved+=saved;scanned+=1
  except Stop as exc:
   try:_mark_scan(record_id,scope_key,'appointment',event_no,0,0,0,'partial',exc.code)
   except Exception:pass
   raise
  _return_to_visit_list(page)
  _click_visible_tab(page,r'نوبت[\s‌]*ها','visits_tab_missing')
 return {'skipped':False,'saved':total_saved,'visits':scanned}

def close_patient_file(page):
 def visible_gallery():
  loc=page.get_by_text(re.compile(r'عکس[\s‌]*ها'))
  return any(loc.nth(i).is_visible() for i in range(min(loc.count(),8)))
 page.keyboard.press('Escape');page.wait_for_timeout(250)
 if visible_gallery():
  close=page.locator('button[aria-label="close"]:visible,button[aria-label="Close"]:visible,button[aria-label*="بستن"]:visible')
  if close.count()==1:close.click();page.wait_for_timeout(250)
 if visible_gallery():raise Stop('record_file_close_failed')

RUN=0

def main():
 global RUN
 cfg=bridge('config')
 if not cfg.get('active'):return
 r=cfg['run'];RUN=int(r['id']);c=cfg['connection'];storage=pathlib.Path(cfg['storage']);private=storage/'importer';private.mkdir(mode=0o700,exist_ok=True)
 lock=open(private/'worker.lock','w')
 try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except BlockingIOError:return
 if shutil.disk_usage(storage).free<536870912:raise Stop('disk_space','space')
 for key,host in [('login_url','account.boghrat.com'),('source_url','app.boghrat.com')]:
  u=urlparse(c[key])
  if u.scheme!='https' or u.hostname!=host or u.username or u.password or u.port not in (None,443):raise Stop('invalid_origin','blocked')
 # Session profile is private, local to the account and never included in source archives.
 profile=private/('profile-'+r['account_key']);profile.mkdir(mode=0o700,exist_ok=True)
 from playwright.sync_api import sync_playwright
 with sync_playwright() as pw:
  context=pw.chromium.launch_persistent_context(str(profile),headless=False,executable_path=pw.chromium.executable_path,accept_downloads=False,chromium_sandbox=False,args=['--disable-dev-shm-usage','--disable-crash-reporter','--disable-breakpad','--disk-cache-size=16777216'])
  try:
   page=context.pages[0] if context.pages else context.new_page();page.set_default_timeout(15000)
   # No popup actions, downloads, notifications or permissions are granted.
   sign_in(page,c);del c['password'];turn_page(page,int(r['page_no']))
   while True:
    r=bridge('state',run_id=RUN)['run']
    if r['status']!='running':return
    if shutil.disk_usage(storage).free<536870912:raise Stop('disk_space','space')
    quota=bridge('reserve',run_id=RUN)
    if not quota.get('ok'):
     if quota.get('stop'):return
     time.sleep(min(15,max(1,int(quota.get('wait',15)))));continue
    if urlparse(page.url).hostname!='app.boghrat.com':raise Stop('session_expired','blocked')
    visible_block(page);rows=patient_rows(page);index=int(r['row_no']);number=int(r['page_no'])
    if index==rows.count() and rows.count()>0:
     turn_page(page,number+1);bridge('cursor',run_id=RUN,page=number+1,row=0);continue
    if index>=rows.count():raise Stop('list_changed_resume_review')
    row=rows.nth(index);cells=row.locator('td').all_inner_texts()
    if len(cells)!=6:raise Stop('columns_changed')
    row.locator('button[aria-label="info"]').click();p=panel(page)
    p.get_by_role('button',name='person اطلاعات شخصی',exact=True).click();personal=stable_text(p)
    links=p.locator('a[href]').evaluate_all('(es)=>es.filter(e=>e.getClientRects().length).map(e=>({url:e.href,text:e.innerText}))')
    p.get_by_role('button',name='history سوابق ویزیت و پرداخت',exact=True).click();stable_text(p);visible_block(page)
    for checkbox_name in ['نمایش بدهی لحظه ای','نمایش جزئیات']:
     box=p.get_by_role('checkbox',name=checkbox_name,exact=True)
     if box.count()==1 and box.is_visible() and box.get_attribute('aria-checked')!='true':
      box.click();page.wait_for_timeout(500)
    # Read all rendered history, including balance/detail views the current account is allowed to see.
    history=stable_text(p);links+=p.locator('a[href]').evaluate_all('(es)=>es.filter(e=>e.getClientRects().length).map(e=>({url:e.href,text:e.innerText}))')
    forms={}
    try:
     candidates=p.locator('button:visible').all_inner_texts()
     targets=[]
     for label in candidates:
      label=re.sub(r'\s+',' ',label).strip()
      if 'فرم' in label and label not in targets and 'سوابق ویزیت' not in label and 'اطلاعات شخصی' not in label:
       targets.append(label)
     for label in targets[:20]:
      btn=p.locator('button:visible').filter(has_text=label)
      if btn.count()<1:continue
      btn.first.click();page.wait_for_timeout(600)
      text=p.inner_text(timeout=10000).strip()
      if text:forms[label[:160]]=text
      links+=p.locator('a[href]').evaluate_all('(es)=>es.filter(e=>e.getClientRects().length).map(e=>({url:e.href,text:e.innerText}))')
    except Stop:
     raise
    except Exception:
     pass
    record=record_from_dom(cells,personal,history,links,number,index,c['source_url'],forms=forms)
    # Nested history pagination is deliberately reported partial until reviewed.
    if p.locator('li[role="button"]').count():record['complete']=False;record['limitations'].append('history_pagination_requires_review')
    result=bridge('save',run_id=RUN,record=record,next_page=number,next_row=index,media_retry=True)
    if not result.get('ok'):return
    record_id=int(result.get('record_id') or 0)
    if record_id<=0:raise Stop('record_id_missing')
    p.locator('.mt-panel-close').click()
    row=patient_rows(page).nth(index)
    _open_patient_file(page,row)
    scan_gallery(page,record_id,record['source_key'],c['source_url'],storage)
    events=(record.get('history_summary') or {}).get('events') or []
    scan_visit_images(page,record_id,record['source_key'],c['source_url'],storage,events)
    close_patient_file(page)
    bridge('cursor',run_id=RUN,page=number,row=index+1)
    # Advancing a page is a separate checkpoint, safe to repeat after a crash.
    if index+1>=patient_rows(page).count():
     nxt=page.locator('li[role="button"]:visible').filter(has_text='keyboard_arrow_left')
     if nxt.count()!=1 or 'disable' in (nxt.get_attribute('class') or ''):raise Stop('end_of_list','complete')
     turn_page(page,number+1);bridge('cursor',run_id=RUN,page=number+1,row=0)
  finally:context.close()
if __name__=='__main__':
 os.umask(0o077)
 try:main()
 except Stop as e:
  if RUN and e.status!='paused':bridge('stop',run_id=RUN,status=e.status,code=e.code)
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
