"""Integration responses for the two asset routes. They are different jobs.

``additional-asset`` reads two photos and generates the asset, then fetches masters.
``validation-catalogue`` checks the declared name, date and cost, then recommends masters.

Both use the field names shared with the other tagging payload (``namedescriptionmatch``,
``detectedtagnumber``, ``categoryname``, ``cost_check``, ``condition.grade``, and so on).
Both routes always return this body. A request's ``X-Response-Format`` header, ``response_format``
query or ``ResponseFormat`` field is accepted and ignored.

Input fields other than the photos are copied back. This service still does not produce the
per-column match flags (``subcatmodelmatch``, ``makemodelmatch``, ``finalverdict``) or
``detectedtagnumbermatch``.
"""

from __future__ import annotations

import math
import re
from typing import Any

from additional_asset.utils.db_safe import sanitize_output_text

SERVICE_VALIDATION = "validation-catalogue"
SERVICE_ADDITIONAL = "additional-asset"
# Backend column. Cost is never FAIL: PASS, or this fixed value when a person must look.
COST_MANUAL_REVIEW = "manual review required"
# Name-match LLM often prefixes the sentence with the verdict ("N. …" / "Y. …").
_REASON_VERDICT_PREFIX = re.compile(r"^[YN]\.\s*", re.IGNORECASE)
RECAPTURE_MESSAGE = (
    "The asset photo appears to be a photo of another image (a screen or printout), not of "
    "the asset itself. Please photograph the physical asset."
)


def is_integration_format(value: Any) -> bool:
    return str(value or "").strip().lower() in {"integration", "v1"}


def format_field(items: Any) -> Any:
    """Return the ResponseFormat value from JSON items or form fields, if sent."""
    for key, value in items:
        if isinstance(key, str) and key.lower().replace("_", "").replace("-", "") == "responseformat":
            return value
    return None


_SKIP_INPUT_ECHO = {
    "assetimage",
    "barcodeimage",
    "image",
    "images",
    "photo",
    "photos",
    "responseformat",
}


def _input_key(key: Any) -> str:
    return "".join(ch for ch in str(key).lower() if ch.isalnum())


# Echo limits: only plain values come back, within a fixed budget, so a request cannot inflate the reply
# (or stall the server building it) and every echoed value renders as JSON.
ECHO_MAX_FIELDS = 64
ECHO_MAX_KEY_CHARS = 64
ECHO_MAX_VALUE_CHARS = 4000
ECHO_MAX_TOTAL_CHARS = 16000
_ECHO_MAX_INT_DIGITS = 30


def _echo_value(value: Any) -> tuple[bool, int]:
    """(echo it?, its size in characters). Plain values only: no lists, objects, uploads, NaN or Infinity."""
    if value is None or isinstance(value, bool):
        return True, 5
    if isinstance(value, int):
        digits = len(str(abs(value))) if abs(value) < 10 ** _ECHO_MAX_INT_DIGITS else _ECHO_MAX_INT_DIGITS + 1
        return digits <= _ECHO_MAX_INT_DIGITS, digits + 1
    if isinstance(value, float):
        return math.isfinite(value), 24
    if isinstance(value, str):
        return len(value) <= ECHO_MAX_VALUE_CHARS, len(value)
    return False, 0


def echo_input_fields(body: dict[str, Any], items: Any) -> dict[str, Any]:
    """Copy plain non-image inputs onto the body, within limits. Leave a field this service already filled.

    Echoed: null, true/false, whole numbers (up to 30 digits), finite numbers and text up to 4,000 characters;
    at most 64 fields and 16,000 characters in all. Lists, objects, uploads, NaN/Infinity and longer text are
    left out: they are not inputs of either route, and NaN cannot be written as JSON at all.
    """
    echoed = 0
    budget = ECHO_MAX_TOTAL_CHARS
    for key, value in items:
        if echoed >= ECHO_MAX_FIELDS:
            break
        name = _input_key(key)
        if not name or len(name) > ECHO_MAX_KEY_CHARS or name in _SKIP_INPUT_ECHO or name in body:
            continue
        ok, size = _echo_value(value)
        size += len(name)
        if not ok or size > budget:
            continue
        body[name] = sanitize_output_text(value)
        echoed += 1
        budget -= size
    return body


def remember_integration(request: Any, value: Any) -> None:
    if is_integration_format(value):
        request.state.integration_response = True


def wants_integration(request: Any) -> bool:
    state = getattr(request, "state", None)
    if getattr(state, "integration_response", False):
        return True
    headers = getattr(request, "headers", None)
    if headers is not None and is_integration_format(headers.get("x-response-format")):
        return True
    params = getattr(request, "query_params", None)
    if params is None:
        return False
    return is_integration_format(params.get("response_format") or params.get("ResponseFormat"))


