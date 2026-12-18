"""Company tags that mix letters and digits are read like any other tag.

3fad9e2 treated every letters+digits value (6-30 characters) as a maker serial, so a tag such as 'AT-0001' lost
its barcode decode, and with no 'asset_tag'-typed code from Phase 1 no tag was returned at all. Users do not type
the tag: reading it for them is the point, so that left them with nothing. A value is now treated as a serial
only on evidence from Phase 1 (a code it typed 'serial', or a different code it typed 'asset_tag'); the serial
protections pinned in test_serial_tag_merge_fixes.py still hold. Runs in each service's environment (the
shared package on the path), offline.
"""

from __future__ import annotations

import pytest

from gateway.services import SERVICES
from tests.test_service_fixes import run_in

CASES = """
import json
from additional_asset.services.tag_merge import merge_tag_fields

def dec(value, **kw):
    entry = {"value": value, "text": value, "format": kw.get("fmt", "CODE_128"), "image": "barcode"}
    if "type" in kw:
        entry["type"] = kw["type"]
    return entry

def run(phase1, decoded):
    out = merge_tag_fields(dict(phase1), decoded)
    return [out["decodedtagnumber"], out["detectedtagnumber"], out["tagnumbersource"]]

print(json.dumps({
    "alnum_decoded_and_read": run({"detectedtagnumber": "AT-0001", "detected_codes": []}, [dec("AT-0001")]),
    "alnum_typed_barcode": run({"detectedtagnumber": "AT-0001", "detected_codes": [{"type": "barcode", "text": "AT-0001"}]},
                               [dec("AT-0001")]),
    "alnum_no_codes_listed": run({"detectedtagnumber": "FA2024001"}, [dec("FA2024001")]),
    "alnum_typed_asset_tag": run({"detectedtagnumber": "FA2024001", "detected_codes": [{"type": "asset_tag", "text": "FA2024001"}]},
                                 [dec("FA2024001")]),
    "alnum_read_only": run({"detectedtagnumber": "ABC-12345", "detected_codes": []}, []),
    "digit_tag": run({"detectedtagnumber": "1000098765", "detected_codes": []}, [dec("1000098765")]),
    "serial_typed_only_decode": run({"detectedtagnumber": "5CD2345XYZ", "detected_codes": [{"type": "serial", "value": "5CD2345XYZ"}]},
                                    [dec("5CD2345XYZ", fmt="DATA_MATRIX")]),
    "stray_serial_barcode_vs_named_tag": run(
        {"detectedtagnumber": "FA2024001", "detected_codes": [{"type": "asset_tag", "text": "FA2024001"}]}, [dec("5CD1234XYZ")]),
    "both_barcodes_named_tag_wins": run(
        {"detectedtagnumber": "FA2024001", "detected_codes": [{"type": "asset_tag", "text": "FA2024001"}]},
        [dec("5CD1234XYZ"), dec("FA2024001")]),
    "model_types_the_tag_serial": run({"detectedtagnumber": "AT-0001", "detected_codes": [{"type": "serial", "text": "AT-0001"}]},
                                      [dec("AT-0001")]),
}))
"""


@pytest.mark.parametrize("key", [s.key for s in SERVICES])
def test_letters_and_digits_tags_are_kept(key):
    res = run_in(key, CASES)
    # The regression: these all came back with no decode, and the first three with no tag at all.
    assert res["alnum_decoded_and_read"] == ["AT-0001", "AT-0001", "decoded"]
    assert res["alnum_typed_barcode"] == ["AT-0001", "AT-0001", "decoded"]
    assert res["alnum_no_codes_listed"] == ["FA2024001", "FA2024001", "decoded"]
    assert res["alnum_typed_asset_tag"] == ["FA2024001", "FA2024001", "decoded"]
    assert res["alnum_read_only"] == [None, "ABC-12345", "vision"]
    assert res["digit_tag"] == ["1000098765", "1000098765", "decoded"]  # unchanged


@pytest.mark.parametrize("key", [s.key for s in SERVICES])
def test_serials_are_still_never_the_tag(key):
    res = run_in(key, CASES)
    # Phase 1 typed it 'serial': never the tag, decoded or read.
    assert res["serial_typed_only_decode"] == [None, None, "NA"]
    # A maker-serial barcode does not override the different code Phase 1 typed 'asset_tag'.
    assert res["stray_serial_barcode_vs_named_tag"] == [None, "FA2024001", "vision"]
    assert res["both_barcodes_named_tag_wins"] == ["FA2024001", "FA2024001", "decoded"]
    # Phase 1's own typing is trusted: a tag it labels 'serial' stays out (same rule as above).
    assert res["model_types_the_tag_serial"] == [None, None, "NA"]
