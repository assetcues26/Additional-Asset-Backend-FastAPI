"""Request / response contracts for Additional Asset."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from pydantic import TypeAdapter, ValidationError

_BOOL = TypeAdapter(bool)
_TAG_CHECK_KEYS = frozenset({"tagnumbercheck"})


@dataclass
class AdditionalAssetRequest:
    asset_image_bytes: bytes
    barcode_image_bytes: bytes
    customerid: int
    categoryid: int | None = None
    assetclassid: int | None = None
    source: str = "multipart"  # multipart | json
    # Optional TagNumberCheck. None = key not sent → keep legacy tag read + msg behaviour.
    # True = tag logic on. False = skip tag decode/merge outputs and tag-verify messages.
    tag_number_check: bool | None = None

    @property
    def run_tag_logic(self) -> bool:
        """False only when the client explicitly sent TagNumberCheck=false."""
        return self.tag_number_check is not False


def parse_optional_tag_number_check(items: Iterable[tuple[Any, Any]]) -> bool | None:
    """Read TagNumberCheck from request pairs. Absent → None; bad value → ValueError."""
    found = None
    saw = False
    for key, value in items:
        if not isinstance(key, str):
            continue
        compact = key.lower().replace("_", "").replace("-", "")
        if compact in _TAG_CHECK_KEYS:
            found = value
            saw = True
    if not saw:
        return None
    try:
        return _BOOL.validate_python(found)
    except ValidationError as exc:
        raise ValueError(
            f"tagnumbercheck must be a boolean, got: {found!r}"
        ) from exc


# Tag response fields cleared when TagNumberCheck is explicitly false.
TAG_OUTPUT_KEYS: tuple[str, ...] = (
    "decodedtagnumber",
    "detectedtagnumber",
    "tagnumbersource",
    "barcodereadability",
    "barcodeposition",
    "tag_number_status",
    "decodedtagnumbers",
    "detectedtagnumbers",
    "multiplebarcodesdetected",
)


@dataclass
class StepLog:
    phase: str
    detail: dict[str, Any] = field(default_factory=dict)
    latency_ms: float | None = None


# Internal pipeline keys (LLM / join). Mapped to PascalCase at HTTP boundary.
# Cost keys are always present (null when COST_RECOMMENDATION_ENABLED=false or soft-fail).
RESPONSE_KEYS = (
    "imageAnalysis",
    "detectedAsset",
    "detected_description",
    "condition",
    "decodedtagnumber",
    "detectedtagnumber",
    "tagnumbersource",
    "customerid",
    "assetclassid",
    "assetclassname",
    "categoryid",
    "categoryname",
    "subcategoryid",
    "subcategoryname",
    "makemodelid",
    "makemodel",
    "model",
    "modelid",
    "cost_lower_bound",
    "cost_upper_bound",
    "predicted_cost",
    "cost_range",
    "cost_currency",
    "cost_identified_model",
    "cost_asset_class",
    "valuation_confidence",
    "cost_reasoning",
    "model_release_year",
    "model_end_year",
    # Serial number / employee name read from the photos (null when nothing usable).
    # extraction_msg is shown as "msg"; kept separate from validation's internal msg.
    "suggested_serial_no",
    "suggested_user_name",
    "extraction_msg",
    "request_id",
    "llm_provider",
    "timings_ms",
    "llm_usage",
    "error",
)


def empty_response(request_id: str, *, customerid=None, categoryid=None, assetclassid=None) -> dict[str, Any]:
    body: dict[str, Any] = {k: None for k in RESPONSE_KEYS}
    body["request_id"] = request_id
    body["customerid"] = customerid
    body["categoryid"] = categoryid
    body["assetclassid"] = assetclassid
    from additional_asset.core.config import llm_provider_label

    body["llm_provider"] = llm_provider_label()
    body["timings_ms"] = {}
    body["llm_usage"] = None
    body["error"] = None
    return body


def to_external_response(internal: dict[str, Any]) -> dict[str, Any]:
    """Map internal pipeline keys to the public PascalCase API contract."""
    return {
        "ImageAnalysis": internal.get("imageAnalysis"),
        "AssetName": internal.get("detectedAsset"),
        "Description": internal.get("detected_description"),
        "AssetClassName": internal.get("assetclassname"),
        "MakeModel": internal.get("makemodel"),
        "Model": internal.get("model"),
        "CategoryName": internal.get("categoryname"),
        "SubCategoryName": internal.get("subcategoryname"),
        "MakeModelId": internal.get("makemodelid"),
        "ModelId": internal.get("modelid"),
        "CategoryId": internal.get("categoryid"),
        "CustomerId": internal.get("customerid"),
        "AssetClassId": internal.get("assetclassid"),
        "SubCategoryId": internal.get("subcategoryid"),
        "AssetCondition": internal.get("condition"),
        "ImageReadability": internal.get("imageReadability"),
        "TagNumber": {
            "decodedtagnumber": internal.get("decodedtagnumber"),
            "detectedtagnumber": internal.get("detectedtagnumber"),
            "tagnumbersource": internal.get("tagnumbersource"),
            "barcodereadability": internal.get("barcodereadability"),
            "barcodeposition": internal.get("barcodeposition"),
        },
        "CostRecommendation": {
            "CostLowerBound": internal.get("cost_lower_bound"),
            "CostUpperBound": internal.get("cost_upper_bound"),
            "PredictedCost": internal.get("predicted_cost"),
            "CostRange": internal.get("cost_range"),
            "Currency": internal.get("cost_currency"),
            "IdentifiedModel": internal.get("cost_identified_model"),
            "AssetClass": internal.get("cost_asset_class"),
            "ValuationConfidence": internal.get("valuation_confidence"),
            "CostReasoning": internal.get("cost_reasoning"),
            "ModelReleaseYear": internal.get("model_release_year"),
            "ModelEndYear": internal.get("model_end_year"),
        },
        "SuggestedSerialNo": internal.get("suggested_serial_no"),
        "SuggestedUserName": internal.get("suggested_user_name"),
        "msg": internal.get("extraction_msg"),
        "request_id": internal.get("request_id"),
        "llm_provider": internal.get("llm_provider"),
        "timings_ms": internal.get("timings_ms"),
        "llm_usage": internal.get("llm_usage"),
        "error": internal.get("error"),
        # Private msg hints (consumed by the integration formatter).
        **(
            {"_MsgTagCheck": internal["_msg_tag_check"]}
            if "_msg_tag_check" in internal
            else {}
        ),
        **(
            {"_Recaptured": internal["_recaptured"]}
            if internal.get("_recaptured")
            else {}
        ),
    }
