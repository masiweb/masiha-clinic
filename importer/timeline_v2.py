"""Read and validate the visible Boghrat All timeline."""
import re
from collections import defaultdict

from media import normalize_jalali_date
from parser import clean, practitioner_key, standalone_goods_event

class AppointmentReview(ValueError):
    def __init__(self, code, **detail):
        super().__init__(code)
        self.detail = detail


TIMELINE_JS = r"""(root,mark)=>{
 // Materialize only date cards for this synchronous read. Keep element
 // references so restoration never depends on row order or selectors.
 const modified=[...root.querySelectorAll('.ehr-date-card')]
   .filter(card=>getComputedStyle(card).contentVisibility==='auto')
   .map(card=>[card,card.getAttribute('style')]);
 try {
  for(const [card] of modified)card.style.setProperty('content-visibility','visible','important');
 const vis=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);
   return r.width>0&&r.height>0&&s.display!=='none'&&s.visibility==='visible' && e.checkVisibility({visibilityProperty:true});};
 const digits=s=>(s||'').replace(/[۰-۹]/g,c=>String('۰۱۲۳۴۵۶۷۸۹'.indexOf(c))).replace(/[٠-٩]/g,c=>String('٠١٢٣٤٥٦٧٨٩'.indexOf(c)));
 const norm=s=>digits(s).replace(/[\s‌:：]/g,'');
 const text=e=>e?.innerText||'';
 const dates=s=>[...digits(s).matchAll(/(1[345]\d{2})\s*[\/.-]\s*(\d{1,2})\s*[\/.-]\s*(\d{1,2})/g)]
    .map(m=>m[1]+'/'+m[2].padStart(2,'0')+'/'+m[3].padStart(2,'0'));
 const rawCodes=s=>[...digits(s).matchAll(/کد[\s\u200c\u200e\u200f\u061c]*نوبت[\s\u200c\u200e\u200f\u061c]*[:：]?[\s\u200c\u200e\u200f\u061c]*(\d+)/g)].map(m=>m[1]);
 const codes=s=>[...new Set(rawCodes(s))];
 const practitionerKey=s=>s.replace(/[يك]/g,c=>c==='ي'?'ی':'ک').replace(/[\s‌]+/g,' ')
    .trim().replace(/^(?:(?:آقای|خانم|آقا|دکتر) )+/,'').toLowerCase();
 const paymentSelector='.ehr-payment-block,[data-card-type="payment"]';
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
   // The date belongs to this card's header, not its free-form content.
   // In a responsive/background tab the header may have zero geometry
   // while Angular has already bound the date in its nested anchor.
   const dateLinks=[...card.querySelectorAll(':scope > .ehr-date-card-dateLink, :scope > .date .ehr-date-card-dateLink')]
     .filter(e=>e.closest('.ehr-date-card')===card);
   const ds=[...new Set(dateLinks.flatMap(e=>[...dates(e.textContent),...dates(text(e))]))];
   const content=[...card.children].filter(e=>e.classList.contains('content')&&vis(e));
   if(content.length!==1)return {index,date:'',appointments:[],records:[],structureError:true};
   const c=content[0];
   const paymentBlocks=[...c.querySelectorAll(paymentSelector)].filter(vis);
   const appts=[...c.querySelectorAll('.ehr-appointment-block')].filter(vis)
    .filter(a=>!a.closest(paymentSelector) && !a.parentElement.closest('.ehr-appointment-block')).map((a,i)=>{
      // Boghrat renders the fingerprint label and its numeric value in
      // separate nodes. Read that field, including its summary-hidden value,
      // rather than depending on rendered line breaks or the card width.
      const fields=[...a.querySelectorAll('div')].filter(e=>
        !e.closest('.ehr-records-section') &&
        e.querySelector(':scope > i.material-icons')?.textContent.trim()==='fingerprint' &&
        /کد[\s\u200c\u200e\u200f]*نوبت/.test(e.textContent||'') &&
        e.querySelector(':scope > b'));
      const structured=fields.map(e=>digits(e.querySelector(':scope > b').textContent).replace(/[\s\u200c\u200e\u200f\u061c]/g,'')).filter(x=>/^\d+$/.test(x));
      let bodyText=text(a);
      // Free-form notes and nested clinical documents may mention other
      // appointments or times. They are not appointment identity fields.
      const nonIdentity=[...a.querySelectorAll('.ehr-records-section, div')].filter(e=>
        e.matches('.ehr-records-section') ||
        (e.querySelector(':scope > b') && /(?:^|\s)توضیحات\s*[:：]/.test(e.textContent||'') &&
         e.querySelector(':scope > i.material-icons')));
      for(const e of nonIdentity){const t=text(e);if(t)bodyText=bodyText.replace(t,'');}
      const visibleCodes=rawCodes(bodyText);
      const representations=fields.length?structured:visibleCodes;
      const cs=[...new Set(representations)];
      // A conflicting visible representation must still stop the write.
      if(fields.length)for(const code of visibleCodes)if(!cs.includes(code))cs.push(code);
      const times=[...digits(bodyText.split('زمان ثبت نوبت')[0]).matchAll(/(?:^|[^\d])([01]?\d|2[0-3])\s*:\s*([0-5]\d)(?!\d)/g)].map(m=>m[1].padStart(2,'0')+':'+m[2]);
      const body=bodyText.replace(/‌/g,' ');
      const explicit=[...new Set([...body.matchAll(/(?:^|\n)\s*وضعیت\s*[:：]\s*([^\n]{1,80})/g)].map(m=>m[1].trim()).filter(Boolean))];
      const statuses=explicit.length?explicit:[...new Set(body.match(/ویزیت شده|غایب در مطب|کنسل شده|لغو شده|در انتظار|رزرو شده/g)||[])];
      const practitioners=[...body.matchAll(/(?:^|\n)\s*(?:(درمانگر|پزشک)\s*[:：]?\s*|assignment_ind\s+)([^\n]+)/g)];
      const names=practitioners.map(m=>m[2].trim()).filter(Boolean);
      const identities=new Set(names.map(practitionerKey));
      const roles=new Set(practitioners.map(m=>m[1]).filter(Boolean));
      const timing=digits(body.split('زمان ثبت نوبت')[0]);
      const range=timing.match(/([01]?\d|2[0-3]):([0-5]\d)\s*(?:تا|–|-)\s*([01]?\d|2[0-3]):([0-5]\d)/);
      return {index:i,code:cs.length===1?cs[0]:'',time:range?range[1].padStart(2,'0')+':'+range[2]:[...new Set(times)].length===1?times[0]:'',codeCount:cs.length,codeRepresentations:Math.max(representations.length,visibleCodes.length),
       end:range?range[3].padStart(2,'0')+':'+range[4]:null,
       duration:digits(body).match(/مدت(?:\s+نوبت)?\s*[:：]?\s*(\d+)\s*دقیقه/)?.[1]??null,
       practitioner:identities.size===1?names[0]:'',
       practitionerConflict:identities.size>1 || roles.size>1,
       practitioner_role:practitioners[0]?.[1]==='پزشک'?'doctor':practitioners[0]?.[1]==='درمانگر'?'therapist':'',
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
   return {index,date:ds.length===1?ds[0]:'',dateCandidates:ds,appointments:appts,paymentCount:paymentBlocks.length,
      paymentConflicts:paymentBlocks.filter(e=>/(?:^|\n)\s*(?:وضعیت|درمانگر|پزشک|خدمات ارائه شده)\s*[:：]/.test(text(e))).length,
      misclassifiedPayments:paymentBlocks.filter(e=>e.matches('.ehr-appointment-block')).length,records,forms,structureError:false};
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
 } finally {
  for(const [card,style] of modified){
   if(style===null){
    card.style.removeProperty('content-visibility');
    card.getAttribute('style'); // Flush Chromium's deferred CSSOM attribute serialization.
    card.removeAttribute('style');
   }
   else card.setAttribute('style',style);
  }
 }
}"""

