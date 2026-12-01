"""Safe, idempotent helpers for visible Boghrat image extraction.

This module deliberately deals only with media exposed by the authenticated,
visible browser UI. It does not call private APIs or infer hidden identifiers.
"""
from __future__ import annotations

import hashlib
import ipaddress
import re
from urllib.parse import urljoin, urlsplit, urlunsplit

_DIGITS = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)
_DATE = re.compile(r"(?<!\d)(1[34]\d{2})\s*[/.-]\s*(\d{1,2})\s*[/.-]\s*(\d{1,2})(?!\d)")


class MediaError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def normalize_jalali_date(value: str) -> str:
    """Normalize a visible Persian/Arabic-digit Jalali date to YYYY/MM/DD."""
    text = str(value or "").translate(_DIGITS)
    match = _DATE.search(text)
    if not match:
        return ""
    year, month, day = map(int, match.groups())
    if not 1300 <= year <= 1499 or not 1 <= month <= 12 or not 1 <= day <= 31:
        return ""
    return f"{year:04d}/{month:02d}/{day:02d}"


def date_from_visible_text(value: str) -> str:
    return normalize_jalali_date(value)


def sniff_image_mime(data: bytes) -> str:
    """Validate file bytes, not the filename or browser-provided content type."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise MediaError("unsupported_image_signature")


def normalized_media_url(raw_url: str, base_url: str) -> str:
    """Accept only HTTPS media URLs on Boghrat or its known object/CDN hosts."""
    url = urljoin(base_url, str(raw_url or "").strip())
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower().rstrip(".")
    if parsed.scheme.lower() != "https" or not host or parsed.username or parsed.password:
        raise MediaError("invalid_media_url")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    if ip and (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast):
        raise MediaError("private_media_origin")
    allowed = (
        host == "app.boghrat.com"
        or host.endswith(".boghrat.com")
        or host.endswith(".amazonaws.com")
        or host.endswith(".cloudfront.net")
    )
    if not allowed:
        raise MediaError("unapproved_media_origin")
    return url


def media_identity_hash(raw_url: str, base_url: str) -> str:
    """Hash the stable URL origin/path only; never persist signed query tokens."""
    url = normalized_media_url(raw_url, base_url)
    parsed = urlsplit(url)
    stable = urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, "", ""))
    return hashlib.sha256(stable.encode("utf-8")).hexdigest()


def media_source_key(
    record_source_key: str,
    source_scope: str,
    event_no: int | None,
    source_date_jalali: str,
    content_sha256: str,
    appointment_code: str = "",
) -> str:
    """Stable per-patient occurrence key; a source appointment code outranks row order."""
    code = str(appointment_code or "").translate(_DIGITS).strip()
    event_identity = code if source_scope == "appointment" and code else ("" if event_no is None else str(int(event_no)))
    fields = (
        str(record_source_key or ""),
        str(source_scope or ""),
        event_identity,
        normalize_jalali_date(source_date_jalali),
        str(content_sha256 or "").lower(),
    )
    return hashlib.sha256("|".join(fields).encode("utf-8")).hexdigest()


def image_extension(mime: str) -> str:
    return {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}.get(mime, "")
