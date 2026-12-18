"""Fold response strings to the ASCII set the consumer database can store.

Live AA / VCR integration bodies are sanitized here to the consumer database's character
allow-list, so apostrophes, dashes and non-ASCII model text never reach it. Same rules as the legacy
asset_validator sanitizer (docs 2.8 / owner allow-list 2026-11-01).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from additional_asset.core import config

# Apostrophe family, dashes, curly quotes, ellipsis, NBSP.
_DB_SAFE_TEXT_MAP = {
    "'": "`",
    "\u2018": "`",
    "\u2019": "`",
    "\u02bc": "`",
    "\u00b4": "`",
    "\u2032": "`",
    "\\": "/",
    "\u201c": '"',
    "\u201d": '"',
    "\u2013": "-",
    "\u2014": "-",
    "\u2026": "...",
    "\u00a0": " ",
}
_DB_SAFE_TEXT_TABLE = str.maketrans(_DB_SAFE_TEXT_MAP)

_ASCII_SYMBOL_MAP = {
    "°": " deg",
    "²": "2",
    "³": "3",
    "¹": "1",
    "½": "1/2",
    "¼": "1/4",
    "¾": "3/4",
    "×": "x",
    "÷": "/",
    "±": "+/-",
    "µ": "u",
    "μ": "u",
    "Ω": "ohm",
    "α": "a",
    "β": "b",
    "Ø": "O",
    "ø": "o",
    "₹": "Rs ",
    "€": "EUR ",
    "£": "GBP ",
    "¥": "JPY ",
    "®": "",
    "™": "",
    "©": "",
    "•": "-",
    "·": ".",
    "″": '"',
}
_ASCII_SYMBOL_TABLE = str.maketrans(_ASCII_SYMBOL_MAP)
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Consumer allow-list (owner, 2026-11-01).
_DISALLOWED_OUTPUT_CHARS_RE = re.compile(r"[^a-zA-Z0-9!#$()*+,\-\.=\?@\[\]\^_{ }~/&|:<>]")
_ALLOWED_CHAR_REPLACEMENTS = {
    "`": "",
    "'": "",
    '"': "",
    ";": ",",
    "%": " percent",
    "\n": " ",
    "\r": " ",
    "\t": " ",
}
_SPACE_RUN_RE = re.compile(r" {2,}")


def to_db_safe_text(value: str) -> str:
    """Fold one string to DB-safe ASCII. Never raises."""
    if not isinstance(value, str):
        value = str(value)
    text = value.translate(_DB_SAFE_TEXT_TABLE)
    if not text.isascii():
        text = text.translate(_ASCII_SYMBOL_TABLE)
        if not text.isascii():
            text = "".join(ch for ch in unicodedata.normalize("NFKD", text) if ch.isascii())
    text = _CONTROL_CHARS_RE.sub(" ", text)
    if config.output_allowed_characters_enabled() and _DISALLOWED_OUTPUT_CHARS_RE.search(text):
        text = _DISALLOWED_OUTPUT_CHARS_RE.sub(
            lambda m: _ALLOWED_CHAR_REPLACEMENTS.get(m.group(0), ""), text
        )
        text = _SPACE_RUN_RE.sub(" ", text)
    return text


_MAX_DEPTH = 20  # response bodies are 2-3 levels deep; deeper nesting is never sanitized (or recursed into)


def sanitize_output_text(value: Any, _depth: int = 0) -> Any:
    """Recursively sanitize every string in a response payload. Keys stay unchanged.

    Nesting deeper than 20 levels is dropped (None) instead of recursing, so no input can raise
    RecursionError here.
    """
    if isinstance(value, str):
        return to_db_safe_text(value)
    if isinstance(value, (dict, list)) and _depth >= _MAX_DEPTH:
        return None
    if isinstance(value, dict):
        return {key: sanitize_output_text(item, _depth + 1) for key, item in value.items()}
    if isinstance(value, list):
        return [sanitize_output_text(item, _depth + 1) for item in value]
    return value
