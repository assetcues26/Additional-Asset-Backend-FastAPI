"""Additional Asset optional TagNumberCheck flag."""

from __future__ import annotations

import pytest

from additional_asset.core.models import (
    AdditionalAssetRequest,
    TAG_OUTPUT_KEYS,
    parse_optional_tag_number_check,
)


def test_parse_optional_tag_number_check_absent_true_false():
    assert parse_optional_tag_number_check([]) is None
    assert parse_optional_tag_number_check([("CustomerId", "1")]) is None
    assert parse_optional_tag_number_check([("TagNumberCheck", True)]) is True
    assert parse_optional_tag_number_check([("tagnumbercheck", "yes")]) is True
    assert parse_optional_tag_number_check([("Tag_Number_Check", "0")]) is False
    assert parse_optional_tag_number_check([("TagNumberCheck", False)]) is False
    with pytest.raises(ValueError, match="tagnumbercheck"):
        parse_optional_tag_number_check([("TagNumberCheck", "maybe")])


def test_run_tag_logic_defaults_on():
    req = AdditionalAssetRequest(
        asset_image_bytes=b"a",
        barcode_image_bytes=b"b",
        customerid=1,
    )
    assert req.tag_number_check is None
    assert req.run_tag_logic is True

    req_on = AdditionalAssetRequest(
        asset_image_bytes=b"a",
        barcode_image_bytes=b"b",
        customerid=1,
        tag_number_check=True,
    )
    assert req_on.run_tag_logic is True

    req_off = AdditionalAssetRequest(
        asset_image_bytes=b"a",
        barcode_image_bytes=b"b",
        customerid=1,
        tag_number_check=False,
    )
    assert req_off.run_tag_logic is False
    assert TAG_OUTPUT_KEYS  # cleared by pipeline when flag is false
