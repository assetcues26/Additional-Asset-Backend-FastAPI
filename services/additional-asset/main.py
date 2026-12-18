"""FastAPI entry — Additional Asset generation API.

HTTP shell only. All business logic lives in the shared additional_asset package
(packages/additional_asset, profile "aa").
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# Shared package (REVIEW.md R-011): packages/additional_asset at the repo root. The gateway sets
# PYTHONPATH and ASSET_AI_PROFILE itself; this keeps `uvicorn main:app` from this folder working.
_SHARED_PACKAGES = Path(__file__).resolve().parents[2] / "packages"
if _SHARED_PACKAGES.is_dir() and str(_SHARED_PACKAGES) not in sys.path:
    sys.path.insert(0, str(_SHARED_PACKAGES))
os.environ.setdefault("ASSET_AI_PROFILE", "aa")  # must be set before additional_asset is imported

import asyncio
import base64
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from typing import Any

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from additional_asset.core import config
from additional_asset.core.models import (
    AdditionalAssetRequest,
    parse_optional_tag_number_check,
    to_external_response,
)
from additional_asset.services.image_service import require_combined_image_bytes
from additional_asset.integration import (
    SERVICE_ADDITIONAL,
    echo_input_fields,
    to_integration_response,
)
from additional_asset.services.pipeline import run_additional_asset
from additional_asset.utils.helpers import to_int_or_none
from additional_asset.utils.input_fields import InputFields

load_dotenv()

logging.basicConfig(level=getattr(logging, config.log_level(), logging.INFO))

app = FastAPI(title="additional-asset", version="2.0.0")

# Mirror `func start --cors "*"` so AA_Frontend (file:// or other origin) can call this API.
_cors_origins = [o.strip() for o in os.getenv("CORS_ALLOW_ORIGINS", "*").split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins if _cors_origins != ["*"] else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
async def _size_pipeline_executor() -> None:
    """Size the pool every request's pipeline runs in (REVIEW.md R-013).

    asyncio.to_thread uses the loop's default executor: min(32, cpu+4) threads, i.e. 5-6 concurrent
    pipelines on a 1-2 vCPU plan, with every other request queued silently. The pipeline mostly waits
    on Gemini, so concurrency, not CPU, is what that limit capped. Total concurrency =
    App Service instances x SERVICE_WORKERS x PIPELINE_MAX_WORKERS.
    """
    try:
        workers = max(1, int(float(os.getenv("PIPELINE_MAX_WORKERS", "").strip() or 500)))
    except ValueError:
        workers = 500
    asyncio.get_running_loop().set_default_executor(
        ThreadPoolExecutor(max_workers=workers, thread_name_prefix="pipeline")
    )
    logging.info("pipeline executor: %s threads", workers)


def _error(request: Request, request_id: str, code: str, detail: str, status: int = 400) -> JSONResponse:
    # Every response of this route is the integration body, errors included (same as validation).
    body: dict[str, Any] = to_integration_response(
        SERVICE_ADDITIONAL,
        {"request_id": request_id},
        http_status=status,
        error_code=code,
        error_detail=detail,
    )
    _apply_input_echo(request, body)
    return JSONResponse(
        content=body,
        status_code=status,
        headers={"X-Response-Format": "integration"},
    )


def _apply_input_echo(request: Request, body: dict[str, Any]) -> None:
    items = getattr(request.state, "input_echo", None)
    if items:
        echo_input_fields(body, items)


def _decode_b64_image(value: Any, field: str) -> bytes:
    if value is None:
        raise ValueError(f"Missing required field: {field}")
    if isinstance(value, bytes):
        return value
    text = str(value).strip()
    if "," in text and text.lower().startswith("data:"):
        text = text.split(",", 1)[1]
    try:
        return base64.b64decode(text, validate=False)
    except Exception as exc:
        raise ValueError(f"Invalid base64 for {field}") from exc


async def _parse_multipart(request: Request) -> AdditionalAssetRequest:
    if not config.accept_multipart():
        raise ValueError("Multipart transport is disabled")

    form = await request.form()
    request.state.input_echo = list(form.multi_items())
    fields = InputFields(form.multi_items())  # field names in any case, with or without underscores
    asset_file = fields.get("assetimage")
    barcode_file = fields.get("barcodeimage")
    if asset_file is None:
        raise ValueError("Missing required field: assetimage")
    if barcode_file is None:
        raise ValueError("Missing required field: barcodeimage")

    async def _file_bytes(item: Any) -> bytes:
        if hasattr(item, "read"):
            data = await item.read()
            if isinstance(data, str):
                return data.encode("utf-8")
            return data or b""
        if isinstance(item, (bytes, bytearray)):
            return bytes(item)
        raise ValueError("Expected uploaded file for image field")

    customerid = to_int_or_none(fields.get("customerid"))
    categoryid = to_int_or_none(fields.get("categoryid"))
    assetclassid = to_int_or_none(fields.get("assetclassid"))

    if customerid is None:
        raise ValueError("Missing or invalid required field: customerid")

    asset_image_bytes = await _file_bytes(asset_file)
    barcode_image_bytes = await _file_bytes(barcode_file)
    require_combined_image_bytes(asset_image_bytes, barcode_image_bytes)
    tag_number_check = parse_optional_tag_number_check(form.multi_items())
    return AdditionalAssetRequest(
        asset_image_bytes=asset_image_bytes,
        barcode_image_bytes=barcode_image_bytes,
        customerid=customerid,
        categoryid=categoryid,
        assetclassid=assetclassid,
        source="multipart",
        tag_number_check=tag_number_check,
    )


async def _parse_json(request: Request) -> AdditionalAssetRequest:
    if not config.accept_json():
        raise ValueError("JSON transport is disabled")
    try:
        body = await request.json()
    except Exception as exc:
        raise ValueError(f"Invalid JSON body: {exc}") from exc
    if not isinstance(body, dict):
        raise ValueError("JSON body must be an object")
    # Same shallow key-count guard as the validation route, before the echo is recorded.
    if len(body) > 64:
        raise ValueError("JSON body has too many fields")
    request.state.input_echo = list(body.items())

    fields = InputFields(body.items())  # field names in any case, with or without underscores

    def pick(*keys: str) -> Any:
        return fields.get(*keys)

    customerid = to_int_or_none(pick("customerid", "CustomerId"))
    categoryid = to_int_or_none(pick("categoryid", "CategoryId"))
    assetclassid = to_int_or_none(pick("assetclassid", "AssetClassId"))

    if customerid is None:
        raise ValueError("Missing or invalid required field: customerid")

    asset_image_bytes = _decode_b64_image(pick("assetimage", "AssetImage"), "assetimage")
    barcode_image_bytes = _decode_b64_image(pick("barcodeimage", "BarcodeImage"), "barcodeimage")
    require_combined_image_bytes(asset_image_bytes, barcode_image_bytes)
    tag_number_check = parse_optional_tag_number_check(body.items())
    return AdditionalAssetRequest(
        asset_image_bytes=asset_image_bytes,
        barcode_image_bytes=barcode_image_bytes,
        customerid=customerid,
        categoryid=categoryid,
        assetclassid=assetclassid,
        source="json",
        tag_number_check=tag_number_check,
    )


async def _parse_request(request: Request) -> AdditionalAssetRequest:
    content_type = (request.headers.get("content-type") or "").lower()

    if "multipart/form-data" in content_type:
        return await _parse_multipart(request)
    if "application/json" in content_type:
        return await _parse_json(request)

    # Fallback: try JSON then multipart (same as Azure function_app.py)
    try:
        return await _parse_json(request)
    except Exception:
        return await _parse_multipart(request)


@app.post("/api/additional_asset")
async def additional_asset(request: Request) -> JSONResponse:
    request_id = str(uuid.uuid4())
    try:
        parsed = await _parse_request(request)
    except ValueError as exc:
        return _error(request, request_id, "PAYLOAD_VALIDATION_FAILED", str(exc), 400)
    except Exception:
        # The full error goes to the log only; the caller gets a fixed sentence (same as validation).
        logging.exception("[%s] parse failed", request_id)
        return _error(request, request_id, "PAYLOAD_VALIDATION_FAILED", "Unable to parse request", 400)

    try:
        # Pipeline is sync (ThreadPoolExecutor inside); run in thread to avoid blocking the event loop.
        result = await asyncio.to_thread(run_additional_asset, parsed, request_id)
        # Soft failures still return 200 with field-level nulls when phase1 worked;
        # only hard preprocess / phase1 total failure uses 502 via error set early.
        if result.get("error") and str(result["error"]).startswith("IMAGE_"):
            status = 400
        elif result.get("error") and str(result["error"]).startswith("PHASE1_"):
            status = 502
        else:
            status = 200
        # The PascalCase body is only the mapping's input: every response is the integration body.
        # A ResponseFormat field, X-Response-Format header or response_format query is accepted and ignored.
        body = to_integration_response(SERVICE_ADDITIONAL, to_external_response(result), http_status=status)
        _apply_input_echo(request, body)
        return JSONResponse(
            content=body,
            status_code=status,
            headers={"X-Response-Format": "integration"},
        )
    except Exception:
        # The full error goes to the log only; the caller gets a fixed sentence (same as validation).
        logging.exception("[%s] unhandled", request_id)
        return _error(request, request_id, "INTERNAL_SERVER_ERROR", "Internal server error", 500)


@app.get("/api/health")
async def health() -> JSONResponse:
    body = {
        "status": "healthy",
        "service": "additional-asset",
        "llm_provider": config.llm_provider(),
        "model_active": config.llm_model_name(),
        "text_model": config.llm_text_model_name(),
        "embedding_model": config.embedding_model_name(),  # Gemini, whatever the provider
        "pinecone_lookup": config.include_pinecone_lookup(),
        "cost_recommendation": config.cost_recommendation_enabled(),
        "cost_currency": config.cost_currency(),
        "cost_market": config.cost_market(),
        "pixel_gate": config.blank_image_gate_enabled(),
        "phase1_content_route": config.phase1_content_route_enabled(),
        "blind_view": config.blind_view_enabled(),
        "accept_multipart": config.accept_multipart(),
        "accept_json": config.accept_json(),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    return JSONResponse(content=body, status_code=200)
