"""Merge zxing decode with LLM OCR (AA generation path — no declared tag)."""

from __future__ import annotations

import re
from typing import Any

_DATE_STAMP_RE = re.compile(
    r"^\d{1,2}[-/][A-Za-z]{3}[-/]\d{2,4}$|^\d{1,2}[-/]\d{1,2}[-/]\d{2,4}$"
)
# Structured QR payloads often prefix the company tag, then prose ("Assets Name: …").
_STRUCTURED_QR_TAG_RE = re.compile(
    r"^\s*([A-Za-z0-9][A-Za-z0-9\-/]{3,24})(?=\s{2,}|\s*Assets?\s*Name\s*:|\s*[|;,]|\s*$)",
    re.IGNORECASE,
)
_STRUCTURED_QR_MARKERS_RE = re.compile(
    r"Assets?\s*Name\s*:|Asset\s*Name\s*:|\bSerial\b|\bMake\b|\bModel\b",
    re.IGNORECASE,
)


def _alnum_upper(value: Any) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", str(value or "")).upper()


def extract_leading_asset_tag(value: str | None) -> str | None:
    """Keep the leading company tag token from a polluted QR / OCR payload."""
    if not value:
        return None
    text = str(value).strip()
    if not text or text.upper() == "UNREADABLE":
        return None
    if _DATE_STAMP_RE.match(text) or text.lower().startswith("http"):
        return None
    if len(text) <= 32 and not _STRUCTURED_QR_MARKERS_RE.search(text) and "\n" not in text:
        return text
    match = _STRUCTURED_QR_TAG_RE.match(text)
    if match:
        token = match.group(1).strip(" -/;,")
        if token and _is_tag_like(token):
            return token
    # Fallback: first whitespace-separated token that looks like a client digit tag.
    first = re.split(r"[\s|;,]+", text, maxsplit=1)[0].strip(" -/;,")
    if first and _looks_like_client_asset_tag(first):
        return first
    return text if _is_tag_like(text) and len(text) <= 32 else None


def _is_tag_like(value: str | None) -> bool:
    if not value:
        return False
    text = str(value).strip()
    if not text or text.upper() == "UNREADABLE":
        return False
    if _DATE_STAMP_RE.match(text):
        return False
    if text.lower().startswith("http"):
        return False
    return True


def _looks_like_client_asset_tag(value: str) -> bool:
    """Digit-only company tracking numbers are the strongest asset-tag signal."""
    alnum = _alnum_upper(value)
    return bool(alnum) and alnum.isdigit() and 4 <= len(alnum) <= 20


def _looks_like_manufacturer_serial(value: str) -> bool:
    """Alphanumeric maker serials / service tags (letters + digits), not pure digit tags."""
    alnum = _alnum_upper(value)
    if len(alnum) < 6 or len(alnum) > 30:
        return False
    has_letter = any(ch.isalpha() for ch in alnum)
    has_digit = any(ch.isdigit() for ch in alnum)
    return has_letter and has_digit


def _code_value(entry: dict | None) -> str:
    raw = str((entry or {}).get("text") or (entry or {}).get("value") or "").strip()
    return extract_leading_asset_tag(raw) or raw


def _raw_code_value(entry: dict | None) -> str:
    return str((entry or {}).get("text") or (entry or {}).get("value") or "").strip()


def _serial_blocklist_from_llm(llm_out: dict[str, Any] | None) -> set[str]:
    """Values Phase 1 labeled as manufacturer serial — must not become the asset tag."""
    out: set[str] = set()
    if not isinstance(llm_out, dict):
        return out
    codes = llm_out.get("detected_codes")
    if not isinstance(codes, list):
        return out
    for entry in codes:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("type") or "").strip().lower() != "serial":
            continue
        key = _alnum_upper(_code_value(entry))
        if key:
            out.add(key)
        raw_key = _alnum_upper(_raw_code_value(entry))
        if raw_key:
            out.add(raw_key)
    return out


def _explicit_asset_tag(llm_out: dict[str, Any] | None, serial_block: set[str]) -> str | None:
    """The first code Phase 1 itself typed 'asset_tag' (tag-like, not one it also typed 'serial')."""
    if not isinstance(llm_out, dict):
        return None
    codes = llm_out.get("detected_codes")
    if isinstance(codes, list):
        for entry in codes:
            if not isinstance(entry, dict):
                continue
            if str(entry.get("type") or "").strip().lower() != "asset_tag":
                continue
            val = extract_leading_asset_tag(_raw_code_value(entry)) or _code_value(entry)
            if _is_tag_like(val) and _alnum_upper(val) not in serial_block:
                return val
    return None


