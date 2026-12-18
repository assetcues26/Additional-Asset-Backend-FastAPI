"""DB-safe output sanitizer for live AA / VCR responses."""

from __future__ import annotations

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "packages"))

from additional_asset.utils.db_safe import sanitize_output_text, to_db_safe_text


def test_safe_punctuation_is_kept():
    text = "Photo of another image (a screen or printout), not of the asset itself."
    assert to_db_safe_text(text) == text


def test_apostrophe_and_em_dash_are_removed_or_folded():
    assert to_db_safe_text("Jost's stacker") == "Josts stacker"
    assert to_db_safe_text("only a tag photo — retake") == "only a tag photo - retake"
    assert to_db_safe_text("doesn’t match") == "doesnt match"


def test_percent_semicolon_and_non_ascii():
    assert to_db_safe_text("85%; ok") == "85 percent, ok"
    assert "deg" in to_db_safe_text("105.0°C")
    assert to_db_safe_text("Hindi टैंक") == "Hindi "


def test_nested_payload():
    out = sanitize_output_text(
        {"msg": "It's fine — see note.", "condition": {"summary": "85%"}, "n": 3}
    )
    assert out["msg"] == "Its fine - see note."
    assert out["condition"]["summary"] == "85 percent"
    assert out["n"] == 3