def to_integration_response(
    service: str,
    external: dict[str, Any] | None,
    *,
    http_status: int,
    error_code: str | None = None,
    error_detail: str | None = None,
) -> dict[str, Any]:
    """Map a legacy public body onto that route's field names. ``http_status`` stays on the HTTP response."""
    del http_status  # the status code is the HTTP status; the body uses ``error`` like the other payload
    src = external or {}
    error = _error_text(src.get("error") or src.get("Error"), code=error_code, detail=error_detail)
    if service == SERVICE_ADDITIONAL:
        body = _additional_asset(src, error=error)
    elif service == SERVICE_VALIDATION:
        body = _validation_catalogue(src, error=error)
    else:
        raise ValueError(f"unknown service {service!r}")
    # Last step: every string the consumer may save is folded to DB-safe ASCII.
    return sanitize_output_text(body)


def _validation_catalogue(src: dict[str, Any], *, error: str | None) -> dict[str, Any]:
    """Declared values in, checks and recommended masters out. No tag comparison."""
    reasons = src.get("ManualReviewReasons")
    body = {
        "request_id": src.get("request_id") or src.get("RequestId"),
        "customerid": src.get("CustomerId"),
        "assetclassid": src.get("AssetClassId"),
        "assetclassname": _text(src.get("AssetClassName")),
        "categoryid": src.get("CategoryId"),
        "categoryname": _text(src.get("CategoryName")),
        "subcategoryid": src.get("SubCategoryId"),
        "subcategoryname": _text(src.get("SubCategoryName")),
        "makemodelid": src.get("MakeModelId"),
        "makemodel": _text(src.get("MakeModel")),
        "modelid": src.get("ModelId"),
        "model": _text(src.get("Model")),
        **_tag(src),
        "assetname": _text(src.get("UserAssetName")),
        "description": _text(src.get("UserDescription")),
        "imageAnalysis": src.get("ImageAnalysis"),
        "detectedAsset": _text(src.get("DetectedAsset")),
        "detected_description": _text(src.get("Description")),
        "namedescriptionmatch": src.get("NameDescriptionMatch"),
        "namedescriptionmatchpercent": src.get("NameDescriptionMatchPercent"),
        "reasoning": src.get("NameDescriptionReasoning"),
        "cost": src.get("Cost"),
        "acquisitiondate": src.get("AcquisitionDate"),
        "currency": src.get("Currency"),
        **_cost_columns(src),
        "cost_check": _cost_verdict(src),
        "predicted_cost": src.get("PredictedCost"),
        "model_release_year": src.get("ModelReleaseYear"),
        "model_end_year": src.get("ModelEndYear"),
        "acquisition_date_valid": src.get("AcquisitionDateValid"),
        "acquisition_date_invalid_reason": src.get("AcquisitionDateInvalidReason"),
        "manual_review": bool(src.get("ManualReview")),
        "manual_review_reasons": list(reasons) if isinstance(reasons, list) else [],
        "condition": _condition(src.get("AssetCondition")),
        "imageReadability": _image_readability(src.get("ImageReadability")),
        "suggested_serial_no": _text(src.get("SuggestedSerialNo")),
        "suggested_user_name": _text(src.get("SuggestedUserName")),
        "error": error,
    }
    body.pop("tagnumbersource", None)
    body["msg"] = _failure_msg(
        body,
        extraction=_text(src.get("msg")),
        checks=True,
        asset_photo=src.get("_MsgAssetPhoto"),
        barcode_photo=src.get("_MsgBarcodePhoto"),
        tag_check=src.get("_MsgTagCheck"),
        asset_side_check=src.get("_MsgAssetSideCheck"),
        missing_photo=src.get("_MissingPhoto"),
        recaptured=bool(src.get("_Recaptured")),
    )
    for hidden in ("imageAnalysis", "predicted_cost", "model_end_year"):
        body.pop(hidden, None)
    return body


