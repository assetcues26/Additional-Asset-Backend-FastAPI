"""One photo sent: fail only the checks that need the missing photo (the reference validator's policy).

Validation needs a stand-back photo of the asset and a tag/barcode close-up. Callers may send either photo in
either field, or only one, so what the single photo IS comes from its content, not its field name (as in the
reference, asset_validator validation_service.apply_single_image_policy):

- a proper asset photo that also shows a readable tag covers both: nothing changes;
- a tag close-up, or a photo that shows no asset at all (e.g. a dark frame): the ASSET photo is missing. Every
  asset-side check fails and what the photo call said about the asset is discarded, since it can only have come
  from the declared record: imageReadability E, no detected asset/description/condition, name N (0 %), no
  catalogue recommendation, cost marked for manual review;
- a proper asset photo with no readable tag: the TAG photo is missing; asset-side results stand.

Before this, a lone tag close-up or a dark frame could come back with name Y, cost PASS, a catalogue match and a
condition grade. Only checks that are on are touched; switched-off checks are nulled afterwards as usual.
"""

from __future__ import annotations

from typing import Any

from additional_asset.utils.logging_utils import StepLogger
from validation_catalogue.core.check_flags import COST, MAKEMODEL, NAME, TAG, CheckFlags

ASSET_TAG_CLOSEUP_ONLY = "Only a tag/barcode close-up was provided; the asset itself is not shown."
ASSET_PHOTO_UNUSABLE = "The asset photo is unusable; no asset can be identified in it."

_CATALOGUE_KEYS = (
    "recommendedmakemodel", "recommendedmodel", "recommendedcategory", "recommendedsubcategory",
    "recommendation_confidence", "selection_reasoning", "assetclassname", "categoryname", "subcategoryid",
    "subcategoryname", "makemodelid", "makemodel", "model", "modelid",
)
_COST_VALUE_KEYS = (
    "cost_lower_bound", "cost_upper_bound", "cost_acceptance_lower", "cost_acceptance_upper", "cost_range",
    "predicted_cost", "model_release_year", "model_end_year",
)


def _text(value: Any) -> str:
    text = str(value or "").strip()
    return "" if text.upper() in ("UNREADABLE", "N/A", "NA", "NONE", "NULL") else text


def apply_single_photo_policy(
    response: dict[str, Any],
    flags: CheckFlags,
    *,
    asset_present: bool,
    barcode_present: bool,
    run_tag: bool,
    logger: StepLogger | None = None,
) -> str | None:
    """Returns 'asset' (asset photo missing), 'tag' (tag photo missing) or None (nothing missing)."""
    if int(bool(asset_present)) + int(bool(barcode_present)) != 1:
        return None

    raw_full = response.get("_full_asset_photo_present")
    known = isinstance(raw_full, bool)
    # The photo call's own answer when it gave one; otherwise what the frame produced (a named object plus a
    # real analysis IS an asset view), as in the reference.
    full_asset = raw_full if known else bool(_text(response.get("detectedAsset")) and _text(response.get("imageAnalysis")))
    tag_value = _text(response.get("decodedtagnumber")) or _text(response.get("detectedtagnumber"))
    tag_readable = bool(tag_value) or str(response.get("barcodereadability") or "").strip().upper() == "Y"

    if full_asset and tag_readable:
        # One photo showing the asset and a readable tag covers both photos: no "photo missing" message.
        response["_msg_asset_photo"] = True
        response["_msg_barcode_photo"] = True
        if logger:
            logger.step("single_photo_policy", missing=None, full_asset=True, tag_readable=True)
        return None

    if not full_asset:
        # A close-up of a tag (it shows codes) vs. a frame that shows nothing usable.
        codes = response.get("detected_codes") if isinstance(response.get("detected_codes"), list) else []
        tag_closeup = bool(tag_readable or codes) and known
        sentence = ASSET_TAG_CLOSEUP_ONLY if tag_closeup else ASSET_PHOTO_UNUSABLE
        response["_missing_photo"] = "asset"
        response["imageReadability"] = "E"
        response["detectedAsset"] = None
        response["detected_description"] = None
        response["imageAnalysis"] = sentence
        response["condition"] = None
        if flags.is_enabled(NAME):
            response["namedescriptionmatch"] = "N"
            response["namedescriptionmatchpercent"] = 0
            response["namedescriptionreasoning"] = sentence
        if flags.is_enabled(MAKEMODEL):
            for key in _CATALOGUE_KEYS:
                response[key] = None
            response["pinecone_mode"] = "skipped_no_asset_photo"
        if flags.is_enabled(COST) and response.get("cost") is not None:
            # The band was estimated from a photo without the asset: drop it; the cost needs a person.
            for key in _COST_VALUE_KEYS:
                response[key] = None
            response["cost_check"] = "FAIL"
            response["manual_review"] = True
            reasons = list(response.get("manual_review_reasons") or [])
            if "cost_check" not in reasons:
                reasons.append("cost_check")
            response["manual_review_reasons"] = reasons
        # A tag close-up -> "asset photo not provided"; an unusable frame -> "asset is not visible".
        response["_msg_asset_photo"] = not tag_closeup
        response["_msg_barcode_photo"] = True
        if logger:
            logger.step("single_photo_policy", missing="asset", kind="tag_closeup" if tag_closeup else "unusable",
                        full_asset_known=known)
        return "asset"

    # A proper asset photo but no readable tag: the tag photo is missing; asset-side results stand.
    response["_missing_photo"] = "tag"
    if flags.is_enabled(TAG):
        response["barcodereadability"] = "NA"
        if run_tag:
            response["detectedtagnumbermatch"] = "N"
            response["detectedtagnumbermatchpercent"] = 0
    response["_msg_asset_photo"] = True
    response["_msg_barcode_photo"] = False
    if logger:
        logger.step("single_photo_policy", missing="tag", full_asset=True, tag_readable=False)
    return "tag"


__all__ = ["apply_single_photo_policy", "ASSET_TAG_CLOSEUP_ONLY", "ASSET_PHOTO_UNUSABLE"]
