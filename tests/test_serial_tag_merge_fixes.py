"""Step 1 fixes: serial kept when tag was a misclassified serial; tag_merge demotes maker serials."""

from __future__ import annotations

import json
import time

import pytest

from gateway.services import SERVICES
from tests.test_service_fixes import run_in


@pytest.mark.parametrize("key", [s.key for s in SERVICES])
def test_serial_kept_when_tag_is_misclassified_serial(key):
    res = run_in(
        key,
        """
    import json
    from additional_asset.services.field_extraction import finalize_field_extraction

    reply = {"serial_no": "5CD2345XYZ", "serial_source": "label"}
    phase1 = {
        "detectedtagnumber": "5CD2345XYZ",
        "detected_codes": [
            {"type": "serial", "value": "5CD2345XYZ"},
            {"type": "asset_tag", "value": "10482"},
        ],
    }
    fields, notes = finalize_field_extraction(
        reply, ["5CD2345XYZ"], phase1=phase1
    )
    # Digit client tag still drops serial when the serial equals that tag
    fields2, notes2 = finalize_field_extraction(
        {"serial_no": "10482", "serial_source": "label"},
        ["10482"],
        phase1={"detectedtagnumber": "10482"},
    )
    # Alphanumeric "tag" without serial classification → keep serial
    fields3, notes3 = finalize_field_extraction(
        reply, ["5CD2345XYZ"], phase1={"detectedtagnumber": "5CD2345XYZ"}
    )
    print(json.dumps({
        "kept_serial": fields["suggested_serial_no"],
        "kept_notes": notes,
        "digit_drop": fields2["suggested_serial_no"],
        "digit_notes": notes2,
        "alnum_keep": fields3["suggested_serial_no"],
        "alnum_notes": notes3,
    }))
    """,
    )
    assert res["kept_serial"] == "5CD2345XYZ"
    assert any("classified as serial" in n for n in res["kept_notes"])
    assert res["digit_drop"] is None
    assert any("same as tag" in n for n in res["digit_notes"])
    assert res["alnum_keep"] == "5CD2345XYZ"
    assert any("manufacturer serial" in n for n in res["alnum_notes"])


@pytest.mark.parametrize("key", [s.key for s in SERVICES])
def test_tag_merge_rejects_manufacturer_serial_as_tag(key):
    res = run_in(
        key,
        """
    import json
    from additional_asset.services.tag_merge import merge_tag_fields

    llm = {
        "detectedtagnumber": "5CD2345XYZ",
        "detected_codes": [
            {"type": "serial", "value": "5CD2345XYZ"},
            {"type": "asset_tag", "value": "10482"},
        ],
    }
    decoded = [
        {"text": "5CD2345XYZ", "format": "CODE_128", "image": "barcode"},
        {"text": "10482", "format": "CODE_128", "image": "barcode", "type": "asset_tag"},
    ]
    out = merge_tag_fields(llm, decoded)
    out_serial_only = merge_tag_fields(
        {"detectedtagnumber": "5CD2345XYZ", "detected_codes": [{"type": "serial", "value": "5CD2345XYZ"}]},
        [{"text": "5CD2345XYZ", "format": "DATA_MATRIX"}],
    )
    print(json.dumps({"with_asset_tag": out, "serial_only": out_serial_only}))
    """,
    )
    assert res["with_asset_tag"]["decodedtagnumber"] == "10482"
    assert res["with_asset_tag"]["detectedtagnumber"] == "10482"
    assert res["serial_only"]["detectedtagnumber"] is None
    assert res["serial_only"]["tagnumbersource"] == "NA"


@pytest.mark.parametrize("key", [s.key for s in SERVICES])
def test_step1_finalize_cpu_time_ms(key):
    """Step 1 is CPU-only finalize/merge — should stay well under 5 ms for a small batch."""
    res = run_in(
        key,
        """
    import json, time
    from additional_asset.services.field_extraction import finalize_field_extraction
    from additional_asset.services.tag_merge import merge_tag_fields

    reply = {"serial_no": "5CD2345XYZ", "serial_source": "label", "user_names": ["Ravi Kumar"]}
    phase1 = {
        "detectedtagnumber": "5CD2345XYZ",
        "detected_codes": [{"type": "serial", "value": "5CD2345XYZ"}],
    }
    t0 = time.perf_counter()
    for _ in range(500):
        finalize_field_extraction(reply, ["5CD2345XYZ"], phase1=phase1)
        merge_tag_fields(phase1, [{"text": "5CD2345XYZ"}, {"text": "10482", "type": "asset_tag"}])
    elapsed_ms = (time.perf_counter() - t0) * 1000
    print(json.dumps({"step": 1, "iters": 500, "elapsed_ms": round(elapsed_ms, 3),
                      "per_call_ms": round(elapsed_ms / 500, 4)}))
    """,
    )
    assert res["per_call_ms"] < 5.0
    print(f"[{key}] step1 finalize+merge: {res['per_call_ms']} ms/call ({res['elapsed_ms']} ms / 500)")
