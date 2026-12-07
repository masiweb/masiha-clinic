"""Read and validate the visible Boghrat All timeline."""
import re
from collections import defaultdict

from media import normalize_jalali_date
from parser import clean

TIMELINE_JS = r"""(root,mark)=>{
 const vis=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
   return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility!=='hidden';};
 const digits=s=>(s||'').replace(/[۰-۹]/g,c=>String('۰۱۲۳۴۵۶۷۸۹'.indexOf(c))).replace(/[٠-٩]/g,c=>String('٠١٢٣٤٥٦٧٨٩'.indexOf(c)));
 const norm=s=>digits(s).replace(/[\s‌:：]/g,'');
 const text=e=>e?.innerText||'';
 const dates=s=>[...digits(s).matchAll(/(1[345]\d{2})\s*[\/.-]\s*(\d{1,2})\s*[\/.-]\s*(\d{1,2})/g)]
    .map(m=>m[1]+'/'+m[2].padStart(2,'0')+'/'+m[3].padStart(2,'0'));
 const codes=s=>[...new Set([...digits(s).matchAll(/کد\s*نوبت\s*[:：]?\s*(\d+)/g)].map(m=>m[1]))];
 const filters=[...root.querySelectorAll('.ehrFilterCont md-checkbox')].filter(vis);
 const all=filters.filter(e=>norm(text(e.querySelector('._md-label span')))==='همه');
 const pending=root.getAttribute('aria-busy')==='true'||
   [...root.querySelectorAll('md-progress-linear,md-progress-circular,[role="progressbar"],[aria-busy="true"],.loading,.spinner,.skeleton,[data-loading="true"]')].some(vis)||/\{\{|در حال بارگذاری|\bloading(?:[. …]*)(?:$|\n)/im.test(text(root));
 const count=label=>{const items=filters.filter(e=>norm(text(e.querySelector('._md-label span')))===label);
   if(items.length!==1)return null;const n=norm(text(items[0].querySelector('._md-label b')));return /^\d+$/.test(n)?Number(n):null;};
 const empty=text(root).split(/\n/).some(line=>
   /^(?:(?:هیچ\s+)?(?:موردی|مدرکی|فرمی|سابقه‌ای|اطلاعاتی)\s*(?:یافت نشد|وجود ندارد|ثبت نشده(?: است)?)|no (?:records|results|items|data)(?: found)?)$/i.test(line.trim()));
 const mediaCounts=['عکسها','مدارک','فرمها'].map(count);
 const download=e=>[...e.querySelectorAll('button,a')].filter(x=>vis(x)&&
 /دانلود|download|file_download|cloud_download/i.test((x.innerText||'')+' '+(x.getAttribute('aria-label')||'')+' '+(x.getAttribute('title')||'')+' '+(x.querySelector('md-icon, i.material-icons')?.textContent||'')+' '+(x.tagName==='A'&&x.hasAttribute('download')?'download':'')));
 if(mark)root.querySelectorAll('[data-masiha-timeline-file]').forEach(e=>e.removeAttribute('data-masiha-timeline-file'));
 if(mark)root.querySelectorAll('[data-masiha-timeline-form]').forEach(e=>e.removeAttribute('data-masiha-timeline-form'));
 const cards=[...root.querySelectorAll('.ehr-date-card')].filter(vis).map((card,index)=>{
   const dateLinks=[...card.querySelectorAll('.ehr-date-card-dateLink')].filter(vis);
   const ds=[...new Set(dateLinks.flatMap(e=>dates(text(e))))];
   const content=[...card.children].filter(e=>e.classList.contains('content')&&vis(e));
   if(content.length!==1)return {index,date:'',appointments:[],records:[],structureError:true};
   const c=content[0];
   const appts=[...c.querySelectorAll('.ehr-appointment-block')].filter(vis).map((a,i)=>{
      const cs=codes(text(a));
      const times=[...digits(text(a).split('زمان ثبت نوبت')[0]).matchAll(/(?:^|[^\d])([01]?\d|2[0-3])\s*:\s*([0-5]\d)(?!\d)/g)].map(m=>m[1].padStart(2,'0')+':'+m[2]);
      const body=text(a).replace(/‌/g,' ');
      const explicit=[...new Set([...body.matchAll(/(?:^|\n)\s*وضعیت\s*[:：]\s*([^\n]{1,80})/g)].map(m=>m[1].trim()).filter(Boolean))];
      const statuses=explicit.length?explicit:[...new Set(body.match(/ویزیت شده|غایب در مطب|کنسل شده|لغو شده|در انتظار|رزرو شده/g)||[])];
      const field=pattern=>body.match(pattern)?.[1]?.trim()||'';
      const timing=digits(body.split('زمان ثبت نوبت')[0]);
      const range=timing.match(/([01]?\d|2[0-3]):([0-5]\d)\s*(?:تا|–|-)\s*([01]?\d|2[0-3]):([0-5]\d)/);
      return {index:i,code:cs.length===1?cs[0]:'',time:range?range[1].padStart(2,'0')+':'+range[2]:[...new Set(times)].length===1?times[0]:'',codeCount:cs.length,
       end:range?range[3].padStart(2,'0')+':'+range[4]:null,
       duration:digits(body).match(/مدت(?:\s+نوبت)?\s*[:：]?\s*(\d+)\s*دقیقه/)?.[1]??null,
       practitioner:field(/(?:درمانگر|پزشک|assignment_ind)\s*[:：]?\s*([^\n]+)/),
       status:statuses.length===1?statuses[0]:''};
   });
   const sections=[...c.querySelectorAll('.ehr-records-section')].filter(vis).filter(e=>!e.parentElement.closest('.ehr-records-section'));
   const records=sections.map((s,i)=>{
    const files=download(s);
    if(mark)files.forEach((e,j)=>e.setAttribute('data-masiha-timeline-file',index+'-'+i+'-'+j));
    const enclosing=s.closest('.ehr-appointment-block');
    const sectionCodes=codes(text(s));
    const attachments=files.map((control,j)=>{
     let explicit=[],sourceDates=[],general=false;
     for(let e=control;e&&s.contains(e);e=e.parentElement){
      const body=text(e);
      if(!explicit.length && (e===s || download(e).length<=1))explicit=codes(body);
      if(!sourceDates.length && (e===s ? files.length===1 : download(e).length<=1)){
       sourceDates=[...new Set([...digits(body).matchAll(/(?:تاریخ (?:مدرک|بارگذاری|فایل|ثبت فرم)|ثبت)\s*[:：]\s*(1[345]\d{2}\s*[\/.-]\s*\d{1,2}\s*[\/.-]\s*\d{1,2})/g)]
         .flatMap(m=>dates(m[1])))];
      }
      if((e===s || download(e).length<=1)&&/مدارک عمومی|بدون نوبت/.test(body))general=true;
     }
     return {index:j,explicitCodes:[...new Set([...explicit,...(enclosing?codes(text(enclosing)):[])])],
       sourceDates,general};
    });
    return {
    index:i,downloadCount:files.length,attachments,imageCount:[...s.querySelectorAll('img')].filter(vis).length,
    enclosingAppointment:s.closest('.ehr-appointment-block')?codes(text(s.closest('.ehr-appointment-block'))):[],
    explicitCodes:codes(text(s))
   };});
   const forms=[...c.querySelectorAll('.ehr-form-card')].filter(vis).map((f,i)=>{
    const buttons=[...f.querySelectorAll('button[ng-click^="quickViewForm("]')].filter(vis)
       .filter(b=>/مشاهده/.test(b.getAttribute('aria-label')||text(b)));
    const titles=[...f.querySelectorAll('.formCont.hidesOnSummary .smallBtnGroup > p')].filter(vis);
    if(mark&&buttons.length===1)buttons[0].setAttribute('data-masiha-timeline-form',index+'-'+i);
    return {index:i,controlCount:buttons.length,title:titles.length===1?text(titles[0]).trim():'',
      explicitDates:[...new Set(dates(text(f)))],explicitCodes:codes(text(f))};
   });
   return {index,date:ds.length===1?ds[0]:'',appointments:appts,records,forms,structureError:false};
 });
 return {allSelected:all.length===1&&all[0].getAttribute('aria-checked')==='true',
   pending, unresolvedPagination:[...root.querySelectorAll('li[role="button"],button,a')].some(e=>vis(e)&&
    /^(?:بیشتر|نمایش بیشتر|load more|next page|keyboard_arrow_left)$/i.test(text(e).trim())&&
    !e.disabled&&e.getAttribute('aria-disabled')!=='true'&&!/disable/.test(e.className)),
   expectedAppointments:count('نوبتها'),
   positiveMedia:mediaCounts.some(value=>value>0),
   expectedForms:count('فرمها'),positiveFiles:mediaCounts.slice(0,2).some(value=>value>0),
   emptyConfirmed:empty||(count('نوبتها')===0&&mediaCounts.every(value=>value===0)),
   unclassifiedDownload:download(root).some(x=>!x.closest('.ehr-records-section')),
   cards};
}"""

