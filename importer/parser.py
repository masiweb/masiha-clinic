"""Pure DOM-text normalization. No network, login or application-state access."""
import hashlib
import re
import unicodedata
from urllib.parse import urljoin, urlparse


def latin(value):
    return str(value).translate(
        str.maketrans(
            "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
            "01234567890123456789",
        )
    )


def source_text(value):
    text=str(value)
    # Boghrat panel text can arrive with visible JSON-style escapes already
    # embedded in the DOM text. Decode only the harmless display escapes we
    # expect; do not run a general unicode_escape codec on patient content.
    return (
        text.replace("\\r\\n","\n")
            .replace("\\n","\n")
            .replace("\\r","\n")
            .replace("\\t","\t")
            .replace("\\/","/")
    )


def clean(value):
    return re.sub(
        r"\s+",
        " ",
        unicodedata.normalize("NFKC", latin(source_text(value)))
        .replace("ي", "ی")
        .replace("ك", "ک"),
    ).strip()


def identity_text(value):
    """Normalize digits and invisible display controls without joining fields."""
    text = unicodedata.normalize("NFKC", latin(source_text(value)))
    return "".join(char for char in text if unicodedata.category(char) != "Cf")


_MOBILE_SPAN = re.compile(r"[+0-9(][+0-9().\-‐‑–— \t]*")
_MOBILE_SEPARATOR = r"[().\-‐‑–— \t]*"
_MOBILE_TOKEN = re.compile(
    r"(?<![0-9])(?:0|\+98|0098|98)" + _MOBILE_SEPARATOR +
    r"9(?:" + _MOBILE_SEPARATOR + r"[0-9]){9}(?![0-9])"
)


def ordered_mobiles(value):
    numbers = []
    for span in _MOBILE_SPAN.finditer(identity_text(value)):
        fragment = span.group()
        tokens = list(_MOBILE_TOKEN.finditer(fragment))
        # Reject a partial match inside a longer phone-like number.
        if len(tokens) == 1 and re.search(r"[+0-9]", _MOBILE_TOKEN.sub("", fragment)):
            continue
        for token in tokens:
            digits = re.sub(r"[^0-9]", "", token.group())
            mobile = "0" + digits[-10:]
            if mobile not in numbers:
                numbers.append(mobile)
    return numbers


def mobile_candidates(value):
    return set(ordered_mobiles(value))


def allowed_link(href, base):
    url = urljoin(base, href)
    parsed = urlparse(url)
    if (
        parsed.scheme == "https"
        and parsed.hostname in ("app.boghrat.com", "account.boghrat.com")
        and not parsed.username
        and not parsed.password
        and parsed.port in (None, 443)
    ):
        return url
    return None


def extract_profile(personal):
    text = clean(personal)

    def first(pattern):
        match = re.search(pattern, text, re.I)
        return clean(match.group(1)) if match else ""

    def digits(pattern):
        return latin(first(pattern))

    return {
        "mobile": digits(r"موبایل:\s*([0-9۰-۹٠-٩]+)"),
        "phone_home": digits(r"تلفن منزل:\s*([0-9۰-۹٠-٩]+)"),
        "referral_source": first(
            r"معرف:\s*(.+?)(?=\s+ثبت در بقراط:|\s+ثبت در مطب:|\s+کد ملی:|\s+نام پدر:|\s+تاریخ تولد:|\s+آدرس:|$)"
        ),
        "source_registered_jalali": digits(
            r"ثبت در بقراط:\s*([0-9۰-۹٠-٩/\-]+)"
        ),
        "clinic_registered_jalali": digits(
            r"ثبت در مطب:\s*([0-9۰-۹٠-٩/\-]+)"
        ),
        "national_id": digits(r"کد ملی:\s*([0-9۰-۹٠-٩]{10})(?![0-9۰-۹٠-٩])"),
        "father_name": first(
            r"نام پدر:(.*?)(?=\s+وضعیت تاهل:|\s+وضعیت تأهل:|\s+تاریخ تولد:|\s+شغل:|\s+تحصیلات:|\s+قد:|\s+آدرس:|\s+بیماری(?:\s+های|‌های)\s+خاص:|\s+assignment\s+فرم|$)"
        ),
        "marital_status": first(
            r"وضعیت (?:تاهل|تأهل):\s*(.+?)(?=\s+تاریخ تولد:|\s+آدرس:|\s+بیماری(?:\s+های|‌های)\s+خاص:|\s+assignment\s+فرم|$)"
        ),
        "birth_jalali": digits(r"تاریخ تولد:\s*([0-9۰-۹٠-٩/\-]+)"),
        "address": first(
            r"آدرس:\s*(.+?)(?=\s+بیماری های خاص:|\s+بیماری‌های خاص:|\s+assignment\s+فرم|$)"
        ),
        "medical_conditions": clean(
            (re.search(r"بیماری(?:\s+های|‌های)\s+خاص:[ \t]*([^\n\r]*)", source_text(personal), re.I) or [None, ""])[1]
        ),
        "occupation": first(
            r"شغل:\s*(.+?)(?=\s+تحصیلات:|\s+قد:|\s+آدرس:|\s+بیماری(?:\s+های|‌های)\s+خاص:|$)"
        ),
        "education": first(
            r"تحصیلات:\s*(.+?)(?=\s+شغل:|\s+قد:|\s+آدرس:|\s+بیماری(?:\s+های|‌های)\s+خاص:|$)"
        ),
        "height_cm": money_number(first(r"قد:\s*([0-9۰-۹٠-٩]+)")),
    }


