"""Image prepare + pixel gate (ported from main image_service patterns)."""

from __future__ import annotations

import base64
import logging
import os
import re
import warnings
from io import BytesIO

from PIL import Image

from additional_asset.core import config

# Decompression-bomb guard (REVIEW.md R-002). Pillow checks width x height when an image is
# OPENED (header only), so with this cap and the warning escalated to an error, every
# Image.open() of an oversized upload in this process fails before a single pixel is decoded.
MAX_IMAGE_PIXELS = config.max_image_pixels()
Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
warnings.simplefilter("error", Image.DecompressionBombWarning)

# Both uploaded photos together. Env may only lower this; it cannot go above 1 MiB.
COMBINED_IMAGE_LIMIT_BYTES = 1024 * 1024


def combined_image_limit_bytes() -> int:
    raw = os.getenv("MAX_COMBINED_IMAGE_BYTES", "").strip()
    if not raw:
        return COMBINED_IMAGE_LIMIT_BYTES
    try:
        asked = int(raw)
    except ValueError:
        return COMBINED_IMAGE_LIMIT_BYTES
    if asked < 1:
        return COMBINED_IMAGE_LIMIT_BYTES
    return min(asked, COMBINED_IMAGE_LIMIT_BYTES)


def require_combined_image_bytes(asset: bytes | None, barcode: bytes | None) -> None:
    """Reject when the two received images together exceed 1 MB."""
    total = len(asset or b"") + len(barcode or b"")
    limit = combined_image_limit_bytes()
    if total > limit:
        raise ValueError(
            f"Combined image input is {total} bytes; the limit is {limit} bytes (1 MB)"
        )


def _too_many_pixels(
    label: str, width: int | None = None, height: int | None = None, error: Exception | None = None
) -> ValueError:
    if width and height:
        size = f" ({width}x{height} = {width * height / 1e6:.0f} MP)"
    else:  # refused by Pillow at open: its message carries the pixel count
        found = re.search(r"\((\d+) pixels\)", str(error or ""))
        size = f" ({int(found.group(1)) / 1e6:.0f} MP)" if found else ""
    return ValueError(f"{label} image is too large{size}; the limit is {MAX_IMAGE_PIXELS / 1e6:.0f} MP")


def measure_frame_coverage(image) -> dict | None:
    try:
        small = image.convert("L")
        small.thumbnail((256, 256), Image.Resampling.BILINEAR)
        hist = small.histogram()
        n = sum(hist)
        if not n:
            return None
        target = n // 2
        cum = 0
        median = 0
        for val, cnt in enumerate(hist):
            cum += cnt
            if cum > target:
                median = val
                break
        dark_lvl = max(0, min(256, int(config.BLANK_IMAGE_DARK_LEVEL)))
        tol = int(config.BLANK_IMAGE_FLAT_TOLERANCE)
        lo = max(0, median - tol)
        hi = min(255, median + tol)
        return {
            "dark": sum(hist[:dark_lvl]) / n,
            "flat": sum(hist[lo : hi + 1]) / n,
            "median": median,
        }
    except Exception:
        return None


def is_frame_unusable(
    image,
    request_id: str = "",
    label: str = "asset",
    cov: dict | None = None,
) -> str | None:
    if not config.blank_image_gate_enabled():
        return None
    if cov is None:
        cov = measure_frame_coverage(image)
    if cov is None:
        return None
    reason = None
    if cov["dark"] >= config.BLANK_IMAGE_DARK_FRACTION:
        reason = f"unlit frame ({cov['dark']:.0%} of pixels black)"
    elif cov["flat"] >= config.BLANK_IMAGE_FLAT_FRACTION:
        reason = f"flat frame ({cov['flat']:.0%} of pixels one tone, median {cov['median']})"
    if reason:
        logging.warning(
            "[%s] Unusable %s image: %s — no asset can be present",
            request_id,
            label,
            reason,
        )
    return reason


def prepare_image_bytes(
    image_bytes: bytes,
    max_edge: int,
    jpeg_quality: int,
    request_id: str = "",
    label: str = "asset",
) -> tuple[bytes, dict]:
    """Validate/resize/JPEG-compress. Returns (jpeg_bytes, meta)."""
    meta: dict = {"label": label, "input_bytes": len(image_bytes)}
    if not image_bytes:
        raise ValueError(f"Empty {label} image")
    if len(image_bytes) > combined_image_limit_bytes():
        raise ValueError(
            f"{label} image exceeds the 1 MB image budget ({len(image_bytes)} bytes)"
        )

    try:
        opened = Image.open(BytesIO(image_bytes))
    except (Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
        raise _too_many_pixels(label, error=exc) from None
    with opened as image:
        orig_w, orig_h = image.width, image.height
        orig_fmt = image.format
        meta["width"] = orig_w
        meta["height"] = orig_h
        meta["format"] = orig_fmt
        if orig_w * orig_h > MAX_IMAGE_PIXELS:
            raise _too_many_pixels(label, orig_w, orig_h)
        # DCT sub-block decode in libjpeg-turbo before rasterizing multi-megapixel JPEGs
        # (keeps >= 2x target edge before LANCZOS downsample for identical sharpness).
        if orig_fmt == "JPEG" and max(orig_w, orig_h) > max_edge * 2:
            try:
                image.draft("RGB", (max_edge * 2, max_edge * 2))
            except Exception:
                pass
        image.load()

        work = image.convert("RGB")
        if work.width > max_edge or work.height > max_edge:
            work.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)

        cov = measure_frame_coverage(work)
        if cov:
            meta["dark"] = round(cov["dark"], 4)
            meta["flat"] = round(cov["flat"], 4)
        meta["unusable"] = is_frame_unusable(work, request_id, label, cov=cov)

        buf = BytesIO()
        # optimize: AA's previous output (profile default on); VCR never used it (off).
        work.save(buf, format="JPEG", quality=jpeg_quality, optimize=config.image_jpeg_optimize())
        out = buf.getvalue()
        meta["output_bytes"] = len(out)
        meta["output_width"] = work.width
        meta["output_height"] = work.height
        return out, meta


def bytes_to_b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")
