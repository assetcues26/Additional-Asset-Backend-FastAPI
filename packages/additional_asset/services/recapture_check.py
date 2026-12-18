"""Strict photo-of-photo detection for live AA / VCR (Azure env-gated).

Precision-first: fail only on strong named cues at high confidence. Unknown, timeout,
low confidence, or weak cues never fail a record. Enforcement is controlled by
RECAPTURE_DETECTION_ENABLED / RECAPTURE_ENFORCE (default off).
"""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from dataclasses import dataclass
from typing import Any

CUES = frozenset({
    "screen_bezel",
    "device_ui",
    "moire_pixel_grid",
    "screen_glow",
    "print_edge",
    "halftone_dots",
    "glossy_glare",
    "held_in_hand",
    "picture_in_scene",
    "second_timestamp",
})

# One of these alone is enough (still needs min confidence). Otherwise need 2+ cues.
ULTRA_STRONG_CUES = frozenset({
    "screen_bezel",
    "device_ui",
    "held_in_hand",
    "picture_in_scene",
})

RECAPTURE_MESSAGE = (
    "The asset photo appears to be a photo of another image (a screen or printout), not of "
    "the asset itself. Please photograph the physical asset."
)


@dataclass(frozen=True)
class RecaptureFinding:
    recaptured: bool
    cues: tuple[str, ...]
    confidence: float
    reason: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "recaptured": self.recaptured,
            "cues": list(self.cues),
            "confidence": self.confidence,
            "reason": self.reason,
        }