def _additional_asset(src: dict[str, Any], *, error: str | None) -> dict[str, Any]:
    """Two photos in. Generated names and fetched masters, with no match verdicts."""
    rec = src.get("CostRecommendation")
    rec = rec if isinstance(rec, dict) else {}
    body = {
        "request_id": src.get("request_id") or src.get("RequestId"),
        "customerid": src.get("CustomerId"),
        "assetclassid": src.get("AssetClassId"),
        "assetclassname": _text(src.get("AssetClassName")),
        "categoryid": src.get("CategoryId"),
        "categoryname": _text(src.get("CategoryName")),
        "subcategoryid": src.get("SubCategoryId"),
        "subcategoryname": _text(src.get("SubCategoryName")),
        "makemodelid": src.get("MakeModelId"),
        "makemodel": _text(src.get("MakeModel")),
        "modelid": src.get("ModelId"),
        "model": _text(src.get("Model")),
        "imageAnalysis": src.get("ImageAnalysis"),
        "detectedAsset": _text(src.get("AssetName") or src.get("DetectedAsset")),
        "detected_description": _text(src.get("Description")),
        **_tag(src),
        "condition": _condition(src.get("AssetCondition")),
        "imageReadability": _image_readability(src.get("ImageReadability")),
        "suggested_serial_no": _text(src.get("SuggestedSerialNo")),
        "suggested_user_name": _text(src.get("SuggestedUserName")),
        "currency": rec.get("Currency"),
        "cost_lower_bound": rec.get("CostLowerBound"),
        "cost_upper_bound": rec.get("CostUpperBound"),
        "cost_acceptance_lower": None,
        "cost_acceptance_upper": None,
        "cost_range": None,
        "predicted_cost": rec.get("PredictedCost"),
        "model_release_year": rec.get("ModelReleaseYear"),
        "model_end_year": rec.get("ModelEndYear"),
        "cost_reasoning": rec.get("CostReasoning"),
        "valuation_confidence": rec.get("ValuationConfidence"),
        "llm_provider": src.get("llm_provider"),
        "timings_ms": src.get("timings_ms"),
        "llm_usage": src.get("llm_usage"),
        "error": error,
    }
    # TagNumberCheck: absent → legacy msgs (tag_check=None → want_tag True);
    # explicit false → no tag-verify messages; true → tag messages on.
    body["msg"] = _failure_msg(
        body,
        extraction=_text(src.get("msg")),
        checks=False,
        tag_check=src.get("_MsgTagCheck"),
        recaptured=bool(src.get("_Recaptured")),
    )
    body.pop("tagnumbersource", None)
    for hidden in (
        "imageAnalysis", "model_end_year", "llm_provider", "timings_ms", "llm_usage",
        "predicted_cost", "cost_reasoning", "valuation_confidence",
    ):
        body.pop(hidden, None)
    return body


def _money_text(value: Any) -> str | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    if number.is_integer():
        return str(int(number))
    return str(number)


def _date_failure_msg(body: dict[str, Any]) -> str:
    """MSG-017 / MSG-018 / future date, with values when present."""
    reason = str(body.get("acquisition_date_invalid_reason") or "").strip().lower()
    acq = _text(body.get("acquisitiondate"))
    release = _text(body.get("model_release_year"))
    end = _text(body.get("model_end_year"))
    if reason == "before_release":
        if acq and release:
            return f"Acquisition date {acq} predates model release year {release}."
        if release:
            return f"Acquisition date predates model release year {release}."
        return "Acquisition date is before the model release year."
    if reason == "after_discontinuation":
        if acq and end:
            return f"Acquisition date {acq} is after model was discontinued (end year {end})."
        if end:
            return f"Acquisition date is after model was discontinued (end year {end})."
        return "Acquisition date is after the model was discontinued."
    if reason == "future_date":
        if acq:
            return f"Acquisition date {acq} is in the future."
        return "Acquisition date is in the future."
    if reason == "invalid_release_year":
        return "Model release year is missing or invalid."
    return "Acquisition date is not valid for this model."


def _cost_failure_msg(body: dict[str, Any]) -> str:
    """MSG-015 placeholder/invalid cost, or MSG-016 out of acceptance band."""
    cost = body.get("cost")
    low, high = body.get("cost_acceptance_lower"), body.get("cost_acceptance_upper")
    cost_text = _money_text(cost)
    low_text = _money_text(low)
    high_text = _money_text(high)
    if (
        cost_text is not None
        and low_text is not None
        and high_text is not None
        and isinstance(cost, (int, float))
        and not isinstance(cost, bool)
        and isinstance(low, (int, float))
        and isinstance(high, (int, float))
        and not (low <= cost <= high)
    ):
        currency = _text(body.get("currency")) or "INR"
        return (
            f"Declared acquisition cost {currency} {cost_text} is outside the expected range "
            f"{currency} {low_text} - {high_text} for this asset."
        )
    if cost_text is not None:
        return f"Declared acquisition cost is {cost_text}, which is not a valid cost."
    return "Declared acquisition cost is not a valid cost."


