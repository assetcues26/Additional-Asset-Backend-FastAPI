"""Step 3: keep class/category/subcategory when make/model is missing from master."""

from __future__ import annotations

import json
import time

import pytest

from gateway.services import SERVICES
from tests.test_service_fixes import run_in


@pytest.mark.parametrize("key", [s.key for s in SERVICES])
def test_hp_victus_keeps_laptop_hierarchy_without_hp_row(key):
    res = run_in(
        key,
        """
    import json, time
    from additional_asset.services.pinecone_service import resolve_masterdata_selection

    candidates = [
        {
            "_score": 0.81,
            "assetclass": "CP Computer and Peripheral",
            "assetclassid": "ac1",
            "category": "IT Assets",
            "categoryid": "c1",
            "subcategory": "Laptop",
            "subcategoryid": "s1",
            "makemodel": "Dell",
            "makemodelid": "m-dell",
            "model": "Latitude 5420",
            "modelid": "mod1",
        },
        {
            "_score": 0.79,
            "assetclass": "CP Computer and Peripheral",
            "assetclassid": "ac1",
            "category": "IT Assets",
            "categoryid": "c1",
            "subcategory": "Laptop",
            "subcategoryid": "s1",
            "makemodel": "Apple",
            "makemodelid": "m-apple",
            "model": "MacBook Pro",
            "modelid": "mod2",
        },
    ]
    # Gemini wiped everything because HP Victus was not in the list
    selection = {
        "recommendedcategory": None,
        "recommendedsubcategory": None,
        "recommendedmakemodel": None,
        "recommendedmodel": None,
        "recommendation_confidence": 0,
    }
    t0 = time.perf_counter()
    pick, ids, cleared, out = resolve_masterdata_selection(candidates, selection)
    elapsed_ms = (time.perf_counter() - t0) * 1000

    # With category hint but null subcategory
    selection2 = {
        "recommendedcategory": "IT Assets",
        "recommendedsubcategory": None,
        "recommendedmakemodel": None,
        "recommendedmodel": None,
    }
    pick2, ids2, cleared2, out2 = resolve_masterdata_selection(candidates, selection2)

    # Unmatched make under correct subcategory
    selection3 = {
        "recommendedcategory": "IT Assets",
        "recommendedsubcategory": "Laptop",
        "recommendedmakemodel": "HP",
        "recommendedmodel": "Victus",
    }
    pick3, ids3, cleared3, out3 = resolve_masterdata_selection(candidates, selection3)

    print(json.dumps({
        "step": 3,
        "elapsed_ms": round(elapsed_ms, 4),
        "wiped_gemini": {
            "subcategory": ids.get("subcategoryname"),
            "category": ids.get("categoryname"),
            "assetclass": ids.get("assetclassname"),
            "makemodel": ids.get("makemodel"),
            "model": ids.get("model"),
            "cleared": cleared,
            "out_sub": out.get("recommendedsubcategory"),
        },
        "category_hint": {
            "subcategory": ids2.get("subcategoryname"),
            "makemodel": ids2.get("makemodel"),
            "cleared": cleared2,
        },
        "unmatched_hp": {
            "subcategory": ids3.get("subcategoryname"),
            "makemodel": ids3.get("makemodel"),
            "model": ids3.get("model"),
            "cleared": cleared3,
            "out_mm": out3.get("recommendedmakemodel"),
        },
    }))
    """,
    )
    w = res["wiped_gemini"]
    assert w["subcategory"] == "Laptop"
    assert w["category"] == "IT Assets"
    assert w["assetclass"] == "CP Computer and Peripheral"
    assert w["makemodel"] is None
    assert w["model"] is None
    assert w["cleared"] is True
    assert res["category_hint"]["subcategory"] == "Laptop"
    assert res["category_hint"]["makemodel"] is None
    assert res["unmatched_hp"]["subcategory"] == "Laptop"
    assert res["unmatched_hp"]["makemodel"] is None
    assert res["unmatched_hp"]["model"] is None
    assert res["unmatched_hp"]["cleared"] is True
    print(f"[{key}] step3 hierarchy resolve: {res['elapsed_ms']} ms")
