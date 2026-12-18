"""Consensus make/model fill when selector leaves makemodel blank but master is clear."""

from __future__ import annotations

import json

import pytest

from gateway.services import SERVICES
from tests.test_service_fixes import run_in


@pytest.mark.parametrize("key", [s.key for s in SERVICES])
def test_consensus_fills_macbook_clears_model_when_colours_disagree(key):
    res = run_in(
        key,
        """
    import json
    from additional_asset.services.pinecone_service import resolve_masterdata_selection

    candidates = [
        {
            "_score": 0.76,
            "assetclass": "COMPUTER SYSTEMS",
            "assetclassid": 1093,
            "category": "IT Assets",
            "categoryid": 1037,
            "subcategory": "Apple",
            "subcategoryid": 101001,
            "makemodel": "MacBook",
            "makemodelid": 169327,
            "model": "MacBook black colour",
            "modelid": 2752,
        },
        {
            "_score": 0.75,
            "assetclass": "COMPUTER SYSTEMS",
            "assetclassid": 1093,
            "category": "IT Assets",
            "categoryid": 1037,
            "subcategory": "Apple",
            "subcategoryid": 101001,
            "makemodel": "MacBook",
            "makemodelid": 169327,
            "model": "MacBook grey color",
            "modelid": 2751,
        },
    ]
    # Same bug as Azure 892ed215: LLM kept subcategory, nulled make
    selection = {
        "recommendedcategory": "IT Assets",
        "recommendedsubcategory": "Apple",
        "recommendedmakemodel": None,
        "recommendedmodel": None,
    }
    pick, ids, cleared, out = resolve_masterdata_selection(
        candidates, selection, vision_text="Apple MacBook Pro"
    )
    print(json.dumps({
        "cleared": cleared,
        "makemodel": ids.get("makemodel"),
        "makemodelid": ids.get("makemodelid"),
        "model": ids.get("model"),
        "modelid": ids.get("modelid"),
        "out_mm": out.get("recommendedmakemodel"),
        "out_model": out.get("recommendedmodel"),
    }))
    """,
    )
    assert res["cleared"] is False
    assert res["makemodel"] == "MacBook"
    assert res["makemodelid"] == 169327
    # Grey vs black disagree → keep make, null model
    assert res["model"] is None
    assert res["modelid"] is None
    assert res["out_mm"] == "MacBook"
    assert res["out_model"] is None


@pytest.mark.parametrize("key", [s.key for s in SERVICES])
def test_no_consensus_on_hp_junk_keeps_make_null(key):
    res = run_in(
        key,
        """
    import json
    from additional_asset.services.pinecone_service import resolve_masterdata_selection

    candidates = [
        {"_score": 0.60, "category": "IT Assets", "subcategory": "HP",
         "makemodel": "Laptop keyboard", "makemodelid": 1, "model": ""},
        {"_score": 0.59, "category": "IT Assets", "subcategory": "HP",
         "makemodel": "laptop mouse", "makemodelid": 2, "model": ""},
        {"_score": 0.58, "category": "IT Assets", "subcategory": "HP",
         "makemodel": "Envy 360", "makemodelid": 3, "model": "hghg"},
        {"_score": 0.57, "category": "IT Assets", "subcategory": "HP",
         "makemodel": "Testing", "makemodelid": 4, "model": ""},
    ]
    selection = {
        "recommendedcategory": "IT Assets",
        "recommendedsubcategory": "HP",
        "recommendedmakemodel": None,
        "recommendedmodel": None,
    }
    pick, ids, cleared, out = resolve_masterdata_selection(
        candidates, selection, vision_text="HP Victus laptop"
    )
    print(json.dumps({
        "cleared": cleared,
        "subcategory": ids.get("subcategoryname"),
        "makemodel": ids.get("makemodel"),
        "model": ids.get("model"),
    }))
    """,
    )
    assert res["cleared"] is True
    assert res["subcategory"] == "HP"
    assert res["makemodel"] is None
    assert res["model"] is None


@pytest.mark.parametrize("key", [s.key for s in SERVICES])
def test_vision_picks_one_make_among_several(key):
    res = run_in(
        key,
        """
    import json
    from additional_asset.services.pinecone_service import resolve_masterdata_selection

    candidates = [
        {"_score": 0.70, "category": "IT Assets", "subcategory": "Laptops",
         "makemodel": "Dell Latitude 5420", "makemodelid": 6950, "model": ""},
        {"_score": 0.69, "category": "IT Assets", "subcategory": "Laptops",
         "makemodel": "Lenovo ThinkPad X1", "makemodelid": 6949, "model": ""},
        {"_score": 0.65, "category": "IT Assets", "subcategory": "Laptops",
         "makemodel": "Asus vivobook", "makemodelid": 155171, "model": "Asus k15 oled",
         "modelid": 1948},
    ]
    selection = {
        "recommendedcategory": "IT Assets",
        "recommendedsubcategory": "Laptops",
        "recommendedmakemodel": None,
        "recommendedmodel": None,
    }
    pick, ids, cleared, out = resolve_masterdata_selection(
        candidates, selection, vision_text="ASUS Vivobook S laptop"
    )
    print(json.dumps({
        "cleared": cleared,
        "makemodel": ids.get("makemodel"),
        "model": ids.get("model"),
    }))
    """,
    )
    assert res["cleared"] is False
    assert res["makemodel"] == "Asus vivobook"
    assert res["model"] == "Asus k15 oled"
