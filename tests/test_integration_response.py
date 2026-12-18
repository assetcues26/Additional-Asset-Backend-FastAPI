"""Integration response contract. Maps recorded public bodies; no network and no model calls."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "packages"))

from additional_asset.core.models import to_external_response
from additional_asset.integration import (
    SERVICE_ADDITIONAL,
    SERVICE_VALIDATION,
    format_field,
    is_integration_format,
    echo_input_fields,
    to_integration_response,
    wants_integration,
)

GOLDEN = json.loads((REPO / "tests" / "golden" / "vcr_flags_all_on.json").read_text(encoding="utf-8"))
AA = json.loads((REPO / "tests" / "golden" / "aa_e2e.json").read_text(encoding="utf-8"))


class _State:
    integration_response = False


class _Request:
    def __init__(self, header=None, query=None):
        self.state = _State()
        self.headers = {"x-response-format": header} if header else {}
        self.query_params = query or {}


def test_recorded_validation_payload_uses_the_shared_field_names():
    body = to_integration_response(SERVICE_VALIDATION, GOLDEN["response"], http_status=200)
    assert body["customerid"] == 7 and body["assetclassid"] == 3 and body["assetclassname"] == "COMPUTERS"
    assert body["categoryname"] == "IT EQUIPMENT" and body["categoryid"] == 11
    assert body["subcategoryname"] == "LAPTOP" and body["subcategoryid"] == 111
    assert body["makemodel"] == "DELL" and body["makemodelid"] == 5
    assert body["model"] == "LATITUDE 5420" and body["modelid"] == 50
    assert "recommendedmakemodel" not in body and "recommendedmodel" not in body
    assert body["assetname"] == "Dell Latitude laptop" and body["description"] == "Black laptop"
    assert body["detectedAsset"] == "Laptop" and body["detected_description"] == "Dell Latitude laptop"
    assert body["namedescriptionmatch"] == "Y" and body["namedescriptionmatchpercent"] == 92
    assert body["reasoning"] == "The photo shows the declared Dell laptop."
    assert body["finaltagnumber"] == "AT-0001" and body["finaltagsource"] == "decoded"
    assert "detectedtagnumber" not in body and "decodedtagnumber" not in body
    assert body["ocrconfidence"] is None
    for dropped in ("pinecone_mode", "tagnumber", "tagnumbersource", "llm_provider", "timings_ms", "llm_usage",
                    "imageAnalysis", "predicted_cost", "model_end_year"):
        assert dropped not in body
    assert body["barcodereadability"] == "Y" and body["barcodeposition"] == {"position": "front"}
    assert body["imageReadability"] is None
    assert "detectedtagnumbermatch" not in body and "finalverdict" not in body and "Checks" not in body
    assert body["cost"] == 85000 and body["cost_check"] == "PASS" and body["currency"] == "INR"
    assert body["cost_lower_bound"] == 60000 and body["cost_upper_bound"] == 100000
    assert body["cost_range"] == "40000-150000"
    assert body["cost_acceptance_lower"] == 40000 and body["cost_acceptance_upper"] == 150000
    assert body["acquisition_date_valid"] is True
    assert body["acquisitiondate"] == "2022-01-18" and body["model_release_year"] == 2021
    assert body["condition"]["grade"] == "Good" and body["condition"]["condition_score"] == 8
    assert body["condition"]["overall_score"] == 80
    assert body["suggested_serial_no"] == "5CD1234XYZ" and body["suggested_user_name"] == "Ravi Kumar"
    assert body["error"] is None
    assert body["manual_review"] is False


def test_name_mismatch_keeps_the_raw_verdict_and_does_not_compare_a_tag():
    body = to_integration_response(
        SERVICE_VALIDATION,
        {
            "CustomerId": 7,
            "CategoryId": 11,
            "UserAssetName": "Asset 9799",
            "UserDescription": "Dell Latitude 5420 laptop",
            "UserTagNumber": "AT-0001",
            "Cost": 85000,
            "Currency": "INR",
            "NameDescriptionMatch": "N",
            "NameDescriptionMatchPercent": 20,
            "NameDescriptionReasoning": "Name does not match the photo.",
            "DetectedTagNumberMatch": "N/A",
            "CostCheck": "N/A",
            "PineconeMode": "skipped_name_fail",
            "ManualReview": False,
            "ManualReviewReasons": [],
            "error": None,
        },
        http_status=200,
    )
    assert body["namedescriptionmatch"] == "N" and body["namedescriptionmatchpercent"] == 20
    assert body["reasoning"] == "Name does not match the photo."
    assert body["assetname"] == "Asset 9799" and body["cost_check"] is None
    assert "pinecone_mode" not in body
    assert body["finaltagnumber"] is None and "detectedtagnumber" not in body and "detectedtagnumbermatch" not in body
    assert body["error"] is None


def test_a_missing_verdict_stays_null_and_a_turned_off_check_is_not_filled_in():
    unavailable = to_integration_response(
        SERVICE_VALIDATION,
        {"NameDescriptionMatch": None, "error": "429 RESOURCE_EXHAUSTED"},
        http_status=200,
    )
    assert unavailable["namedescriptionmatch"] is None
    assert unavailable["error"] == "429 RESOURCE_EXHAUSTED"

    off = to_integration_response(
        SERVICE_VALIDATION,
        {
            "UserAssetName": "Laptop",
            "Cost": 85000,
            "AcquisitionDate": "2022-01-18",
            "ManualReview": False,
            "TagNumber": dict.fromkeys(
                ("decodedtagnumber", "detectedtagnumber", "tagnumbersource", "barcodereadability", "barcodeposition")
            ),
        },
        http_status=200,
    )
    assert off["assetname"] == "Laptop" and off["namedescriptionmatch"] is None
    assert off["cost"] == 85000 and off["cost_check"] is None and off["cost_lower_bound"] is None
    assert off["acquisitiondate"] == "2022-01-18"
    assert off["finaltagnumber"] is None and off["categoryname"] is None


def test_cost_pass_with_manual_review_keeps_both():
    body = to_integration_response(
        SERVICE_VALIDATION,
        {
            "Cost": 5000000,
            "CostCheck": "PASS",
            "ManualReview": True,
            "ManualReviewReasons": ["cost_check"],
        },
        http_status=200,
    )
    assert body["cost_check"] == "manual review required" and body["manual_review"] is True
    assert body["manual_review_reasons"] == ["cost_check"] and body["cost"] == 5000000
    failed = to_integration_response(
        SERVICE_VALIDATION,
        {
            "CostCheck": "FAIL",
            "CostLowerBound": 85000,
            "CostUpperBound": 125000,
            "CostAcceptanceLower": 50000,
            "CostAcceptanceUpper": 187500,
            "CostRange": "50000-187500",
            "ManualReview": True,
            "ManualReviewReasons": ["cost_check"],
        },
        http_status=200,
    )
    assert failed["cost_check"] == "manual review required"
    assert failed["cost_lower_bound"] == 85000 and failed["cost_upper_bound"] == 125000
    assert failed["cost_acceptance_lower"] == 50000 and failed["cost_acceptance_upper"] == 187500
    assert failed["cost_range"] == "50000-187500"


def test_recorded_additional_asset_payload_generates_then_fetches_masters():
    external = to_external_response(AA["content"]["response"])
    body = to_integration_response(SERVICE_ADDITIONAL, external, http_status=200)
    assert "namedescriptionmatch" not in body and "cost_check" not in body and "Checks" not in body
    assert body["customerid"] == 1
    assert body["detectedAsset"] == "Laptop" and body["detected_description"] == "Dell Latitude laptop"
    assert "imageAnalysis" not in body and "tagnumbersource" not in body
    assert "llm_provider" not in body and "timings_ms" not in body and "llm_usage" not in body
    assert "model_end_year" not in body
    assert body["suggested_serial_no"] == "5CD1234XYZ"
    assert body["finaltagnumber"] == "AT-0001" and body["finaltagsource"] == "decoded"
    assert body["barcodereadability"] == "Y" and body["barcodeposition"] == {"position": "front"}
    assert body["ocrconfidence"] is None and body["cost_range"] is None
    assert body["condition"] is None
    assert body["subcategoryname"] == "LAPTOP" and body["subcategoryid"] == 111
    assert body["makemodel"] == "DELL" and body["makemodelid"] == 5
    assert "predicted_cost" not in body and body["cost_lower_bound"] is None
    assert "cost_reasoning" not in body and "valuation_confidence" not in body
    assert "cost_check" not in body and "namedescriptionmatch" not in body
    assert body["error"] is None


def test_additional_asset_cost_recommendation_uses_the_shared_cost_names():
    body = to_integration_response(
        SERVICE_ADDITIONAL,
        {
            "CustomerId": 123,
            "AssetName": "ASUS Vivobook S",
            "CostRecommendation": {
                "CostLowerBound": 45000.0,
                "CostUpperBound": 72000.0,
                "PredictedCost": 58500.0,
                "CostRange": "45000-72000",
                "Currency": "INR",
                "CostReasoning": "India new corporate buying range.",
                "ValuationConfidence": 0.82,
                "ModelReleaseYear": 2023,
                "ModelEndYear": None,
            },
        },
        http_status=200,
    )
    assert body["detectedAsset"] == "ASUS Vivobook S"
    assert body["currency"] == "INR" and body["cost_range"] is None
    assert body["cost_lower_bound"] == 45000.0 and body["cost_upper_bound"] == 72000.0
    assert body["cost_acceptance_lower"] is None and body["cost_acceptance_upper"] is None
    assert body["model_release_year"] == 2023
    assert "model_end_year" not in body and "imageAnalysis" not in body
    assert "llm_provider" not in body and "timings_ms" not in body and "llm_usage" not in body
    assert "predicted_cost" not in body
    assert "cost_reasoning" not in body and "valuation_confidence" not in body
    assert "cost_check" not in body


def test_condition_keeps_the_shared_inner_names():
    raw = {
        "grade": "Fair",
        "condition_score": 6,
        "summary": "Screen crack.",
        "damage_items": [{"location": ["lid", "hinge"], "type": "crack", "severity": "severe"}],
        "has_damage": True,
        "damage_count": 1,
    }
    body = to_integration_response(
        SERVICE_VALIDATION,
        {"AssetCondition": raw},
        http_status=200,
    )
    assert body["condition"]["grade"] == "Fair" and body["condition"]["condition_score"] == 6
    assert body["condition"]["summary"] == "Screen crack."
    assert body["condition"]["damage_items"][0]["location"] == ["lid", "hinge"]
    assert "Grade" not in body["condition"]


def test_validation_error_uses_the_same_document():
    body = to_integration_response(
        SERVICE_VALIDATION,
        {"request_id": "req-1"},
        http_status=400,
        error_code="PAYLOAD_VALIDATION_FAILED",
        error_detail="Missing required field: customerid",
    )
    assert body["request_id"] == "req-1"
    assert body["error"] == "PAYLOAD_VALIDATION_FAILED: Missing required field: customerid"
    assert body["namedescriptionmatch"] is None and body["finaltagnumber"] is None
    assert body["assetname"] is None and body["suggested_serial_no"] is None

    pipeline = to_integration_response(
        SERVICE_ADDITIONAL,
        {"request_id": "req-2", "error": "PHASE1_FAILED: model overloaded"},
        http_status=502,
    )
    assert pipeline["request_id"] == "req-2"
    assert pipeline["error"] == "PHASE1_FAILED: model overloaded"
    assert pipeline["detectedAsset"] is None
    assert "namedescriptionmatch" not in pipeline and "Checks" not in pipeline


def test_ocr_tag_carries_a_read_confidence_and_a_barcode_decode_does_not():
    ocr = to_integration_response(
        SERVICE_VALIDATION,
        {"TagNumber": {"detectedtagnumber": "AT-9", "tagnumbersource": "vision", "barcodereadability": "Y"}},
        http_status=200,
    )
    assert ocr["finaltagnumber"] == "AT-9" and ocr["finaltagsource"] == "detected"
    assert "detectedtagnumber" not in ocr and "decodedtagnumber" not in ocr and "tagnumbersource" not in ocr
    assert ocr["ocrconfidence"] == 1.0
    preferred = to_integration_response(
        SERVICE_VALIDATION,
        {"TagNumber": {"decodedtagnumber": "10000777", "detectedtagnumber": "100007771", "tagnumbersource": "decoded", "barcodereadability": "Y"}},
        http_status=200,
    )
    assert preferred["finaltagnumber"] == "10000777" and preferred["finaltagsource"] == "decoded"
    blank = to_integration_response(SERVICE_VALIDATION, {"TagNumber": {"barcodereadability": "NA"}}, http_status=200)
    assert blank["finaltagnumber"] is None and blank["finaltagsource"] is None
    unreadable = to_integration_response(
        SERVICE_VALIDATION,
        {"TagNumber": {"detectedtagnumber": "UNREADABLE", "tagnumbersource": "vision", "barcodereadability": "E"}},
        http_status=200,
    )
    assert unreadable["finaltagnumber"] is None and unreadable["finaltagsource"] is None
    assert unreadable["barcodereadability"] == "E"
    scored = to_integration_response(
        SERVICE_ADDITIONAL,
        {"AssetName": "Laptop", "TagNumber": {"detectedtagnumber": "AT-9", "tagnumbersource": "vision", "ocrconfidence": 0.82}},
        http_status=200,
    )
    assert "tagnumbersource" not in scored and scored["finaltagsource"] == "detected"
    assert scored["ocrconfidence"] == 0.82
    assert "namedescriptionmatch" not in scored


def test_msg_lists_every_failed_check_and_manual_review():
    body = to_integration_response(
        SERVICE_VALIDATION,
        {
            "UserAssetName": "HP Printer",
            "NameDescriptionMatch": "N",
            "NameDescriptionReasoning": "The name describes a tank but the image shows a pump",
            "DetectedAsset": "Dell laptop",
            "ImageAnalysis": "A Dell laptop.",
            "Cost": 500000,
            "Currency": "INR",
            "CostCheck": "PASS",
            "CostAcceptanceLower": 43333,
            "CostAcceptanceUpper": 127500,
            "ManualReview": True,
            "ManualReviewReasons": ["cost_check", "acquisition_date"],
            "AcquisitionDate": "2018-01-15",
            "ModelReleaseYear": 2020,
            "AcquisitionDateValid": False,
            "AcquisitionDateInvalidReason": "before_release",
            "TagNumber": {"barcodereadability": "E", "barcodeposition": "underside"},
            "msg": "Handwritten serial needs a check.",
        },
        http_status=200,
    )
    assert body["msg"] == (
        "The name describes a tank but the image shows a pump. "
        "Declared acquisition cost INR 500000 is outside the expected range INR 43333 - 127500 for this asset. "
        "Acquisition date 2018-01-15 predates model release year 2020. "
        "The uploaded tag/barcode photo could not be read, so the tag number could not be verified. "
        "Please retake the tag photo. "
        "Handwritten serial needs a check."
    )
    no_reason = to_integration_response(
        SERVICE_VALIDATION,
        {"NameDescriptionMatch": "N", "DetectedAsset": "Pump", "ImageAnalysis": "A pump."},
        http_status=200,
    )
    assert no_reason["msg"] == "Asset name/description does not match the uploaded image."
    # LLM often prefixes the sentence with the verdict letter — strip it for msg.
    verdict_prefix = to_integration_response(
        SERVICE_VALIDATION,
        {
            "NameDescriptionMatch": "N",
            "NameDescriptionReasoning": (
                "N. The asset name ASSET001 does not describe the visible HP printer, "
                "and the tag is attached to a generic QR code sticker, not the asset."
            ),
            "DetectedAsset": "HP printer",
            "ImageAnalysis": "An HP printer.",
        },
        http_status=200,
    )
    assert verdict_prefix["msg"] == (
        "The asset name ASSET001 does not describe the visible HP printer, "
        "and the tag is attached to a generic QR code sticker, not the asset."
    )
    assert not (verdict_prefix["msg"] or "").startswith("N.")
    # Decoded tag present + barcodereadability NA must not claim "no company barcode".
    tag_found = to_integration_response(
        SERVICE_VALIDATION,
        {
            "DetectedAsset": "Dell monitor",
            "ImageAnalysis": "A Dell monitor.",
            "ImageReadability": "Y",
            "TagNumber": {
                "decodedtagnumber": "g11",
                "tagnumbersource": "decoded",
                "barcodereadability": "NA",
            },
            "_MsgTagCheck": True,
        },
        http_status=200,
    )
    assert tag_found["finaltagnumber"] == "g11"
    assert "No company barcode" not in (tag_found["msg"] or "")
    placeholder = to_integration_response(
        SERVICE_VALIDATION,
        {
            "Cost": 1,
            "CostCheck": "PASS",
            "ManualReview": True,
            "ManualReviewReasons": ["cost_check"],
        },
        http_status=200,
    )
    assert placeholder["msg"] == "Declared acquisition cost is 1, which is not a valid cost."
    after_end = to_integration_response(
        SERVICE_VALIDATION,
        {
            "AcquisitionDate": "2024-06-01",
            "ModelEndYear": 2021,
            "AcquisitionDateValid": False,
            "AcquisitionDateInvalidReason": "after_discontinuation",
        },
        http_status=200,
    )
    assert after_end["msg"] == (
        "Acquisition date 2024-06-01 is after model was discontinued (end year 2021)."
    )
    future = to_integration_response(
        SERVICE_VALIDATION,
        {
            "AcquisitionDate": "2031-06-01",
            "AcquisitionDateValid": False,
            "AcquisitionDateInvalidReason": "future_date",
        },
        http_status=200,
    )
    assert future["msg"] == "Acquisition date 2031-06-01 is in the future."
    missing = to_integration_response(
        SERVICE_ADDITIONAL,
        {"ImageAnalysis": "A blank frame.", "ImageReadability": "E", "TagNumber": {"barcodereadability": "NA"}},
        http_status=200,
    )
    # No TagNumberCheck flag → legacy AA behaviour: tag/barcode lines still appear.
    assert missing["msg"] == (
        "Asset is not visible in uploaded image(s). "
        "No company barcode was found in the uploaded image(s)."
    )
    aa_tag_off = to_integration_response(
        SERVICE_ADDITIONAL,
        {
            "ImageAnalysis": "A blank frame.",
            "ImageReadability": "E",
            "TagNumber": {"barcodereadability": "NA"},
            "_MsgTagCheck": False,
        },
        http_status=200,
    )
    assert aa_tag_off["msg"] == "Asset is not visible in uploaded image(s)."
    assert "barcode" not in (aa_tag_off["msg"] or "").lower()
    aa_tag_on = to_integration_response(
        SERVICE_ADDITIONAL,
        {
            "ImageAnalysis": "A blank frame.",
            "ImageReadability": "E",
            "TagNumber": {"barcodereadability": "E"},
            "_MsgTagCheck": True,
        },
        http_status=200,
    )
    assert "tag number could not be verified" in (aa_tag_on["msg"] or "").lower()

    tag_check_off = to_integration_response(
        SERVICE_VALIDATION,
        {
            "DetectedAsset": "Pump",
            "ImageAnalysis": "A pump.",
            "ImageReadability": "Y",
            "TagNumber": {"barcodereadability": "E"},
            "_MsgAssetPhoto": True,
            "_MsgBarcodePhoto": True,
            "_MsgTagCheck": False,
            "_MsgAssetSideCheck": True,
        },
        http_status=200,
    )
    assert tag_check_off["msg"] is None
    assert "tag number" not in (tag_check_off["msg"] or "").lower()

    tag_check_off_only_asset = to_integration_response(
        SERVICE_VALIDATION,
        {
            "DetectedAsset": "Pump",
            "ImageAnalysis": "A pump.",
            "ImageReadability": "Y",
            "TagNumber": {"barcodereadability": "NA"},
            "_MsgAssetPhoto": True,
            "_MsgBarcodePhoto": False,
            "_MsgTagCheck": False,
            "_MsgAssetSideCheck": True,
        },
        http_status=200,
    )
    assert tag_check_off_only_asset["msg"] is None
    only_asset = to_integration_response(
        SERVICE_VALIDATION,
        {
            "DetectedAsset": "Pump",
            "ImageAnalysis": "A pump.",
            "ImageReadability": "Y",
            "TagNumber": {"barcodereadability": "NA"},
            "_MsgAssetPhoto": True,
            "_MsgBarcodePhoto": False,
            "_MsgTagCheck": True,
            "_MsgAssetSideCheck": True,
        },
        http_status=200,
    )
    assert only_asset["msg"] == (
        "Tag/barcode photo not provided - only an asset photo was uploaded, so the tag "
        "number could not be verified."
    )
    assert "No company barcode was found" not in only_asset["msg"]
    only_tag = to_integration_response(
        SERVICE_VALIDATION,
        {
            "ImageReadability": "E",
            "TagNumber": {"decodedtagnumber": "AT-1", "tagnumbersource": "decoded", "barcodereadability": "Y"},
            "_MsgAssetPhoto": False,
            "_MsgBarcodePhoto": True,
            "_MsgTagCheck": True,
            "_MsgAssetSideCheck": True,
        },
        http_status=200,
    )
    assert only_tag["msg"] == (
        "Asset photo not provided - only a tag/barcode photo was uploaded, so the asset "
        "name, make/model, condition and cost could not be verified."
    )
    assert "Asset is not visible" not in only_tag["msg"]
    tag_only_plan = to_integration_response(
        SERVICE_VALIDATION,
        {
            "ImageReadability": "E",
            "_MsgAssetPhoto": True,
            "_MsgBarcodePhoto": True,
            "_MsgTagCheck": True,
            "_MsgAssetSideCheck": False,
        },
        http_status=200,
    )
    assert tag_only_plan["msg"] is None
    clear = to_integration_response(
        SERVICE_VALIDATION,
        {
            "DetectedAsset": "Dell laptop",
            "ImageAnalysis": "A Dell laptop.",
            "NameDescriptionMatch": "Y",
            "CostCheck": "PASS",
            "AcquisitionDateValid": True,
            "TagNumber": {"decodedtagnumber": "10000777", "tagnumbersource": "decoded", "barcodereadability": "Y"},
        },
        http_status=200,
    )
    assert clear["msg"] is None


def test_barcode_position_is_always_the_object_and_inputs_are_copied():
    text = to_integration_response(
        SERVICE_VALIDATION,
        {"TagNumber": {"barcodeposition": "Tag is on the bottom casing near the vents.", "barcodereadability": "Y"}},
        http_status=200,
    )
    wrapped = to_integration_response(
        SERVICE_VALIDATION,
        {"TagNumber": {"barcodeposition": {"position": "Tag is on the bottom casing near the vents."}, "barcodereadability": "E"}},
        http_status=200,
    )
    assert text["barcodeposition"] == {"position": "Tag is on the bottom casing near the vents."}
    assert wrapped["barcodeposition"] == {"position": "Tag is on the bottom casing near the vents."}
    body = to_integration_response(
        SERVICE_VALIDATION,
        {"CustomerId": 7, "CategoryName": "IT EQUIPMENT", "Cost": 85000},
        http_status=200,
    )
    echo_input_fields(body, [
        ("AssetId", 1000001),
        ("AssetTaggingDetailID", 2000001),
        ("CompanyId", 101),
        ("ClassNumber", "21000"),
        ("TaggingAI", True),
        ("RoomNumber", "B-204"),
        ("CategoryName", "DECLARED"),
        ("AssetImage", "a-very-long-photo"),
        ("BarcodeImage", object()),
    ])
    assert body["assetid"] == 1000001 and body["assettaggingdetailid"] == 2000001
    assert body["companyid"] == 101 and body["classnumber"] == "21000"
    assert body["taggingai"] is True and body["roomnumber"] == "B-204"
    assert body["categoryname"] == "IT EQUIPMENT"
    assert "assetimage" not in body and "barcodeimage" not in body


def test_format_selection():
    assert is_integration_format(" Integration ") and is_integration_format("v1")
    assert not is_integration_format("") and not is_integration_format("legacy")
    assert format_field([("ResponseFormat", "integration"), ("CustomerId", 1)]) == "integration"
    assert format_field([("response_format", "v1")]) == "v1"
    assert wants_integration(_Request(header="integration"))
    assert wants_integration(_Request(query={"response_format": "v1"}))
    plain = _Request()
    assert not wants_integration(plain)


def test_integration_output_strips_db_unsafe_characters():
    body = to_integration_response(
        SERVICE_VALIDATION,
        {
            "DetectedAsset": "Jost's stacker",
            "Description": "Black laptop — 15 inch",
            "NameDescriptionMatch": "N",
            "NameDescriptionReasoning": "The photo doesn't match; it's a printer.",
            "ImageReadability": "Y",
            "AssetCondition": {"grade": "Good", "summary": "Scratch on lid; 85% clean."},
            "TagNumber": {
                "barcodeposition": "Front — near vents",
                "barcodereadability": "Y",
                "decodedtagnumber": "AT-1",
                "tagnumbersource": "decoded",
            },
        },
        http_status=200,
    )
    assert body["detectedAsset"] == "Josts stacker"
    assert body["detected_description"] == "Black laptop - 15 inch"
    assert "'" not in (body["reasoning"] or "")
    assert "—" not in (body["reasoning"] or "")
    assert body["msg"] is not None
    assert "'" not in body["msg"] and ";" not in body["msg"]
    assert body["condition"]["summary"] == "Scratch on lid, 85 percent clean."
    assert body["barcodeposition"] == {"position": "Front - near vents"}
    echo_input_fields(body, [("RoomNote", "Owner's room — B")])
    assert body["roomnote"] == "Owners room - B"


def test_recapture_msg_stays_db_safe():
    body = to_integration_response(
        SERVICE_ADDITIONAL,
        {
            "AssetName": "Chair",
            "ImageAnalysis": "Chair shown on a laptop.",
            "ImageReadability": "E",
            "_Recaptured": ["device_ui"],
        },
        http_status=200,
    )
    assert body["msg"] == (
        "The asset photo appears to be a photo of another image (a screen or printout), not of "
        "the asset itself. Please photograph the physical asset."
    )