# Grouped amounts use either a comma, an Arabic thousands separator, or spaces.
MONEY_AMOUNT = r"(?:[0-9]{1,3}(?:[,٬، ][0-9]{3})+|[0-9]+)(?![0-9]|[,٬،]\s*[0-9])"


def money_number(value):
    text = clean(value)
    match = re.search(r"-?" + MONEY_AMOUNT, text)
    if not match:
        return None
    try:
        return int(re.sub(r"[,٬، ]", "", match.group(0)))
    except ValueError:
        return None


def split_services(value):
    text = clean(value)
    if not text:
        return []
    items = []
    # Preserve thousands separators and parentheses in service names.
    parts = []
    start = depth = 0
    for i, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        elif depth == 0 and (char == "،" or
                (char == "," and re.search(rf"\(-?{MONEY_AMOUNT}\)\s*$", text[start:i]))):
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    for part in parts:
        part = clean(part)
        if not part:
            continue
        match = re.fullmatch(rf"(.*?)\s*\((-?{MONEY_AMOUNT})\)", part)
        name = clean(match.group(1)) if match else part
        amount = money_number(match.group(2)) if match else None
        # A visible multiplier is a count of individual service occurrences;
        # the parenthesized amount is the price per occurrence.
        repeated = re.fullmatch(r"([1-9]\d{0,2})\s*[×xX⨯]\s*(.+)", name)
        if repeated:
            count, name = int(repeated.group(1)), clean(repeated.group(2))
        else:
            count = 1
        if name:
            items.extend({"name": name, "amount_toman": amount} for _ in range(count))
    return items


def split_goods(value, *, verified_only=False):
    text = clean(value)
    if not text:
        return []
    items = []
    # English commas delimit items only when the next item has explicit quantity.
    qty = r"\d+(?:[.٫]\d{1,3})?"
    cross = r"[×xX⨯]"
    text = re.sub(r"[\u200e\u200f\u061c]", "", text)
    for part in re.split(rf"\s*(?:،|,(?=\s*{qty}\s*{cross}))\s*", text):
        part = clean(part)
        if not part:
            continue
        match = re.fullmatch(rf"({qty})\s*{cross}\s*(.+)", part)
        suffix = re.fullmatch(rf"(.+?)\s*{cross}\s*({qty})", part) if not match else None
        if match or suffix:
            number, name = match.groups() if match else (suffix[2], suffix[1])
            quantity = float(number.replace("٫", ".")) if "." in number or "٫" in number else int(number)
            items.append({"quantity": quantity, "name": clean(name)})
        else:
            items.append({"quantity": None if verified_only else 1, "name": part})
    return items


def normalize_form_name(value):
    name=clean(value)
    for prefix in ("assignment ", "adjust ", "more_horiz "):
        if name.startswith(prefix):
            name=name[len(prefix):].strip()
    return name[:160] or "فرم"


def normalize_form_answer(value):
    value=clean(value).lstrip(":： ").strip()
    value=re.sub(r"\s*\(\s*[-–—]\s*\)\s*$","",value).strip()
    return "" if re.fullmatch(r"[-–—\s]*",value) else value[:2000]