def _failure_msg(
    body: dict[str, Any],
    *,
    extraction: str | None,
    checks: bool,
    asset_photo: Any = None,
    barcode_photo: Any = None,
    tag_check: Any = None,
    asset_side_check: Any = None,
    recaptured: bool = False,
    missing_photo: Any = None,
) -> str | None:
    """One sentence per failed check or manual-review item. Null when nothing failed.

    ``asset_photo`` / ``barcode_photo`` / ``tag_check`` / ``asset_side_check`` are optional
    request hints. When omitted (unit tests), photo-slot messages are skipped and MSG-012
    keeps the previous behaviour. ``recaptured`` uses the dedicated photo-of-photo line and
    suppresses the generic "not visible" message.
    """
    parts: list[str] = []
    has_asset = None if asset_photo is None else bool(asset_photo)
    has_barcode = None if barcode_photo is None else bool(barcode_photo)
    want_tag = True if tag_check is None else bool(tag_check)
    want_asset = True if asset_side_check is None else bool(asset_side_check)

    # MSG-011: tag photo only — before "not visible", which would be misleading here.
    only_barcode = has_asset is False and has_barcode is True
    only_asset = has_asset is True and has_barcode is False
    if checks and only_barcode and want_asset:
        parts.append(
            "Asset photo not provided - only a tag/barcode photo was uploaded, so the asset "
            "name, make/model, condition and cost could not be verified."
        )
    if checks and only_asset and want_tag:
        # MSG-008
        parts.append(
            "Tag/barcode photo not provided - only an asset photo was uploaded, so the tag "
            "number could not be verified."
        )

    if recaptured and want_asset and not only_barcode:
        parts.append(RECAPTURE_MESSAGE)

    photo_ran = bool(_text(body.get("imageAnalysis"))) or body.get("imageReadability") in {"Y", "E"}
    not_visible = body.get("imageReadability") == "E" or (photo_ran and not body.get("detectedAsset"))
    # MSG-012: only when an asset-side check was on, and not when MSG-011 / recapture covers it.
    if want_asset and not only_barcode and not_visible and not recaptured:
        parts.append("Asset is not visible in uploaded image(s).")

    # One photo with no asset in it (validation's one-photo policy): the photo line above already says why the
    # name and cost could not be verified; a per-check sentence would blame the name or call the cost invalid.
    asset_photo_missing = missing_photo == "asset"
    if checks and not asset_photo_missing and str(body.get("namedescriptionmatch") or "").strip().upper() == "N":
        # MSG-001: AI reason when present. MSG-004: fixed line when reasoning is empty.
        # Strip leading "N." / "Y." — that verdict is already in namedescriptionmatch.
        reason = _text(body.get("reasoning"))
        if reason:
            reason = _REASON_VERDICT_PREFIX.sub("", reason).strip() or None
        if reason:
            parts.append(reason if reason.endswith(".") else reason + ".")
        else:
            parts.append("Asset name/description does not match the uploaded image.")
    if checks and not asset_photo_missing and body.get("cost_check") == COST_MANUAL_REVIEW:
        parts.append(_cost_failure_msg(body))
    if checks and body.get("acquisition_date_valid") is False:
        parts.append(_date_failure_msg(body))

    barcode = body.get("barcodereadability")
    have_tag_number = bool(_text(body.get("finaltagnumber")))
    # TagNumberCheck off → no tag-verify messages (MSG-008 above, MSG-009 / NA here).
    # When the barcode slot was empty, MSG-008 already explains it — skip E/NA from the asset frame.
    # When a tag was actually decoded/OCR'd, do not claim "no company barcode".
    if want_tag and not only_asset:
        if barcode == "E" and not have_tag_number:
            # MSG-009
            parts.append(
                "The uploaded tag/barcode photo could not be read, so the tag number could not be "
                "verified. Please retake the tag photo."
            )
        elif barcode == "NA" and not have_tag_number:
            parts.append("No company barcode was found in the uploaded image(s).")
    if extraction and extraction not in parts:
        parts.append(extraction if extraction.endswith(".") else extraction + ".")
    if not parts:
        return None
    return " ".join(parts)


def _cost_columns(src: dict[str, Any]) -> dict[str, Any]:
    """Market band, then the wider accepted band. cost_range is that accepted span."""
    return {
        "cost_lower_bound": src.get("CostLowerBound"),
        "cost_upper_bound": src.get("CostUpperBound"),
        "cost_acceptance_lower": src.get("CostAcceptanceLower"),
        "cost_acceptance_upper": src.get("CostAcceptanceUpper"),
        "cost_range": src.get("CostRange"),
    }


