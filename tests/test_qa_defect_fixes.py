"""Unit coverage for the five live QA defects + latency defaults."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "packages"))

from additional_asset.services.tag_merge import extract_leading_asset_tag, merge_tag_fields
from additional_asset.utils.db_safe import to_db_safe_text
from additional_asset.utils.vision_type_filter import (
    filter_pinecone_candidates_by_vision,
    should_refuse_master_selection,
)
from gateway.services import SERVICES
from tests.test_service_fixes import run_in


def test_db_safe_strips_apostrophe_semicolon_emdash():
    assert "'" not in to_db_safe_text("Jost's")
    assert ";" not in to_db_safe_text("a; b")
    assert "—" not in to_db_safe_text("only a tag photo — retake")
    assert to_db_safe_text("only a tag photo — retake") == "only a tag photo - retake"


def test_beetel_structured_qr_keeps_leading_tag():
    polluted = "40000000001-3   Assets Name: Beetel Phone Model XYZ"
    assert extract_leading_asset_tag(polluted) == "40000000001-3"
    out = merge_tag_fields(
        {"detectedtagnumber": None, "detected_codes": []},
        [{"text": polluted, "format": "QR_CODE", "image": "barcode"}],
    )
    assert out["decodedtagnumber"] == "40000000001-3"
    assert "Assets Name" not in (out["decodedtagnumber"] or "")


@pytest.mark.parametrize("key", [s.key for s in SERVICES if s.key == "vcr"])
def test_ancient_date_fails_when_release_year_null(key):
    res = run_in(
        key,
        """
    import json
    from datetime import date
    from asset_validator.services.cost_service import apply_cost_date_from_gemini

    ancient = apply_cost_date_from_gemini(
        {"model_release_year": None, "cost_lower_bound": None, "cost_upper_bound": None},
        detected_asset="laptop",
        image_analysis="black laptop",
        user_cost=1000,
        acquisition_date=date(1990, 1, 15),
        request_id="t",
        today=date(2026, 3, 16),
        user_asset_name="Laptop",
    )
    recent = apply_cost_date_from_gemini(
        {"model_release_year": None, "cost_lower_bound": None, "cost_upper_bound": None},
        detected_asset="laptop",
        image_analysis="black laptop",
        user_cost=1000,
        acquisition_date=date(2020, 6, 1),
        request_id="t2",
        today=date(2026, 3, 16),
        user_asset_name="Laptop",
    )
    print(json.dumps({
        "ancient_valid": ancient.acquisition_date_valid,
        "ancient_reason": ancient.acquisition_date_invalid_reason,
        "recent_valid": recent.acquisition_date_valid,
        "recent_reason": recent.acquisition_date_invalid_reason,
    }))
    """,
    )
    assert res["ancient_valid"] is False
    assert res["ancient_reason"] == "invalid_release_year"
    assert res["recent_valid"] is True
    assert res["recent_reason"] is None


@pytest.mark.parametrize("key", [s.key for s in SERVICES if s.key == "vcr"])
def test_reconcile_does_not_lift_colour_conflict(key):
    res = run_in(
        key,
        """
    import json
    from asset_validator.utils.classification_match import reconcile_namedescription_with_vision

    output = {
        "namedescriptionmatch": "N",
        "namedescriptionmatchpercent": 20,
        "namedescriptionreasoning": "N: colour does not match (black vs white).",
        "detectedAsset": "office desk",
        "imageAnalysis": "A white wooden office desk with drawers.",
    }
    reconcile_namedescription_with_vision(output, "Black office desk")
    colour_kept = output["namedescriptionmatch"]

    output2 = {
        "namedescriptionmatch": "N",
        "namedescriptionmatchpercent": 25,
        "namedescriptionreasoning": "N: brand mismatch Dell vs Apple.",
        "detectedAsset": "Apple MacBook laptop",
        "imageAnalysis": "A silver MacBook on a desk.",
    }
    reconcile_namedescription_with_vision(output2, "Dell Laptop")
    brand_kept = output2["namedescriptionmatch"]

    output3 = {
        "namedescriptionmatch": "N",
        "namedescriptionmatchpercent": 40,
        "namedescriptionreasoning": "N: wording differs.",
        "detectedAsset": "office desk",
        "imageAnalysis": "A wooden office desk.",
    }
    reconcile_namedescription_with_vision(output3, "Office table")
    family_lifted = output3["namedescriptionmatch"]

    print(json.dumps({
        "colour_kept": colour_kept,
        "brand_kept": brand_kept,
        "family_lifted": family_lifted,
    }))
    """,
    )
    assert res["colour_kept"] == "N"
    assert res["brand_kept"] == "N"
    assert res["family_lifted"] == "Y"


def test_refuse_placeholder_and_furniture_vs_laptop():
    assert (
        should_refuse_master_selection(
            vision_text="black laptop computer",
            category="Furniture",
            subcategory="Sub CAt 110",
            makemodel="MODE 179",
        )
        == "placeholder_subcategory"
    )
    assert (
        should_refuse_master_selection(
            vision_text="HP LaserJet printer",
            category="Furniture",
            subcategory="Tables",
            makemodel="Godrej Office Table",
        )
        == "category_vision_conflict"
    )
    kept = filter_pinecone_candidates_by_vision(
        [
            {"subcategory": "Sub CAt 110", "makemodel": "MODE 179", "model": ""},
            {"subcategory": "Laptops", "makemodel": "Dell Latitude", "model": "5410"},
        ],
        "black Dell laptop",
    )
    assert len(kept) == 1
    assert kept[0]["subcategory"] == "Laptops"


@pytest.mark.parametrize("key", [s.key for s in SERVICES if s.key == "vcr"])
def test_latency_defaults_favor_critical_path(key):
    res = run_in(
        key,
        """
    import json
    from validation_catalogue.core import config as vcr_config
    print(json.dumps({
        "separate_fx": vcr_config.separate_field_extraction_enabled(),
        "pinecone_wave1": vcr_config.speculative_pinecone_wave1_enabled(),
        "spec_wave2": vcr_config.speculative_wave2_enabled(),
    }))
    """,
    )
    assert res["separate_fx"] is False
    assert res["pinecone_wave1"] is True
    assert res["spec_wave2"] is True