def extract_form_fields(forms):
    out=[]
    noise_prefixes=(
        "اطلاعات مراجعه کننده","close","person اطلاعات شخصی",
        "history سوابق ویزیت و پرداخت","assignment فرم","more_horiz",
        "print","فقط سوالات دارای جواب نمایش داده شود","adjust فرم",
    )
    for raw_name,content in (forms or {}).items():
        form_name=normalize_form_name(raw_name)
        lines=[clean(x) for x in source_text(content).splitlines() if clean(x)]
        submitted=""
        for line in lines:
            m=re.search(r"\(\s*ثبت:\s*(1[2345]\d{2}/\d{1,2}/\d{1,2})\s*\)",line)
            if m:
                submitted=m.group(1)
                break
        if submitted:
            out.append({"form_name":form_name,"field_name":"تاریخ ثبت فرم","field_value":submitted,"field_type":"date","is_meta":True})

        start_at=0
        for idx,line in enumerate(lines):
            if line.startswith("adjust فرم"):
                start_at=idx+1
                break
        lines=lines[start_at:]
        i=0
        order=0
        while i<len(lines):
            line=lines[i]
            if not line or line=="(-)" or any(line.startswith(p) for p in noise_prefixes) or re.fullmatch(r"\(\s*ثبت:.*\)",line):
                i+=1
                continue

            label=value=""
            consumed=1

            # Question mark is the strongest boundary for Persian questionnaire labels.
            if "؟" in line:
                head,tail=line.split("؟",1)
                label=clean(head)+" ؟"
                value=normalize_form_answer(tail)
                if not value and i+1<len(lines):
                    nxt=lines[i+1]
                    if nxt!="(-)" and not any(nxt.startswith(p) for p in noise_prefixes) and "؟" not in nxt and ":" not in nxt:
                        value=normalize_form_answer(nxt)
                        consumed=2
            elif ":" in line:
                head,tail=line.split(":",1)
                label=clean(head)
                value=normalize_form_answer(tail)
                if not value and i+1<len(lines):
                    nxt=lines[i+1]
                    if nxt!="(-)" and not any(nxt.startswith(p) for p in noise_prefixes) and "؟" not in nxt:
                        value=normalize_form_answer(nxt)
                        consumed=2

            if label and label not in ("ثبت","اطلاعات مراجعه کننده"):
                field_type="date" if "تاریخ" in label else "text"
                out.append({
                    "form_name":form_name,
                    "field_name":label[:160],
                    "field_value":value,
                    "field_type":field_type,
                    "is_meta":False,
                    "sort_order":order,
                })
                order+=1
            i+=consumed
    return out


PRACTITIONER_FIELD = re.compile(r"^(?:(درمانگر|پزشک)\s*[:：]\s*|assignment_ind\s+)(.+)$")
HISTORY_CARD_TYPES = {"[[masiha:appointment]]": "appointment", "[[masiha:payment]]": "payment",
                      "[[masiha:sale]]": "sale"}


def standalone_goods_event(event):
    """Recognize a sale, not a clinical appointment with a missing ID."""
    kind = event.get("card_type")
    if not event.get("goods_items") or kind == "appointment":
        return False
    if any(event.get(k) for k in ("status", "practitioner", "service_items", "reason")):
        return False
    return kind in ("payment", "sale") or (not kind and not event.get("appointment_code") and not event.get("time"))



def practitioner_key(name):
    value = clean(name).replace("‌", " ")
    value = " ".join(value.split())
    return re.sub(r"^(?:(?:آقای|خانم|آقا|دکتر)\s+)+", "", value).casefold()


