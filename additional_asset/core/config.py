"""Environment configuration for Additional Asset (ported from main patterns)."""

from __future__ import annotations

import os


def _bool(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    raw = os.getenv(name, str(default)).strip()
    try:
        return int(raw)
    except ValueError:
        return default


def _float(name: str, default: float) -> float:
    raw = os.getenv(name, str(default)).strip()
    try:
        return float(raw)
    except ValueError:
        return default


# --- Models (both fields kept; AA uses the same Flash Lite id for both) ---
def gemini_model_name() -> str:
    return os.getenv("GEMINI_MODEL_NAME", "gemini-3.5-flash-lite").strip()


def gemini_text_model_name() -> str:
    return os.getenv("GEMINI_TEXT_MODEL_NAME", "gemini-3.5-flash-lite").strip() or gemini_model_name()


def use_gemini() -> bool:
    return _bool("GEMINI_USE", "true")


def gemini_call_timeout_sec() -> float:
    return _float("GEMINI_CALL_TIMEOUT_SEC", 30.0)


def gemini_max_output_tokens() -> int:
    return _int("GEMINI_MAX_OUTPUT_TOKENS", 2000)


def gemini_default_output_tokens() -> int:
    return _int("GEMINI_DEFAULT_OUTPUT_TOKENS", 500)


def max_retries() -> int:
    return _int("GEMINI_MAX_RETRIES", 3)


# --- Images ---
def asset_image_max_edge() -> int:
    return _int("ASSET_IMAGE_MAX_EDGE", 896)


def barcode_image_max_edge() -> int:
    return _int("BARCODE_IMAGE_MAX_EDGE", 768)


def image_jpeg_quality() -> int:
    return _int("IMAGE_JPEG_QUALITY", 80)


def blank_image_gate_enabled() -> bool:
    """Pixel gate. When false, images go straight to blind view."""
    return _bool("BLANK_IMAGE_GATE_ENABLED", "true")


BLANK_IMAGE_DARK_LEVEL = _int("BLANK_IMAGE_DARK_LEVEL", 16)
BLANK_IMAGE_FLAT_TOLERANCE = _int("BLANK_IMAGE_FLAT_TOLERANCE", 8)
BLANK_IMAGE_DARK_FRACTION = _float("BLANK_IMAGE_DARK_FRACTION", 0.85)
BLANK_IMAGE_FLAT_FRACTION = _float("BLANK_IMAGE_FLAT_FRACTION", 0.95)


# --- Transport ---
def accept_multipart() -> bool:
    return _bool("ADDITIONAL_ASSET_ACCEPT_MULTIPART", "true")


def accept_json() -> bool:
    return _bool("ADDITIONAL_ASSET_ACCEPT_JSON", "true")


# --- Logging ---
def log_candidates() -> bool:
    return _bool("ADDITIONAL_ASSET_LOG_CANDIDATES", "true")


def log_level() -> str:
    return os.getenv("LOG_LEVEL", "INFO").strip().upper()


def debug_log_to_file() -> bool:
    """When true, mirror StepLogger lines to debug/<request_id>.jsonl. Off by default."""
    return _bool("DEBUG_LOG_TO_FILE", "false")


def debug_log_dir() -> str:
    return os.getenv("DEBUG_LOG_DIR", "debug").strip() or "debug"


# --- Prompts ---
def prompt_hot_reload() -> bool:
    return _bool("PROMPT_HOT_RELOAD", "false")


def prompt_cache_hoist() -> bool:
    return _bool("PROMPT_CACHE_HOIST", "true")


def phase1_content_route_enabled() -> bool:
    """When true: skip blind-view Gemini calls; Phase 1 does content-based dual-image routing.

    Uses phase1_unified_content_route.md + build_unified_phase1_content_route_prompt().
    When false: legacy path (see blind_view_enabled).
    """
    return _bool("PHASE1_CONTENT_ROUTE_ENABLED", "false")


def blind_view_enabled() -> bool:
    """Legacy path only. When false: skip blind-view Gemini calls; use upload slot order.

    Ignored when PHASE1_CONTENT_ROUTE_ENABLED=true (content-route already skips blind view).
    """
    return _bool("BLIND_VIEW_ENABLED", "true")


# --- Serial number + employee name extraction ---
def separate_field_extraction_enabled() -> bool:
    """Where SuggestedSerialNo / SuggestedUserName are read from the photos.

    False (default): the rules are appended to the Phase 1 prompt (no extra call).
    True: one small extra Gemini call with both photos, run in parallel with the main
    work; the Phase 1 prompt is left exactly as before.
    """
    return _bool("SEPARATE_FIELD_EXTRACTION_ENABLED", "false")


def llm_extraction_msg_enabled() -> bool:
    """Who writes the "please verify" msg for the serial / employee name.

    False (default): fixed sentences written by code; the prompt is unchanged.
    True: Gemini also returns a short extraction_note (max 20 words) that is used as msg.
    Code still decides whether a msg appears at all, and falls back to the fixed
    sentences when the note is unusable. The "could not be read" failure msg stays fixed.
    """
    return _bool("LLM_EXTRACTION_MSG_ENABLED", "false")


def ignore_maker_codes() -> bool:
    """Whether a scanned (zxing) value can be refused as the tag number.

    False (default): the first tag-like scanned value is the tag, whatever it is.
    True: a scanned value that the Phase 1 photo call listed in detected_codes as "serial"
    or "printed_number", and never as "asset_tag", is not used as the tag (a maker's product
    or serial barcode). The next scanned value, or Gemini's own tag reading, is used instead.
    No prompt change and no extra call either way.
    """
    return _bool("IGNORE_MAKER_CODES", "false")


# --- Condition / phase2 ---
def condition_detail_level() -> str:
    return os.getenv("CONDITION_DETAIL_LEVEL", "minimal").strip().lower() or "minimal"


def phase2_image_analysis_max_chars() -> int:
    return _int("PHASE2_IMAGE_ANALYSIS_MAX_CHARS", 350)


# --- Cost recommendation (parallel with Pinecone after Phase 1; default off) ---
def cost_recommendation_enabled() -> bool:
    """When true: text-only cost LLM after Phase 1, overlapped with Pinecone.

    When false (default): no cost call; cost response fields stay null.
    Does not change Phase 1 / tag / Pinecone behaviour.
    """
    return _bool("COST_RECOMMENDATION_ENABLED", "false")


def cost_currency() -> str:
    return (os.getenv("COST_CURRENCY", "INR").strip().upper() or "INR")


def cost_market() -> str:
    return (os.getenv("COST_MARKET", "India").strip() or "India")


def cost_call_max_tokens() -> int:
    """Dedicated cost call budget (validation docs §7.6 uses 1400)."""
    return _int("COST_CALL_MAX_TOKENS", 1400)


# --- Pinecone ---
def include_pinecone_lookup() -> bool:
    return _bool("INCLUDE_PINECONE_LOOKUP", "true")


PINECONE_TOP_K = _int("PINECONE_TOP_K", 10)
PINECONE_ASSET_CLASS_SCOPE_ENABLED = _bool("PINECONE_ASSET_CLASS_SCOPE_ENABLED", "true")
# Legacy env key retained for settings compatibility. CategoryId is optional;
# when absent, Pinecone searches with customerid (+ optional AssetClassId) only.
PINECONE_CATEGORY_SCOPE_ENABLED = _bool("PINECONE_CATEGORY_SCOPE_ENABLED", "true")


def embedding_model_name() -> str:
    return os.getenv("EMBEDDING_MODEL_NAME", "gemini-embedding-001").strip()


def embedding_dimension() -> int:
    return _int("EMBEDDING_DIMENSION", 768)


def pinecone_index_name() -> str:
    return os.getenv("PINECONE_INDEX_NAME", "").strip()


API_LIMITS = {
    "MAX_CALLS_PER_DAY": _int("GEMINI_MAX_CALLS_PER_DAY", 10000),
    "MAX_CALLS_PER_HOUR": _int("GEMINI_MAX_CALLS_PER_HOUR", 1000),
    "MAX_CALLS_PER_MINUTE": _int("GEMINI_MAX_CALLS_PER_MINUTE", 60),
    "MAX_RETRIES": max_retries(),
    "CIRCUIT_BREAKER_THRESHOLD": 8,
    "CIRCUIT_BREAKER_TIMEOUT": 60,
}

MAX_PROMPT_LENGTH = _int("MAX_PROMPT_LENGTH", 200_000)
MAX_JSON_LENGTH = _int("MAX_JSON_LENGTH", 100_000)