def classify(snapshot, history=()):
    """Validate loaded counts and assign only owners supported by source evidence."""
    if not snapshot.get("allSelected") or snapshot.get("pending"):
        return {"ready": False, "issues": ["timeline_not_ready"], "items": []}
    cards = snapshot["cards"]
    issues = set()
    if not cards and not snapshot.get("emptyConfirmed"):
        issues.add("timeline_empty_unconfirmed")
    if (snapshot["expectedAppointments"] is None
            or sum(len(card["appointments"]) for card in cards) != snapshot["expectedAppointments"]
            or snapshot["unresolvedPagination"]):
        issues.add("timeline_count_unconfirmed")
    date_codes = defaultdict(set)
    date_times = defaultdict(lambda: defaultdict(set))

    def remember(date, code, clock):
        date_codes[date].add(code)
        if code and clock:
            m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(clock).strip())
            if m:
                date_times[date][code].add(f"{int(m[1]):02}:{m[2]}")

    for card in cards:
        for a in card["appointments"]:
            remember(card["date"], a["code"], a.get("time"))
    for event in history:
        if event.get("appointment_code"):
            remember(normalize_jalali_date(event.get("date_jalali")),
                     event["appointment_code"], event.get("time"))

    def last_appointment(date):
        owners = date_codes[date]
        times = date_times[date]
        if not owners or "" in owners or any(len(times[code]) != 1 for code in owners):
            return ""
        latest = max(next(iter(times[code])) for code in owners)
        matches = [code for code in owners if latest in times[code]]
        return matches[0] if len(matches) == 1 else ""

    items, appointments, seen, forms = [], [], set(), []
    for card in cards:
        date = card["date"]
        valid = bool(normalize_jalali_date(date)) and not card["structureError"]
        if not valid:
            issues.add("timeline_date_or_structure_unconfirmed")
        for appointment in card["appointments"]:
            code = appointment["code"]
            if not code or appointment["codeCount"] != 1 or code in seen:
                issues.add("timeline_appointment_identity_unconfirmed")
            seen.add(code)
            appointments.append({**appointment, "date": date})
        for form in card.get("forms",[]):
            if (not valid or form["controlCount"]!=1 or not form["title"] or
                    len(form["explicitDates"])>1):
                issues.add("timeline_form_structure_unconfirmed")
            forms.append({"card_index":card["index"],"form_index":form["index"],
                          "title":form["title"],"date":form["explicitDates"][0] if form["explicitDates"] else date})
        for section in card["records"]:
            if not section["attachments"] and section["imageCount"]:
                issues.add("timeline_original_unconfirmed")
            owners = date_codes[date]
            for attachment in section["attachments"]:
                explicit = set(attachment["explicitCodes"])
                general = attachment["general"]
                code = ""
                basis = ""
                if not valid or "" in owners or (general and explicit):
                    owner = "ambiguous"
                elif len(explicit) == 1 and explicit <= owners:
                    owner = "appointment"
                    code = next(iter(explicit))
                    basis = "explicit"
                elif not explicit and (general or not owners):
                    owner = "general"
                elif not explicit and len(owners) == 1:
                    owner = "appointment"
                    code = next(iter(owners))
                    basis = "single_appointment"
                elif not explicit and not general:
                    # Owner is the verified patient timeline; association to the
                    # last appointment is the operator's policy, not source evidence.
                    code = last_appointment(date)
                    owner = "appointment" if code else "ambiguous"
                    basis = "last_appointment_policy" if code else ""
                else:
                    owner = "ambiguous"
                if owner == "ambiguous":
                    issues.add("timeline_attachment_ownership_unconfirmed")
                source_dates = attachment["sourceDates"]
                if len(source_dates) > 1:
                    issues.add("timeline_attachment_date_unconfirmed")
                items.append({"card_index": card["index"], "section_index": section["index"],
                              "file_index": attachment["index"], "owner": owner,
                              "appointment_code": code, "appointment_date": date,
                              "date": source_dates[0] if source_dates else date,
                              "download_count": 1, "assignment_basis": basis})
    if snapshot.get("expectedForms") is not None and len(forms)!=snapshot["expectedForms"]:
        # Downloadable forms from older UI may be represented as files instead.
        if forms or not items:
            issues.add("timeline_form_count_unconfirmed")
    if snapshot["unclassifiedDownload"] or (snapshot.get("positiveFiles",snapshot["positiveMedia"] and not forms) and not items) or (snapshot["positiveMedia"] and not items and not forms):
        issues.add("timeline_original_unconfirmed")
    return {"ready": not issues, "issues": sorted(issues), "items": items, "appointments": appointments, "forms":forms}