def payment_card(event):
    kind = event.get("card_type")
    if kind:
        return kind == "payment"
    return (any(event.get(key) for key in ("payment_methods", "discounts", "refunds"))
            and not any(event.get(key) for key in ("time", "status", "practitioner", "service_items", "goods_items"))
            and event.get("charge_total_toman") is None)


def classify(snapshot, history=()):
    """Validate clinical evidence; route uncertain document associations by operator policy."""
    if not snapshot.get("allSelected") or snapshot.get("pending"):
        return {"ready": False, "issues": ["timeline_not_ready"], "items": []}
    cards = snapshot["cards"]
    # Independent history may corroborate a missing presentation field,
    # but never override a contradictory or malformed source date.
    history_dates = defaultdict(list)
    for event in history:
        code = event.get("appointment_code")
        if (code and not payment_card(event) and not standalone_goods_event(event)
                and not event.get("appointment_code_conflict")):
            history_dates[code].append(normalize_jalali_date(event.get("date_jalali")))
    corroborated = []
    resolved = []
    for card in cards:
        candidate = dict(card)
        appts = card.get("appointments", [])
        if (not card.get("date") and not card.get("dateCandidates") and
                not card.get("structureError") and appts):
            codes = [a.get("code") for a in appts]
            if (all(a.get("codeCount")==1 and a.get("code") for a in appts)
                    and len(set(codes))==len(codes)
                    and all(len(history_dates[c])==1 and history_dates[c][0] for c in codes)):
                observed = {history_dates[c][0] for c in codes}
                if len(observed)==1:
                    candidate["date"] = observed.pop()
                    corroborated.append({"reason":"date_corroborated_by_history_code",
                                         "card_type":"appointment","card":card["index"]+1,
                                         "card_count":len(appts)})
        resolved.append(candidate)
    cards = resolved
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
        if event.get("appointment_code") and not payment_card(event):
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

    items, appointments, seen, forms = [], [], {}, []
    details, observations = [], list(corroborated)
    for card in cards:
        date = card["date"]
        valid = bool(normalize_jalali_date(date)) and not card["structureError"]
        # A document-only card may legitimately have no source date.
        # Never relax date/structure checks for actual appointments or forms.
        if card.get("paymentConflicts"):
            issues.add("timeline_payment_type_unconfirmed")
            details.append({"reason": "payment_card_appointment_evidence", "section": "timeline",
                            "card_type": "payment", "card": card["index"]+1, "card_count": card["paymentConflicts"]})
        if card.get("misclassifiedPayments"):
            observations.append({"reason": "payment_card_marked_as_appointment", "card_type": "payment",
                                 "card": card["index"]+1, "card_count": card["misclassifiedPayments"]})
        if card["structureError"] or (not valid and (card["appointments"] or card.get("forms")
                                                    or not (card["records"] or card.get("paymentCount")))):
            issues.add("timeline_date_or_structure_unconfirmed")
        for appointment in card["appointments"]:
            code = appointment["code"]
            reason = None
            if appointment["codeCount"] > 1: reason = "multiple_codes_in_block"
            elif not code or appointment["codeCount"] != 1: reason = "missing_appointment_code"
            elif len(card.get("dateCandidates",[])) > 1: reason = "multiple_dates_in_card"
            elif not normalize_jalali_date(date): reason = "missing_appointment_date"
            elif code in seen: reason = "duplicate_code_same_date" if seen[code] == date else "duplicate_code_different_date"
            if appointment.get("codeRepresentations", 0) > 1 and appointment["codeCount"] == 1:
                observations.append({"reason": "duplicate_code_representation", "card_type": "appointment",
                                     "card": card["index"]+1, "block": appointment["index"]+1,
                                     "code_count": appointment["codeRepresentations"]})
            if reason:
                issues.add("timeline_appointment_identity_unconfirmed")
                details.append({"reason": reason, "section": "timeline", "card_type": "appointment", "appointment_code": code,
                                "date": date, "previous_date": seen.get(code, ""),
                                "card": card["index"]+1, "block": appointment["index"]+1,
                                "code_count": appointment["codeCount"]})
            if code: seen[code] = date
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
                source_dates = attachment["sourceDates"]
                normalized = {normalize_jalali_date(d) for d in source_dates}
                source_date = (next(iter(normalized)) if len(normalized) == 1 and "" not in normalized
                               else normalize_jalali_date(date) if not source_dates else "")
                appointment_date = date if code else ""
                if len(normalized) > 1:
                    issues.add("timeline_attachment_date_unconfirmed")
                    continue
                if explicit and (owner != "appointment" or not source_date):
                    issues.add("timeline_attachment_ownership_unconfirmed" if owner != "appointment"
                               else "timeline_attachment_date_unconfirmed")
                    continue
                if owner == "ambiguous" or not source_date:
                    # Only the patient identity is asserted here. The native
                    # writer chooses the latest verified session for this patient
                    # or leaves the document in the general chart.
                    owner, code, appointment_date = "policy", "", ""
                    basis = "latest_patient_appointment_policy"
                items.append({"card_index": card["index"], "section_index": section["index"],
                              "file_index": attachment["index"], "owner": owner,
                              "appointment_code": code, "appointment_date": appointment_date,
                              "date": source_date,
                              "download_count": 1, "assignment_basis": basis})
    if snapshot.get("expectedForms") is not None and len(forms)!=snapshot["expectedForms"]:
        # Downloadable forms from older UI may be represented as files instead.
        if forms or not items:
            issues.add("timeline_form_count_unconfirmed")
    if snapshot["unclassifiedDownload"] or (snapshot.get("positiveFiles",snapshot["positiveMedia"] and not forms) and not items) or (snapshot["positiveMedia"] and not items and not forms):
        issues.add("timeline_original_unconfirmed")
    return {"ready": not issues, "issues": sorted(issues), "items": items, "appointments": appointments, "forms":forms, "details":details[:30], "observations":observations[:30]}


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
    if summary.get("snapshot_conflict"):
        raise AppointmentReview("financial_reconciliation_review", reason="cumulative_snapshot_mismatch",
                                section="history", card_type="snapshot")
    payment_count = 0
    if "transactions" in summary:
        payment_count = sum(tx.get("type") == "payment" and not tx.get("is_snapshot")
                            for tx in summary["transactions"])
        expected_payments = sum(len(event.get("payment_methods", ())) for event in summary["events"])
        if payment_count != expected_payments:
            raise AppointmentReview("financial_reconciliation_review", reason="financial_transaction_mismatch",
                                    section="history", card_type="payment", transaction_count=payment_count)
    elif any(event.get("payment_methods") and event.get("payments_toman") is None for event in summary["events"]):
        raise AppointmentReview("financial_reconciliation_review", reason="financial_transaction_mismatch",
                                section="history", card_type="payment")
    standalone_discounts = defaultdict(int)
    settlement_gaps = defaultdict(int)
    paid_gaps = []
    receipts = defaultdict(int)
    for event in summary["events"]:
        date = normalize_jalali_date(event.get("date_jalali"))
        if date and payment_card(event):
            receipts[(date,event.get("appointment_code") or "")] += sum(
                item["amount_toman"] for item in event.get("payment_methods", ()))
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
        if (event.get("finance_conflict") or
                (paid is not None and (paid < payments or
                 (paid > payments and (not date or payment_card(event) or not event.get("appointment_code")))))):
            raise AppointmentReview("financial_reconciliation_review", reason="financial_transaction_mismatch",
                                    section="history", card_type=event.get("card_type", "appointment"))
        if paid is not None and paid > payments:
            paid_gaps.append((date,event["appointment_code"],paid-payments))
        corroborated = payments if paid is None else paid
        if settled is not None and settled != corroborated + discounts:
            gap = settled - corroborated - discounts
            # A visit's displayed settlement may include a discount listed
            # separately that day. Reconcile only the positive aggregate gap
            # against independently observed credits, without assigning them
            # to individual visits or posting the displayed settlement twice.
            if gap <= 0 or not date or not event.get("appointment_code"):
                raise AppointmentReview("financial_reconciliation_review", reason="financial_transaction_mismatch", section="history", card_type="appointment")
            settlement_gaps[date] += gap
    if any(gap > standalone_discounts[date] for date, gap in settlement_gaps.items()):
        raise AppointmentReview("financial_reconciliation_review", reason="financial_transaction_mismatch", section="history", card_type="appointment")

    # Corroborate displayed per-visit settlement claims against the actual
    # receipts once. This accounting check does not create an allocation.
    for date, code, gap in sorted(paid_gaps, reverse=True):
        for owner in (code, ""):
            for candidate in sorted(receipts):
                if gap and candidate[1] == owner and (owner or candidate[0] >= date):
                    covered = min(gap, receipts[candidate])
                    receipts[candidate] -= covered
                    gap -= covered
        if gap:
            raise AppointmentReview("financial_reconciliation_review", reason="financial_transaction_mismatch",
                                    section="history", card_type="payment", transaction_count=payment_count)