def extract_history_summary(history, *, verified_only=False):
    raw_lines = [line.strip() for line in source_text(history).splitlines() if clean(line)]
    if verified_only:
        # A visible field value may wrap into its own DOM line. Join only
        # recognized labels with their values, never two independent cards.
        field_only = re.compile(r"(?:[\w_]+\s+)?(?:کد[\s‌]*نوبت|خدمات ارائه شده|کالاهای ثبت شده|هزینه خدمات|هزینه کالا(?:ها)?|مجموع پرداختی|مجموع تسویه حساب|توضیحات)\s*[:：]\s*$")
        field_boundary = re.compile(r"^(?:\[\[masiha:|(?:[\w_]+\s+)?(?:کد[\s‌]*نوبت|ساعت|مدت(?: نوبت)?|درمانگر|پزشک|بابت|به صورت|وضعیت|زمان ثبت نوبت|نحوه ثبت نوبت|توضیحات|خدمات ارائه شده|کالاهای ثبت شده|هزینه خدمات|هزینه کالا(?:ها)?|بدهی|بستانکاری|مجموع پرداختی|مجموع تسویه حساب|درآمد خدمات|درآمد کالاها|پرداختی[ ها‌]*|بازگشت وجه|تخفیف[ ها‌]*|مابه[ ‌]التفاوت)\s*[:：]|(?:شنبه|یکشنبه|دوشنبه|سه[ ‌]شنبه|چهارشنبه|پنجشنبه|جمعه)\s*-|\d{4}/\d{1,2}/\d{1,2}$|\(?\s*\d[\d,٬، ]*\)?(?:\s+تومان.*)?$|تومان(?:\s|$)|ساعت\s*\d{1,2}:\d{2}|مدت(?: نوبت)?\s*\d+\s*دقیقه|assignment_ind\s|history\s|adjust\s|print$)")
        normalized = []
        i = 0
        while i < len(raw_lines):
            line = raw_lines[i]
            value = clean(line)
            if field_only.fullmatch(value) and i+1 < len(raw_lines) and not field_boundary.search(clean(raw_lines[i+1])):
                # Code and numeric fields are handled separately below.
                line += " " + raw_lines[i+1]
                i += 1
            elif field_only.fullmatch(value) and i+1 < len(raw_lines):
                nxt = clean(raw_lines[i+1])
                if re.fullmatch(rf"{MONEY_AMOUNT}(?:\s+تومان)?", nxt) and re.search(r"کد|هزینه|مجموع", value):
                    line += " " + raw_lines[i+1]
                    i += 1
            if re.search(r"خدمات ارائه شده\s*[:：]", clean(line)):
                while i+1 < len(raw_lines) and re.fullmatch(
                        rf"[1-9]\d{{0,2}}\s*[×xX⨯]\s*.+\s*\(-?{MONEY_AMOUNT}\)",
                        clean(raw_lines[i+1])):
                    i += 1
                    line += "، " + raw_lines[i]
            if re.search(r"کالاهای ثبت شده\s*[:：]", clean(line)):
                while i+1 < len(raw_lines) and re.match(r"^\d+(?:[.٫]\d{1,3})?\s*[×xX⨯]\s*\S", clean(raw_lines[i+1])):
                    i += 1
                    line += "، " + raw_lines[i]
            if re.match(r"^(?:[\w_]+\s+)?توضیحات\s*[:：]", clean(line)):
                while i+1 < len(raw_lines) and not field_boundary.search(clean(raw_lines[i+1])):
                    i += 1
                    line += " " + raw_lines[i]
            normalized.append(line)
            i += 1
        raw_lines = normalized
    lines = [clean(line) for line in raw_lines]
    events = []
    current = {}
    finance_summary = {}
    snapshot_conflict = False
    context_date = ""
    discount_layouts = {}

    summary_labels = {
        "درآمد خدمات": "service_revenue_toman",
        "درآمد کالاها": "goods_revenue_toman",
        "پرداختی ها": "payments_toman",
        "پرداختی‌ها": "payments_toman",
        "بازگشت وجه": "refunds_toman",
        "تخفیف ها": "discounts_toman",
        "تخفیف‌ها": "discounts_toman",
        "مابه التفاوت": "difference_toman",
        "مابه‌التفاوت": "difference_toman",
    }

    def flush():
        nonlocal current
        has_details = any(current.get(key) for key in (
            "appointment_code", "date_jalali", "status", "services", "goods", "notes",
            "practitioner", "debt", "credit_toman", "payment_methods", "refunds", "discounts",
        ))
        has_totals = any(key in current for key in ("payments_toman", "settled_toman", "service_cost_toman", "explicit_goods_charge_toman"))
        current.pop("inherited_date", None)
        if has_details or has_totals:
            charge = current.get("service_cost_toman", 0 if "explicit_goods_charge_toman" in current else None)
            if charge is not None:
                explicit_goods = current.get("explicit_goods_charge_toman")
                current["charge_total_toman"] = charge if explicit_goods is None else charge + explicit_goods
                if explicit_goods is not None:
                    current["verified_service_charge_toman"] = charge
                    current["verified_goods_charge_toman"] = explicit_goods
                    current["goods_cost_toman"] = explicit_goods
                priced_services = current.get("service_items") or []
                if priced_services and all(item.get("amount_toman") is not None for item in priced_services):
                    service_total = sum(int(item["amount_toman"]) for item in priced_services)
                    current["service_items_total_toman"] = service_total
                    goods = current.get("goods_items") or []
                    if explicit_goods is not None and charge != service_total and verified_only:
                        current["finance_conflict"] = True
                    elif goods and explicit_goods is None and charge >= service_total:
                        goods_total = charge - service_total
                        current["goods_cost_toman"] = goods_total
                        current["verified_service_charge_toman"] = service_total
                        current["verified_goods_charge_toman"] = goods_total
                        if len(goods) == 1 and not verified_only:
                            goods[0]["amount_toman"] = goods_total
                goods = current.get("goods_items") or []
                if verified_only and goods:
                    if not priced_services and not current.get("services") and explicit_goods is None:
                        # The source provides only a goods sale and one total.
                        current["verified_service_charge_toman"] = 0
                        current["verified_goods_charge_toman"] = charge
                        current["goods_cost_toman"] = charge
                    # An aggregate may identify a single good's total, never
                    # divide a combined amount among different goods.
                    if len(goods) == 1 and current.get("verified_goods_charge_toman") is not None:
                        goods[0]["amount_toman"] = current["verified_goods_charge_toman"]
            current["discounts_toman"] = sum(
                int(item.get("amount_toman") or 0)
                for item in (current.get("discounts") or [])
            )
            events.append(current)
        current = {}
        discount_layouts.clear()

    for index, line in enumerate(lines):
        if verified_only and line in ("[[masiha:history_page]]", "[[masiha:card_end]]"):
            flush()
            if line == "[[masiha:history_page]]":
                context_date = ""
            continue
        if verified_only and line in HISTORY_CARD_TYPES:
            flush()
            current["card_type"] = HISTORY_CARD_TYPES[line]
            if context_date:
                current["date_jalali"] = context_date
                current["inherited_date"] = True
            continue
        if verified_only:
            note = re.match(r"^(?:[\w_]+\s+)?توضیحات\s*[:：]\s*(.*)$", line)
            if note:
                current["notes"] = note.group(1)
                continue
        for label, key in summary_labels.items():
            match = re.search(re.escape(label) + rf":\s*(-?{MONEY_AMOUNT})", line)
            if match:
                value = money_number(match.group(1))
                if value is not None:
                    if key in finance_summary and finance_summary[key] != value:
                        snapshot_conflict = True
                    finance_summary[key] = value

        match = re.fullmatch(
            r"(?:(?:شنبه|یکشنبه|دوشنبه|سه شنبه|سه‌شنبه|چهارشنبه|پنجشنبه|جمعه)\s*-\s*)?"
            r"(1[2345]\d{2}/\d{1,2}/\d{1,2})",
            line,
        )
        if match:
            inherited = current.pop("inherited_date", False)
            if not inherited and (current.get("appointment_code") or current.get("date_jalali")):
                flush()
            current["date_jalali"] = context_date = match.group(1)

        match = re.search(r"ساعت\s*([0-2]?\d:[0-5]\d)", line)
        if match:
            current["time"] = match.group(1)

        duration = re.search(r"مدت(?:\s+نوبت)?\s*[:：]?\s*(\d+)\s*دقیقه", line)
        if duration:
            current["duration"] = duration.group(1)
        time_range = re.search(r"ساعت\s*([0-2]?\d:[0-5]\d)\s*(?:تا|–|-)\s*([0-2]?\d:[0-5]\d)", line)
        if time_range:
            current["end"] = time_range.group(2)

        found_codes = re.findall(r"کد[\s‌‎‏]*نوبت[\s‌‎‏]*[:：]?[\s‌‎‏]*(\d+)", line) if not re.match(r"^(?:[\w_]+\s+)?توضیحات\s*[:：]", line) else []
        if verified_only and len(set(found_codes)) > 1:
            current["appointment_code_conflict"] = True
        for code in found_codes:
            prior = current.get("appointment_code")
            if verified_only and current.get("card_type") and prior and code != prior:
                current["appointment_code_conflict"] = True
            elif verified_only and prior not in (None, code):
                date = current.get("date_jalali")
                flush()
                if date:
                    current["date_jalali"] = date
            if not current.get("appointment_code_conflict"):
                current["appointment_code"] = code
            if verified_only:
                current["code_representations"] = current.get("code_representations", 0) + 1

        practitioner = PRACTITIONER_FIELD.fullmatch(raw_lines[index])
        if practitioner:
            role, name = practitioner.groups()
            if verified_only and current.get("practitioner") and practitioner_key(current["practitioner"]) != practitioner_key(name):
                current["practitioner_conflict"] = True
            else:
                current["practitioner"] = name
            if role:
                current["practitioner_role"] = "doctor" if role == "پزشک" else "therapist"

        match = re.search(r"بابت:\s*(.+)$", line)
        if match:
            current["reason"] = clean(match.group(1))

        match = re.search(r"به صورت:\s*(.+)$", line)
        if match:
            current["mode"] = clean(match.group(1))

        match = re.search(r"وضعیت:\s*(.+)$", line)
        if match:
            current["status"] = clean(match.group(1))

        match = re.search(r"زمان ثبت نوبت:\s*(1[2345]\d{2}/\d{1,2}/\d{1,2})\s+([0-2]?\d:[0-5]?\d)", line)
        if match:
            current["registered_at_jalali"] = match.group(1) + " " + match.group(2)

        match = re.search(r"نحوه ثبت نوبت:\s*(.+)$", line)
        if match:
            current["registration_method"] = clean(match.group(1))

        match = re.search(r"توضیحات:\s*(.+)$", line)
        if match:
            current["notes"] = clean(match.group(1))
            if verified_only:
                continue

        match = re.search(r"خدمات ارائه شده:\s*(.+)$", line)
        if match:
            current["services"] = clean(match.group(1))
            current["service_items"] = split_services(match.group(1))

        match = re.search(r"کالاهای ثبت شده:\s*(.+)$", line)
        if match:
            current["goods"] = clean(match.group(1))
            current["goods_items"] = split_goods(match.group(1), verified_only=verified_only)

        match = re.search(r"بدهی:\s*(.+)$", line)
        if match:
            current["debt"] = clean(match.group(1))
            amount = money_number(match.group(1))
            if amount is not None:
                # Boghrat renders patient debt as a negative balance. Store the
                # actual debt as a positive obligation and preserve the raw text.
                current["debt_toman"] = abs(amount)
            elif current["debt"] == "تسویه حساب":
                current["debt_toman"] = 0

        match = re.search(rf"بستانکاری:\s*({MONEY_AMOUNT})", line)
        if match:
            amount = money_number(match.group(1))
            if amount is not None:
                current["credit_toman"] = amount

        match = re.search(rf"هزینه خدمات:\s*({MONEY_AMOUNT})", line)
        if match:
            amount = money_number(match.group(1))
            if amount is not None:
                current["service_cost_toman"] = amount

        if verified_only:
            goods_charge = re.search(rf"هزینه کالا(?:ها)?:\s*({MONEY_AMOUNT})", line)
            if goods_charge:
                current["explicit_goods_charge_toman"] = money_number(goods_charge.group(1))

        for label, key in (("مجموع پرداختی", "payments_toman"),
                           ("مجموع تسویه حساب", "settled_toman")):
            match = re.search(rf"{label}:\s*(-?{MONEY_AMOUNT})", line)
            if match:
                amount = money_number(match.group(1))
                if key in current and current[key] != amount:
                    current["finance_conflict"] = True
                current[key] = amount

        inline = re.fullmatch(rf"\(?\s*({MONEY_AMOUNT})\s+تومان\s+تخفیف\s*\)?", line)
        amount_line = re.fullmatch(rf"\(?\s*({MONEY_AMOUNT})\s*\)?", line)
        inline_payment = re.fullmatch(rf"\(?\s*({MONEY_AMOUNT})\s+تومان\s+((?:کارتخوان|کارت خوان|نقدی|نقد|انتقال به حساب|کارت به کارت|بازگشت وجه|استرداد)(?:\s+[^()]*)?)\s*\)?", line) if verified_only else None
        if inline:
            amount, method = money_number(inline.group(1)), "تخفیف"
        elif inline_payment:
            amount, method = money_number(inline_payment.group(1)), clean(inline_payment.group(2))
        elif amount_line and index + 1 < len(lines):
            method_match = re.fullmatch(r"تومان\s*(.*)", lines[index + 1])
            if not method_match:
                continue
            amount = money_number(amount_line.group(1))
            method = clean(method_match.group(1) or "")
            if method == "تخفیف)":
                method = "تخفیف"
            if not method and not verified_only:
                method = "نامشخص"
        else:
            continue

        if method == "تخفیف":
            # The same entry can be rendered both inline and across two lines.
            # Keep multiplicity within a layout, and count the two layouts once.
            counts = discount_layouts.setdefault(amount, {True: 0, False: 0})
            layout = bool(inline)
            counts[layout] += 1
            if counts[layout] > counts[not layout]:
                current.setdefault("discounts", []).append({"amount_toman": amount, "method": method})
        elif verified_only and re.match(r"^(?:بازگشت وجه|استرداد)(?:\s|$)", method):
            current.setdefault("refunds", []).append({"amount_toman": amount, "method": method})
        elif not verified_only or amount:
            current.setdefault("payment_methods", []).append({"amount_toman": amount, "method": method})

    flush()

    # Page overlap can repeat the entire coded encounter.
    unique_events = []
    coded = {}
    for event in events:
        code = event.get("appointment_code")
        if code:
            versions = coded.setdefault(code, [])
            evidence = {k: v for k, v in event.items() if k != "code_representations"}
            if event.get("card_type") not in ("payment", "sale") and evidence in versions:
                continue
            versions.append(evidence)
        unique_events.append(event)

    if verified_only:
        # A separate finance card can corroborate an encounter when it names
        # the same appointment. Preserve anonymous cards for reconciliation.
        visits = {}
        for event in unique_events:
            if "service_cost_toman" in event and event.get("appointment_code") and event.get("date_jalali"):
                key = event["appointment_code"], event["date_jalali"]
                visits.setdefault(key, []).append(event)
        merged = []
        detail_keys = ("payment_methods", "discounts", "refunds")
        for event in unique_events:
            key = event.get("appointment_code"), event.get("date_jalali")
            candidates = visits.get(key, [])
            if (event.get("card_type") or len(candidates) != 1
                    or any(field in event for field in ("time", "practitioner", "status", "reason",
                                                         "services", "goods", "notes", "service_cost_toman"))
                    or not any(field in event for field in (*detail_keys, "payments_toman", "settled_toman"))):
                merged.append(event)
                continue
            target = candidates[0]
            for field in (*detail_keys, "payments_toman", "settled_toman"):
                if field in event:
                    if field in target and target[field] != event[field]:
                        target["finance_conflict"] = True
                    else:
                        target[field] = event[field]
            if event.get("finance_conflict"):
                target["finance_conflict"] = True
            target["discounts_toman"] = sum(item["amount_toman"] for item in target.get("discounts", []))
        unique_events = merged

    # Only receipt/discount blocks without independent visit details can be
    # folded into a unique encounter on the same date.
    appointments_by_date = {}
    for event in unique_events:
        if event.get("appointment_code"):
            appointments_by_date.setdefault(event.get("date_jalali"), []).append(event)
    merged_events = []
    for event in unique_events:
        if (not verified_only and not event.get("appointment_code") and event.get("date_jalali")
                and (event.get("payment_methods") or event.get("discounts"))
                and not any(event.get(key) for key in ("time", "practitioner", "status", "reason",
                                                        "services", "goods", "notes", "service_cost_toman"))):
            candidates = appointments_by_date.get(event["date_jalali"], [])
            if len(candidates) == 1:
                target = candidates[0]
                for key in ("payment_methods", "discounts"):
                    if event.get(key):
                        target.setdefault(key, []).extend(event[key])
                for key, value in event.items():
                    if key in ("payment_methods", "discounts", "date_jalali"):
                        continue
                    if value not in (None, "", [], {}):
                        target[key] = value
                target["discounts_toman"] = sum(
                    int(item.get("amount_toman") or 0)
                    for item in (target.get("discounts") or [])
                )
                continue
        merged_events.append(event)
    events = merged_events

    financial_keywords = (
        "پرداخت",
        "بدهی",
        "بستانکار",
        "دریافتی",
        "تخفیف",
        "بیمه",
        "کسورات",
        "هزینه",
        "فاکتور",
        "مانده",
        "درآمد",
        "بازگشت وجه",
        "مابه التفاوت",
        "مابه‌التفاوت",
        "کارتخوان",
        "انتقال به حساب",
    )
    ui_only = {
        "history سوابق ویزیت و پرداخت",
        "پرداختی ها",
        "پرداختی‌ها",
        "نمایش بدهی لحظه ای",
        "نمایش بدهی لحظه‌ای",
        "تومان",
        "ریال",
    }
    financial_lines = []
    for line in lines:
        if line in ui_only or line.startswith("adjust سوابق ویزیت و پرداخت"):
            continue
        if any(keyword in line for keyword in financial_keywords):
            clipped = line[:800]
            if clipped not in financial_lines:
                financial_lines.append(clipped)

    difference = finance_summary.get("difference_toman")
    if difference is not None:
        finance_summary["outstanding_toman"] = max(0, -difference)
        finance_summary["credit_balance_toman"] = max(0, difference)

    transactions = []
    for event_no, event in enumerate(events):
        common = {
            "event_no": event_no,
            "date_jalali": event.get("date_jalali", ""),
            "appointment_code": event.get("appointment_code", ""),
        }
        charge = event.get("charge_total_toman")
        if charge is not None:
            transactions.append({
                **common,
                "type": "service_charge",
                "amount_toman": charge,
                "method": "",
                "description": "جمع هزینه مراجعه",
                "is_snapshot": False,
                **({"goods_sale": True} if verified_only and standalone_goods_event(event) else {}),
            })
        for method in event.get("payment_methods") or []:
            amount = method.get("amount_toman")
            if amount is None:
                continue
            transactions.append({
                **common,
                "type": "payment",
                "amount_toman": amount,
                "method": clean(method.get("method", "")),
                "description": "پرداخت مراجعه‌کننده",
                "is_snapshot": False,
            })
        for refund in event.get("refunds") or []:
            transactions.append({
                **common,
                "type": "refund",
                "amount_toman": refund["amount_toman"],
                "method": refund["method"],
                "is_snapshot": False,
            })
        for discount in event.get("discounts") or []:
            amount = discount.get("amount_toman")
            if amount is None:
                continue
            transactions.append({
                **common,
                "type": "discount",
                "amount_toman": amount,
                "method": "تخفیف",
                "description": "تخفیف مراجعه",
                "is_snapshot": False,
            })
        if event.get("debt"):
            transactions.append({
                **common,
                "type": "debt_snapshot",
                "amount_toman": event.get("debt_toman", 0 if clean(event.get("debt")) == "تسویه حساب" else None),
                "method": "",
                "description": clean(event.get("debt")),
                "is_snapshot": True,
            })
        if event.get("credit_toman") is not None:
            transactions.append({
                **common,
                "type": "credit_snapshot",
                "amount_toman": event.get("credit_toman"),
                "method": "",
                "description": "بستانکاری",
                "is_snapshot": True,
            })

    for tx in transactions:
        if verified_only or tx.get("type") != "payment" or tx.get("appointment_code") or not tx.get("date_jalali"):
            continue
        candidates = [
            (event_no, event)
            for event_no, event in enumerate(events)
            if event.get("date_jalali") == tx.get("date_jalali")
            and event.get("appointment_code")
            and event.get("charge_total_toman") is not None
        ]
        amount = tx.get("amount_toman")
        if candidates and amount is not None:
            total = sum(int(event.get("charge_total_toman") or 0) for _, event in candidates)
            if total == int(amount):
                tx["allocations"] = [
                    {
                        "event_no": event_no,
                        "appointment_code": event.get("appointment_code", ""),
                        "amount_toman": int(event.get("charge_total_toman") or 0),
                    }
                    for event_no, event in candidates
                ]

    return {
        "events": events,
        "snapshot_conflict": snapshot_conflict,
        "financial_lines": financial_lines,
        "financial_summary": finance_summary,
        "transactions": transactions,
    }