def read_structure(root):
    return classify(root.evaluate(TIMELINE_JS, False))


ALL_SELECTOR = ".ehrFilterCont md-checkbox:visible"


def select_all(root, call):
    controls = root.locator(ALL_SELECTOR).filter(has=root.page.locator(
        "._md-label span", has_text=re.compile(r"^\s*همه\s*$")
    ))
    if controls.count() != 1:
        return False
    if call(controls.get_attribute, "aria-checked") != "true":
        call(controls.click)
    return True


def scroll_timeline(root, call):
    # Drive the actual viewport so lazy-rendered cards have a chance to appear.
    # A virtualized or truncated list fails the appointment count check.
    return call(root.evaluate, """root=>{
      const cards=[...root.querySelectorAll('.ehr-date-card')];
      const origin=cards[0]||root;
      let active=false;
      for(let node=origin;node&&node!==document.body;node=node.parentElement){
       if(!/auto|scroll/.test(getComputedStyle(node).overflowY)||node.scrollHeight<=node.clientHeight)continue;
       if(node.scrollTop+node.clientHeight<node.scrollHeight-2){
        node.scrollTop+=Math.max(1,node.clientHeight);
        active=true;
       }
      }
      return active;
    }""")



def validate_history_finance(summary, appointments=()):
    codes_by_date = defaultdict(set)
    for appointment in appointments:
        codes_by_date[appointment["date"]].add(appointment["code"])
    for event in summary["events"]:
        code = event.get("appointment_code")
        date = normalize_jalali_date(event.get("date_jalali"))
        if code and date:
            codes_by_date[date].add(code)

    standalone_discounts = defaultdict(int)
    settlement_gaps = defaultdict(int)
    for event in summary["events"]:
        date = normalize_jalali_date(event.get("date_jalali"))
        if date and not event.get("appointment_code"):
            standalone_discounts[date] += sum(item["amount_toman"] for item in event.get("discounts", []))

    for event in summary["events"]:
        payments = sum(item["amount_toman"] for item in event.get("payment_methods", []))
        discounts = sum(item["amount_toman"] for item in event.get("discounts", []))
        paid = event.get("payments_toman")
        settled = event.get("settled_toman")
        date = normalize_jalali_date(event.get("date_jalali"))
        # A standalone discount is not a payment and does not require
        # appointment ownership. Preserve its own date; the native writer
        # resolves only genuinely undated discounts to the latest visit.
        unresolved = not event.get("appointment_code") and (
            payments and len(codes_by_date[date]) > 1
        )
        if (event.get("finance_conflict") or unresolved
                or (paid is not None and paid != payments)):
            raise ValueError("financial_reconciliation_review")
        if settled is not None and settled != payments + discounts:
            gap = settled - payments - discounts
            # A visit's displayed settlement may include a discount listed
            # separately that day. Reconcile only the positive aggregate gap
            # against independently observed credits, without assigning them
            # to individual visits or posting the displayed settlement twice.
            if gap <= 0 or not date or not event.get("appointment_code"):
                raise ValueError("financial_reconciliation_review")
            settlement_gaps[date] += gap
    if any(gap > standalone_discounts[date] for date, gap in settlement_gaps.items()):
        raise ValueError("financial_reconciliation_review")


def merge_appointments(history, timeline):
    """Combine source evidence by code and require date agreement."""
    appointments = {}
    for events in (history, timeline):
        seen = set()
        for event in events:
            code = event.get("appointment_code") or event.get("code")
            date = normalize_jalali_date(event.get("date_jalali") or event.get("date"))
            if not code and not any(event.get(k) for k in ("time", "status", "practitioner")):
                continue
            if not code or not date or code in seen:
                raise ValueError("appointment_identity_conflict")
            seen.add(code)
            item = appointments.setdefault(code, {"code": code, "date": date})
            if item["date"] != date:
                raise ValueError("appointment_identity_conflict")
            for key in ("time", "end", "duration", "practitioner", "status", "reason",
                        "service_items", "goods_items", "notes"):
                value = event.get(key)
                if value:
                    if key in {"time", "practitioner", "status"} and item.get(key):
                        old = item[key]
                        if key == "time":
                            old, value = old.zfill(5), value.zfill(5)
                        if key == "status":
                            old = "کنسل شده" if old == "لغو شده" else old
                            value = "کنسل شده" if value == "لغو شده" else value
                        if clean(old) != clean(value):
                            raise ValueError("appointment_evidence_conflict")
                    item[key] = value
    return list(appointments.values())
