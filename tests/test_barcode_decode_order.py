"""The barcode reader reads the tag photo first and never skips it.

cd84f8e read the asset photo first under one shared 2.2 s budget and skipped the tag photo once the budget was
spent, so on a busy server the tag photo (where the barcode is) could go unread and the tag fell back to the AI's
reading. Now, as before cd84f8e: the tag photo first with the whole budget, the asset photo only as a backup when
the tag photo gave nothing; a one-photo request reads whichever photo was sent. Offline (fakes, no network).
"""

from __future__ import annotations

from tests.test_vcr_check_flags import _e2e


def test_tag_photo_first_asset_photo_only_as_backup():
    res = _e2e("""
        from validation_catalogue.services import generation as gen
        calls = []
        mode = {"tag_hit": True}
        def fake_decode(raw, **kw):
            calls.append(kw.get("label"))
            if mode["tag_hit"] and kw.get("label") == "barcode":
                return [{"text": "1000098765", "value": "1000098765", "format": "CODE_128", "image": "barcode"}]
            return []
        gen.decode_codes_from_image = fake_decode
        out = {}
        send((1, 1, 1, 1, 1, 1)); out["two_photos_tag_found"] = list(calls); calls.clear()
        mode["tag_hit"] = False
        send((1, 1, 1, 1, 1, 1)); out["two_photos_tag_photo_empty"] = list(calls); calls.clear()
        send((1, 1, 1, 1, 1, 1), BarcodeImage=None); out["asset_photo_only"] = list(calls); calls.clear()
        send((1, 1, 1, 1, 1, 1), AssetImage=None); out["tag_photo_only"] = list(calls); calls.clear()
        print(json.dumps(out))
    """)
    assert res["two_photos_tag_found"] == ["barcode"]  # the asset photo is not read at all
    assert res["two_photos_tag_photo_empty"] == ["barcode", "asset_slot_backup"]
    assert res["asset_photo_only"] == ["asset_slot_backup"]
    assert res["tag_photo_only"] == ["barcode"]