def _llm_asset_tag_value(llm_out: dict[str, Any] | None, serial_block: set[str]) -> str | None:
    """Prefer an explicit asset_tag code; never keep a serial-typed value as the tag.

    A value is treated as a serial only on evidence from Phase 1 (a code it typed 'serial'), never by
    its shape: company tags such as 'AT-0001' or 'FA2024001' mix letters and digits like maker serials.
    """
    if not isinstance(llm_out, dict):
        return None
    explicit = _explicit_asset_tag(llm_out, serial_block)
    if explicit:
        return explicit

    llm_tag = llm_out.get("detectedtagnumber")
    if isinstance(llm_tag, str):
        llm_tag = llm_tag.strip() or None
    else:
        llm_tag = None
    if llm_tag and str(llm_tag).upper() == "UNREADABLE":
        llm_tag = None
    if llm_tag:
        llm_tag = extract_leading_asset_tag(llm_tag) or llm_tag
    if llm_tag and _DATE_STAMP_RE.match(str(llm_tag)):
        llm_tag = None
    if llm_tag and _alnum_upper(llm_tag) in serial_block:
        return None
    return llm_tag


def order_decoded_prefer_tag_like(decoded_codes: list[dict] | None) -> list[dict]:
    """Prefer client asset-tag style payloads over manufacturer serial / DataMatrix blobs."""

    def _rank(entry: dict) -> tuple:
        raw = _raw_code_value(entry)
        val = extract_leading_asset_tag(raw) or raw
        typ = str((entry or {}).get("type") or "").strip().lower()
        fmt = str((entry or {}).get("format") or "").upper()
        img = str((entry or {}).get("image") or "").lower()
        score = 0
        if typ == "asset_tag":
            score += 1000
        if typ == "serial":
            score -= 800
        if _looks_like_client_asset_tag(val):
            score += 500
        if _looks_like_manufacturer_serial(val):
            score -= 400
        if "QR" in fmt:
            score += 100
        if img in ("barcode", "tag"):
            score += 50
        if len(raw) > 32 or _STRUCTURED_QR_MARKERS_RE.search(raw):
            # Prefer structured QR that still yields a clean leading tag token.
            score += 50 if _looks_like_client_asset_tag(val) else -200
        if len(val) > 20 or "," in val or "#" in val:
            score -= 200
        # Higher score first; stable by value length then value.
        return (-score, len(val), val)

    return sorted(list(decoded_codes or []), key=_rank)


def merge_tag_fields(
    llm_out: dict[str, Any],
    decoded_codes: list[dict] | None,
) -> dict[str, Any]:
    """Prefer zxing when it looks like a client tag; never promote manufacturer serials to tag.

    A decoded value is skipped as a serial only on evidence: Phase 1 typed it 'serial', or the decode
    is typed 'serial', or it is shaped like a maker serial (letters + digits) while Phase 1 typed a
    DIFFERENT code 'asset_tag' (then it is another barcode on the asset). Shape alone never rejects
    a tag: company tags such as 'AT-0001' mix letters and digits too, and dropping them returned no
    tag at all. The shape still ranks candidates (order_decoded_prefer_tag_like).
    """
    serial_block = _serial_blocklist_from_llm(llm_out)
    explicit_tag = _explicit_asset_tag(llm_out, serial_block)
    explicit_key = _alnum_upper(explicit_tag) if explicit_tag else ""
    ordered = order_decoded_prefer_tag_like(decoded_codes)
    decodedtagnumber = None
    for entry in ordered:
        raw = _raw_code_value(entry)
        val = extract_leading_asset_tag(raw) or raw
        typ = str((entry or {}).get("type") or "").strip().lower()
        if not _is_tag_like(val):
            continue
        key = _alnum_upper(val)
        if key in serial_block or typ == "serial":
            continue
        if (
            explicit_key
            and key != explicit_key
            and _looks_like_manufacturer_serial(val)
            and not _looks_like_client_asset_tag(val)
        ):
            continue
        decodedtagnumber = val
        break

    llm_tag = _llm_asset_tag_value(llm_out, serial_block)

    if decodedtagnumber:
        return {
            "decodedtagnumber": decodedtagnumber,
            "detectedtagnumber": llm_tag or decodedtagnumber,
            "tagnumbersource": "decoded",
        }
    if llm_tag:
        return {
            "decodedtagnumber": None,
            "detectedtagnumber": llm_tag,
            "tagnumbersource": "vision",
        }
    return {
        "decodedtagnumber": None,
        "detectedtagnumber": None,
        "tagnumbersource": "NA",
    }