def _parse_confidence(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return min(max(number, 0.0), 1.0)


def _parse_recaptured(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() == "true"


def cues_strong_enough(cues: tuple[str, ...] | list[str]) -> bool:
    """True when cues alone justify a fail (confidence checked separately)."""
    named = [c for c in cues if c in CUES]
    if not named:
        return False
    if any(c in ULTRA_STRONG_CUES for c in named):
        return True
    return len(set(named)) >= 2


def recapture_evidence(
    findings: dict[str, RecaptureFinding] | None,
    *,
    min_confidence: float,
) -> tuple[str, ...] | None:
    """Cues behind a fail verdict, or None when evidence is insufficient.

    Uses the ``asset`` slot when present; otherwise every returned slot. Every slot under
    consideration must be a high-confidence recapture with strong cues. Missing answers
    or weak findings → None (fail-open).
    """
    if not findings:
        return None
    slots = [s for s in findings if s == "asset"] or list(findings.keys())
    if not slots:
        return None
    cues: list[str] = []
    for slot in slots:
        finding = findings.get(slot)
        if (
            finding is None
            or not finding.recaptured
            or not finding.cues
            or finding.confidence < min_confidence
            or not cues_strong_enough(finding.cues)
        ):
            return None
        cues.extend(finding.cues)
    return tuple(dict.fromkeys(cues))


def detect_recapture_strict(
    model: Any,
    slots: dict[str, str | None],
    *,
    request_id: str = "",
) -> dict[str, RecaptureFinding]:
    """Ask per photo whether it is a re-photograph. Failures return {} (unknown → never fail)."""
    from additional_asset.prompts.loader import load_prompt
    from additional_asset.services.gemini_client import call_llm_with_retry

    ordered = [(slot, b64) for slot, b64 in slots.items() if b64]
    if not model or not ordered:
        return {}
    try:
        result = call_llm_with_retry(
            model,
            load_prompt("recapture_strict.md"),
            images=[{"mime_type": "image/jpeg", "data": b64} for _, b64 in ordered],
            max_tokens=400,
            response_mime_type="application/json",
            usage_label="recapture",
        )
    except Exception as exc:
        logging.warning("[%s] Recapture call raised: %s", request_id, exc)
        return {}
    photos = (result or {}).get("photos") if isinstance(result, dict) else None
    if not isinstance(photos, list):
        logging.warning("[%s] Recapture result unusable: %r", request_id, result)
        return {}

    findings: dict[str, RecaptureFinding] = {}
    for entry in photos:
        if not isinstance(entry, dict):
            continue
        try:
            index = int(entry.get("index"))
        except (TypeError, ValueError):
            continue
        if not 1 <= index <= len(ordered):
            continue
        slot = ordered[index - 1][0]
        raw_cues = entry.get("cues") if isinstance(entry.get("cues"), list) else []
        cues = tuple(
            dict.fromkeys(
                str(c).strip().lower()
                for c in raw_cues
                if str(c).strip().lower() in CUES
            )
        )
        findings[slot] = RecaptureFinding(
            recaptured=_parse_recaptured(entry.get("recaptured")),
            cues=cues,
            confidence=_parse_confidence(entry.get("confidence")),
            reason=str(entry.get("reason") or "").strip()[:200],
        )

    for slot, finding in findings.items():
        logging.info(
            "[%s] Recapture %s: recaptured=%s confidence=%.2f cues=%s — %s",
            request_id,
            slot,
            finding.recaptured,
            finding.confidence,
            list(finding.cues),
            finding.reason[:120],
        )
    return findings


def apply_recapture_strict(
    output: dict[str, Any],
    findings: dict[str, RecaptureFinding] | None,
    *,
    enforce: bool,
    min_confidence: float,
    request_id: str = "",
) -> bool:
    """Set imageReadability=E only when enforce and the strict gate passes. Returns True when applied."""
    if not findings:
        return False
    output["_recapture"] = {slot: f.as_dict() for slot, f in findings.items()}
    if output.get("missing_image") == "asset":
        return False
    cues = recapture_evidence(findings, min_confidence=min_confidence)
    if cues is None:
        return False
    if not enforce:
        logging.warning(
            "[%s] Recapture detected (log only, RECAPTURE_ENFORCE=false): "
            "would set imageReadability=E — cues %s",
            request_id,
            list(cues),
        )
        return False
    logging.warning(
        "[%s] Recapture detected: imageReadability=E — cues %s",
        request_id,
        list(cues),
    )
    output["imageReadability"] = "E"
    output["_recaptured"] = list(cues)
    return True


class RecaptureDetection:
    """Run detect_recapture_strict in the background alongside phase1."""

    def __init__(self, model: Any, slots: dict[str, str | None], *, request_id: str = ""):
        from additional_asset.utils.token_usage import bind_request_usage, get_request_usage

        self._request_id = request_id
        self._started = time.time()
        usage = get_request_usage()

        def _run() -> dict[str, RecaptureFinding]:
            bind_request_usage(usage)
            return detect_recapture_strict(model, slots, request_id=request_id)

        self._executor = ThreadPoolExecutor(max_workers=1)
        self._future = self._executor.submit(_run)

    def result(self, timeout: float) -> dict[str, RecaptureFinding]:
        try:
            remaining = max(self._started + timeout - time.time(), 0.0)
            return self._future.result(timeout=remaining)
        except FutureTimeout:
            logging.warning("[%s] Recapture detection timed out", self._request_id)
            return {}
        except Exception as exc:
            logging.warning("[%s] Recapture detection failed: %s", self._request_id, exc)
            return {}
        finally:
            self._executor.shutdown(wait=False)


def start_recapture_if_enabled(
    model: Any,
    *,
    asset_b64: str | None,
    barcode_b64: str | None,
    request_id: str = "",
) -> RecaptureDetection | None:
    """Start background detection when RECAPTURE_DETECTION_ENABLED; else None."""
    from additional_asset.core import config

    if not config.recapture_detection_enabled() or not model:
        return None
    slots: dict[str, str | None] = {}
    if asset_b64:
        slots["asset"] = asset_b64
    if barcode_b64:
        slots["barcode"] = barcode_b64
    if not slots:
        return None
    return RecaptureDetection(model, slots, request_id=request_id)


def join_and_apply_recapture(
    output: dict[str, Any],
    job: RecaptureDetection | None,
    *,
    request_id: str = "",
) -> bool:
    """Join the background job (if any) and apply policy using current env settings."""
    from additional_asset.core import config

    if job is None:
        return False
    findings = job.result(config.recapture_timeout_sec())
    return apply_recapture_strict(
        output,
        findings,
        enforce=config.recapture_enforce(),
        min_confidence=config.recapture_min_confidence(),
        request_id=request_id,
    )
