"""One photo on the validation route: only the checks that need the missing photo fail (the reference policy).

cd84f8e accepted one photo with no policy, so a lone tag close-up or a dark frame could come back with name Y,
cost PASS, a catalogue match and a condition grade (2 of the 39 real requests were one dark photo; production
failed them). What the single photo IS comes from its content (the photo call's full_asset_photo_present and the
tag it read), not from its upload field. Offline: the photo call's answer is set per case on the fakes.
"""

from __future__ import annotations

from tests.test_vcr_check_flags import _e2e

ALL_ON = (1, 1, 1, 1, 1, 1)


def _run(setup: str) -> dict:
    return _e2e(f"""
        base_phase1 = dict(REPLIES["unified_phase1"])
        def phase1(**changes):
            REPLIES["unified_phase1"] = {{**base_phase1, **changes}}
        out = {{}}
{setup}
        print(json.dumps(out))
    """)


def test_a_tag_closeup_alone_fails_the_asset_side():
    res = _run("""
        phase1(full_asset_photo_present=False, detectedAsset="Asset tag sticker", imageAnalysis="A close-up of a tag.",
               detected_codes=[{"type": "asset_tag", "text": "AT-0001"}])
        out["r"] = send(ALL_ON, AssetImage=None)  # only the tag photo
    """.replace("ALL_ON", repr(ALL_ON)))
    body = res["r"]["response"]
    assert res["r"]["status"] == 200
    assert body["namedescriptionmatch"] == "N" and body["namedescriptionmatchpercent"] == 0
    assert body["imageReadability"] == "E" and body["detectedAsset"] is None and body["condition"] is None
    assert body["categoryname"] is None and body["makemodel"] is None
    assert body["cost_check"] == "manual review required"
    assert body["finaltagnumber"] == "AT-0001"  # the tag photo itself was still read
    assert body["msg"].startswith("Asset photo not provided")
    assert "not a valid cost" not in body["msg"]  # no misleading per-check sentences


def test_a_dark_frame_alone_is_an_unusable_asset_photo():
    res = _run("""
        phase1(full_asset_photo_present=False, detectedAsset=None, imageAnalysis="The frame is completely dark.",
               detectedtagnumber=None, detected_codes=[], imageReadability="E")
        out["r"] = send(ALL_ON, BarcodeImage=None)  # only the 'asset' photo, and it shows nothing
    """.replace("ALL_ON", repr(ALL_ON)))
    body = res["r"]["response"]
    assert body["namedescriptionmatch"] == "N" and body["imageReadability"] == "E"
    assert body["cost_check"] == "manual review required" and body["condition"] is None
    assert body["msg"].startswith("Asset is not visible in uploaded image(s).")
    assert "Asset photo not provided" not in body["msg"]


def test_an_asset_photo_without_a_tag_keeps_the_asset_checks():
    res = _run("""
        phase1(full_asset_photo_present=True, detectedtagnumber=None, detected_codes=[], barcodereadability="NA")
        out["r"] = send(ALL_ON, BarcodeImage=None)
    """.replace("ALL_ON", repr(ALL_ON)))
    body = res["r"]["response"]
    assert body["namedescriptionmatch"] == "Y" and body["cost_check"] == "PASS"
    assert body["condition"]["grade"] == "Good" and body["categoryname"] == "IT EQUIPMENT"
    assert body["finaltagnumber"] is None
    assert body["msg"].startswith("Tag/barcode photo not provided")


def test_one_photo_showing_asset_and_tag_passes_unchanged():
    res = _run("""
        phase1(full_asset_photo_present=True, detectedtagnumber="AT-0001",
               detected_codes=[{"type": "asset_tag", "text": "AT-0001"}])
        out["r"] = send(ALL_ON, BarcodeImage=None)
    """.replace("ALL_ON", repr(ALL_ON)))
    body = res["r"]["response"]
    assert body["namedescriptionmatch"] == "Y" and body["cost_check"] == "PASS"
    assert body["finaltagnumber"] == "AT-0001" and body["imageReadability"] != "E"
    assert not body["msg"] or "not provided" not in body["msg"]


def test_two_photos_are_untouched_by_the_policy():
    res = _run("""
        out["r"] = send(ALL_ON)
    """.replace("ALL_ON", repr(ALL_ON)))
    body = res["r"]["response"]
    assert body["namedescriptionmatch"] == "Y" and body["cost_check"] == "PASS" and body["categoryname"] == "IT EQUIPMENT"
    assert not body["msg"] or "not provided" not in body["msg"]