def _cost_verdict(src: dict[str, Any]) -> str | None:
    """PASS, or the fixed manual-review value. Never FAIL."""
    raw = src.get("CostCheck")
    text = str(raw).strip().upper() if raw is not None else ""
    if text in {"", "N/A", "NA", "NONE", "NULL"}:
        return None
    reasons = src.get("ManualReviewReasons")
    needs_review = bool(src.get("ManualReview")) and isinstance(reasons, list) and "cost_check" in reasons
    if text == "FAIL" or needs_review:
        return COST_MANUAL_REVIEW
    if text == "PASS":
        return "PASS"
    return None


def _image_readability(value: Any) -> str | None:
    """Asset photo. The other project uses Y (asset visible) or E (nothing usable). It does not use N."""
    text = str(value or "").strip().upper()
    if text in {"Y", "E"}:
        return text
    return None


def _barcode_position(value: Any) -> dict[str, Any]:
    """Always ``{"position": text or null}``. A string and that object are the same fact."""
    position = value.get("position") if isinstance(value, dict) else value
    if isinstance(position, str):
        position = position.strip() or None
    elif position is not None:
        position = str(position)
    return {"position": position}


def _barcode_readability(value: Any) -> str | None:
    """Tag photo. Y digits read, E sticker visible but unreadable, NA no company tag. A is an older Y."""
    text = str(value or "").strip().upper()
    if text == "A":
        return "Y"
    if text in {"Y", "E", "NA"}:
        return text
    return None


def _tag(src: dict[str, Any]) -> dict[str, Any]:
    """The tag we read. ``tagnumbersource`` is ``decoded`` or ``ocr``.

    ``ocrconfidence`` is set only for OCR. The reader returns a number only when every
    character is clear, so that read is 1.0 unless the payload already carries a score.
    A barcode decode has no OCR score.
    """
    raw = src.get("TagNumber")
    tag = raw if isinstance(raw, dict) else {}
    decoded = _tag_value(tag.get("decodedtagnumber"))
    detected = _tag_value(tag.get("detectedtagnumber"))
    source_raw = str(tag.get("tagnumbersource") or "").strip().lower()
    if source_raw in {"decoded", "barcode"} or (decoded and source_raw not in {"vision", "ocr"}):
        source = "decoded" if (decoded or detected) else None
        number = decoded or detected
        confidence = None
    elif source_raw in {"vision", "ocr"} or detected:
        source = "ocr" if detected else None
        number = detected
        confidence = _ocr_confidence(tag) if detected else None
    else:
        source = None
        number = None
        confidence = None
    if decoded:
        final_number, final_source = decoded, "decoded"
    elif number:
        final_number, final_source = number, "detected"
    else:
        final_number, final_source = None, None
    return {
        "tagnumbersource": source,
        "finaltagnumber": final_number,
        "finaltagsource": final_source,
        "barcodereadability": _barcode_readability(tag.get("barcodereadability")),
        "barcodeposition": _barcode_position(tag.get("barcodeposition")),
        "ocrconfidence": confidence,
    }


def _ocr_confidence(tag: dict[str, Any]) -> float | None:
    for key in ("ocrconfidence", "OcrConfidence", "tag_confidence", "confidence"):
        value = tag.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            number = float(value)
            if number > 1:
                number = number / 100.0
            if 0 <= number <= 1:
                return round(number, 4)
    grade = str(tag.get("barcodereadability") or "").strip().upper()
    if grade in {"Y", "A"}:
        return 1.0
    if grade in {"E", "NA", "N/A"}:
        return None
    return 1.0


def _condition(raw: Any) -> dict[str, Any] | None:
    """Keep the condition object. ``summary`` is the damage line shown in the UI."""
    if not isinstance(raw, dict):
        return None
    cond = dict(raw)
    sentence = _text(cond.get("summary")) or _text(cond.get("condition_summary"))
    if sentence:
        cond["summary"] = sentence
    return cond


def _text(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (str, int, float)):
        text = str(value).strip()
        return text or None
    return None


def _tag_value(value: Any) -> str | None:
    """A tag number, or empty. ``UNREADABLE`` is not a tag and must not be sent."""
    text = _text(value)
    if text and text.upper() == "UNREADABLE":
        return None
    return text


def _error_text(raw: Any, *, code: str | None, detail: str | None) -> str | None:
    if code or detail:
        text = code or "ERROR"
        if detail:
            text = f"{text}: {str(detail).strip()}"
        return text[:500]
    if isinstance(raw, dict):
        raw = raw.get("Detail") or raw.get("detail") or raw.get("Code") or raw.get("code")
    text = _text(raw)
    if text is None:
        return None
    return text[:500]
