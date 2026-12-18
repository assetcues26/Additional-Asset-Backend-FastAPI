"""The Phase 1 photo instructions are pinned to the text proven on recorded real requests (REVIEW.md C-3).

Phase 1 decides what the model names the asset; later checks only see its words. The text Cursor wrote
(a96c603: the asset name first and a short description; cd84f8e: rules for one or two photos) was replayed on 39
recorded production requests against the 3fabf12 text and six variants of it: name, tag and cost verdicts were the
same in every run, and blind-graded asset names differed only within grading noise, while this text was the fastest.
At temperature 0 the model writes the same answers for the same text, so any edit here re-rolls the hard cases:
replay recorded real requests with the old and the new text and compare before changing a pin.

A one-photo request gets one more note (one-photo requests only, so two-photo answers do not move). The earlier note
let a lone tag close-up pass as the asset (a company sticker's logo read as a "Solar panel"); the note now says a
sticker close-up is not a view of the asset.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from tests.test_vcr_check_flags import _e2e

MD = Path(__file__).resolve().parent.parent / "packages" / "additional_asset" / "prompts" / "md"
PINNED = {
    # content route: validation default; Additional Asset when PHASE1_CONTENT_ROUTE_ENABLED=true
    "phase1_unified_content_route.md": "8cf94c256ee6446e49ce9a7ac65cf649c70030557972c5a8733e2ee330be69fa",
    # legacy route key list: Additional Asset default; validation when VCR_CONTENT_ROUTE_ENABLED=false
    "output_schema_phase1_unified.md": "fa09b048869d4cc3b65e41d80b9b0aa344c451665f6e3c6b35a73fa826e091a3",
}


@pytest.mark.parametrize("name", sorted(PINNED))
def test_phase1_instructions_are_the_replayed_text(name):
    text = (MD / name).read_text(encoding="utf-8")  # text mode, as the loader reads it: CRLF checkouts hash the same
    assert hashlib.sha256(text.encode("utf-8")).hexdigest() == PINNED[name], (
        f"{name} changed. Replay recorded real requests with the old and the new text and compare the answers "
        "before updating the pin (see this file's docstring)."
    )


def test_two_photos_get_the_replayed_prompt_one_photo_gets_the_tag_closeup_note():
    res = _e2e("""
        def phase1():
            (req,) = [r for r in sent if str(r.get("prompt_cache_key", "")).endswith("unified_phase1")]
            text, images = [], 0
            for _role, content in req["messages"]:
                for part in ([content] if isinstance(content, str) else content):
                    if isinstance(part, str):
                        text.append(part)
                    elif part[0] == "breakpoint":
                        text.append(part[1])
                    elif part[0] == "image":
                        images += 1
            return {"text": "\\n".join(text), "images": images}
        out = {}
        send((1, 1, 1, 1, 1, 1)); out["two"] = phase1()
        send((1, 1, 1, 1, 1, 1), BarcodeImage=None); out["asset_photo_only"] = phase1()
        send((1, 1, 1, 1, 1, 1), AssetImage=None); out["tag_photo_only"] = phase1()
        print(json.dumps(out))
    """)
    two = res["two"]
    assert two["images"] == 2
    assert "TWO PHOTOS WERE SENT" in two["text"] and "ONLY ONE PHOTO WAS SENT" not in two["text"]
    for one in (res["asset_photo_only"], res["tag_photo_only"]):
        assert one["images"] == 1
        assert "ONLY ONE PHOTO WAS SENT" in one["text"]
        assert "is not a view of the asset" in one["text"]
        assert "full_asset_photo_present=false" in one["text"]