def row_identity(row):
    if len(row) < 5:
        raise ValueError("columns_changed")

    name = clean(row[1])
    national = clean(row[3])
    national = national if re.fullmatch(r"\d{10}", national) else ""

    mobiles = ordered_mobiles(row[4])
    mobile = mobiles[0] if mobiles else ""

    if not name:
        raise ValueError("empty_patient_name")

    if national:
        identity = "national:" + national
    elif mobile:
        identity = "contact:" + name + "|" + mobile
    else:
        identity = "review:" + name + "|" + clean(row[2]) + "|" + clean(row[4])

    return hashlib.sha256(identity.encode()).hexdigest(), name, national, mobile


def record_from_dom(row, personal, history, links, page, index, base, forms=None, *, verified_only=False):
    key, name, national, mobile = row_identity(row)
    if not personal.strip() or "اطلاعات شخصی" not in personal:
        raise ValueError("empty_personal")

    safe = []
    for link in links:
        url = allowed_link(link.get("url", ""), base)
        if url and not any(item["url"] == url for item in safe):
            safe.append(
                {
                    "text": clean(link.get("text", ""))[:250],
                    "url": url,
                }
            )

    denied = any(
        marker in history
        for marker in ("عدم دسترسی", "اجازه دسترسی", "اشتراک شما")
    )

    profile = extract_profile(personal)
    profile["mobile"] = profile["mobile"] or mobile
    profile["national_id"] = profile["national_id"] or national

    return {
        "source_key": key,
        "name": name,
        "national_id": national,
        "mobile": mobile,
        "profile": profile,
        "history_summary": extract_history_summary(history, verified_only=verified_only),
        "forms": forms or {},
        "form_fields": extract_form_fields(forms or {}),
        "confidence": "national" if national else ("contact" if mobile else "review"),
        "page": page,
        "row": index,
        "list_cells": row[:5],
        "personal": personal,
        "history": history,
        "links": safe,
        "complete": bool(history.strip()) and not denied,
        "limitations": [
            "linked_destinations_not_downloaded",
            "financial_values_not_posted_to_ledger",
        ],
        "source_url": base,
    }