def merge_appointments(history, timeline):
    """Combine source evidence by code and require date agreement."""
    appointments = {}
    for section, events in (("history", history), ("timeline", timeline)):
        seen = {}
        for event in events:
            code = event.get("appointment_code") or event.get("code")
            date = normalize_jalali_date(event.get("date_jalali") or event.get("date"))
            if event.get("appointment_code_conflict"):
                raise AppointmentReview("appointment_identity_conflict", reason="multiple_codes_in_block",
                                        section=section, card_type=event.get("card_type", "appointment"), code_count=2)
            if section == "history" and standalone_goods_event(event):
                continue
            if payment_card(event):
                if any(event.get(k) for k in ("status", "practitioner", "service_items", "goods_items")):
                    raise AppointmentReview("appointment_identity_conflict", reason="payment_card_appointment_evidence",
                                            section=section, card_type="payment")
                continue
            if event.get("practitioner_conflict") or event.get("practitionerConflict"):
                raise AppointmentReview("appointment_evidence_conflict", reason="conflicting_practitioners",
                                        section=section, card_type="appointment")
            if (not code and event.get("card_type") != "appointment"
                    and not any(event.get(k) for k in ("time", "status", "practitioner"))):
                continue
            reason = None
            if not code: reason = "missing_appointment_code"
            elif not date: reason = "missing_appointment_date"
            elif code in seen: reason = "duplicate_code_same_date" if seen[code] == date else "duplicate_code_different_date"
            if reason:
                raise AppointmentReview("appointment_identity_conflict", reason=reason, section=section,
                                        appointment_code=code or "", date=date or "", previous_date=seen.get(code, ""))
            seen[code] = date
            item = appointments.setdefault(code, {"code": code, "date": date})
            if item["date"] != date:
                raise AppointmentReview("appointment_identity_conflict", reason="history_timeline_date_mismatch",
                                        section=section, appointment_code=code, date=date, previous_date=item["date"])
            for key in ("time", "end", "duration", "practitioner", "practitioner_role", "status", "reason",
                        "service_items", "goods_items", "notes",
                        "verified_service_charge_toman", "verified_goods_charge_toman"):
                value = event.get(key)
                if value or (key.startswith("verified_") and value is not None):
                    if key in {"time", "end", "practitioner", "practitioner_role", "status"} and item.get(key):
                        old = item[key]
                        if key in {"time", "end"}:
                            old, value = clean(old).zfill(5), clean(value).zfill(5)
                        if key == "status":
                            old = "کنسل شده" if old == "لغو شده" else old
                            value = "کنسل شده" if value == "لغو شده" else value
                        if key == "practitioner" and practitioner_key(old) == practitioner_key(value):
                            continue
                        if clean(old) != clean(value):
                            raise AppointmentReview("appointment_evidence_conflict", reason="appointment_field_mismatch",
                                                    section=section, appointment_code=code, date=date, field=key)
                    item[key] = value
    for event in history:
        if standalone_goods_event(event):
            code = event.get("appointment_code") or ""
            if code and code not in appointments:
                raise AppointmentReview("appointment_identity_conflict", reason="goods_sale_code_unmapped",
                                        section="history", card_type=event.get("card_type", "sale"))
    return list(appointments.values())


def goods_sales_from_history(history):
    fields = ("date_jalali", "appointment_code", "goods_items",
              "verified_service_charge_toman", "verified_goods_charge_toman")
    return [{k: event[k] for k in fields if k in event}
            for event in history if standalone_goods_event(event)]
