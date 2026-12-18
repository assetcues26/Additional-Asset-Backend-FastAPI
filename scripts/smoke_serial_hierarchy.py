"""Smoke 10-15 assets on AA + VCR for serial/tag/hierarchy fixes.

COSTS MONEY: every case calls the real models (about 5 LLM calls, 1 embedding and 1 Pinecone query per
request), so nothing is sent without --yes-paid. Runs against a local gateway unless --allow-remote.

Usage (gateway on :8000, or services direct):
  python scripts/smoke_serial_hierarchy.py --base http://127.0.0.1:8000 --limit 12 --yes-paid
  [--images-aa <folder>] [--images-vcr <folder>]

Reads the integration response keys (finaltagnumber, suggested_serial_no, categoryname, ...). Results go to
debug/smoke_serial_hierarchy/ (git-ignored; they can hold names read from the photos).
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

REPO = Path(__file__).resolve().parents[1]
# Photo folders: --images-aa / --images-vcr, or SMOKE_IMAGES_AA / SMOKE_IMAGES_VCR.
IMG_AA = Path(os.environ.get("SMOKE_IMAGES_AA", "test-images/aa"))
IMG_V = Path(os.environ.get("SMOKE_IMAGES_VCR", "test-images/vcr"))

# Bench pairs (Test Images AA) + Victus/Dell from Validation-testcase.
CASES = [
    {
        "id": "asus_laptop",
        "dir": "aa",
        "asset": "Asset (2).jpg",
        "barcode": "Barcode 1.jpeg",
        "name": "ASUS Vivobook S laptop",
        "tag": "10009991",
    },
    {
        "id": "hp_printer",
        "dir": "aa",
        "asset": "HP Printer.jpeg",
        "barcode": "Barcode 5.jpeg",
        "name": "HP Printer",
    },
    {
        "id": "micromax_ac",
        "dir": "aa",
        "asset": "Micromax AC.jpeg",
        "barcode": "barcode (2).jpeg",
        "name": "Micromax AC",
    },
    {
        "id": "media2_laptop",
        "dir": "aa",
        "asset": "Media (2).jpeg",
        "barcode": "Barcode.png",
        "name": "Laptop",
    },
    {
        "id": "media3_laptop",
        "dir": "aa",
        "asset": "Media (3).jpeg",
        "barcode": "barcode_image 4.png",
        "name": "Laptop",
    },
    {
        "id": "media4_macbook",
        "dir": "aa",
        "asset": "Media (4).jpeg",
        "barcode": "Barcode.png",
        "name": "Apple MacBook",
    },
    {
        "id": "image1_laptop",
        "dir": "aa",
        "asset": "image (1).jpeg",
        "barcode": "Barcode 5.jpeg",
        "name": "Office laptop",
    },
    {
        "id": "image8_ac",
        "dir": "aa",
        "asset": "image (8).jpeg",
        "barcode": "barcode (2).jpeg",
        "name": "Air Conditioner",
        "tag": "1000099992",
    },
    {
        "id": "image0_victus_aa_set",
        "dir": "aa",
        "asset": "image.jpeg",
        "barcode": "Barcode 1.jpeg",
        "name": "HP Victus Laptop",
        "tag": "10009993",
    },
    {
        "id": "expanded4_laptop",
        "dir": "aa",
        "asset": "Expanded payload image (4).jpeg",
        "barcode": "Expanded payload image (5).jpeg",
        "name": "Laptop",
    },
    {
        "id": "hp_victus_validation",
        "dir": "v",
        "asset": "HP Victus Gaming Laptop.jpeg",
        "barcode": "hp victus-barcode.jpeg",
        "name": "HP Victus Gaming Laptop",
    },
    {
        "id": "dell_laptop_validation",
        "dir": "v",
        "asset": "dell laptop.jpeg",
        "barcode": "dell laptop-barcode.jpeg",
        "name": "Dell Laptop",
    },
    {
        "id": "hitachi_ac",
        "dir": "v",
        "asset": "Hitachi DC Inverter AC Outdoor Unit.jpg",
        "barcode": "Hitachi DC Inverter AC Outdoor Unit -Barcode.jpg",
        "name": "Hitachi DC Inverter AC",
    },
    {
        "id": "beetel_phone",
        "dir": "v",
        "asset": "Beetel telephone.jpg",
        "barcode": "Beetel telephone -Barcode.jpg",
        "name": "Beetel telephone",
    },
    {
        "id": "office_desk",
        "dir": "v",
        "asset": "office desk.jpg",
        "barcode": "office desk -Barcode.jpg",
        "name": "Office desk",
    },
]


def _root(case: dict) -> Path:
    return IMG_AA if case["dir"] == "aa" else IMG_V


def _pick(limit: int) -> list[dict]:
    ready = []
    for case in CASES:
        root = _root(case)
        if (root / case["asset"]).is_file() and (root / case["barcode"]).is_file():
            ready.append(case)
        if len(ready) >= limit:
            break
    return ready


def _extract(body: dict, service: str) -> dict:
    """Normalize AA/VCR integration vs internal keys."""
    # Prefer PascalCase integration fields; fall back to internal.
    def g(*keys):
        for k in keys:
            if k in body and body[k] not in (None, "", "N/A"):
                return body[k]
        for k in keys:
            if k in body:
                return body[k]
        return None

    return {
        "detected": g("DetectedAsset", "detectedAsset", "detected_asset"),
        "serial": g("SuggestedSerialNo", "suggested_serial_no"),
        "user_name": g("SuggestedUserName", "suggested_user_name"),
        # The integration body returns the tag read for the user as finaltagnumber / finaltagsource.
        "tag": g("finaltagnumber", "DetectedTagNumber", "detectedtagnumber"),
        "decoded_tag": g("finaltagnumber") if body.get("finaltagsource") == "decoded" else g("DecodedTagNumber", "decodedtagnumber"),
        "tag_source": g("finaltagsource", "TagNumberSource", "tagnumbersource"),
        "asset_class": g("AssetClassName", "assetclassname"),
        "category": g("CategoryName", "categoryname", "RecommendedCategory", "recommendedcategory"),
        "subcategory": g(
            "SubCategoryName",
            "subcategoryname",
            "RecommendedSubCategory",
            "recommendedsubcategory",
        ),
        "make": g("MakeModel", "makemodel", "RecommendedMakeModel", "recommendedmakemodel"),
        "model": g("Model", "model", "RecommendedModel", "recommendedmodel"),
        "extraction_msg": g("msg", "extraction_msg", "Msg"),
        "timings_ms": body.get("timings_ms") or body.get("TimingsMs") or {},
        "error": body.get("error") or body.get("detail") or body.get("Error"),
    }


def _run(client: httpx.Client, base: str, path: str, case: dict, service: str) -> dict:
    root = _root(case)
    asset_path = root / case["asset"]
    barcode_path = root / case["barcode"]
    data = {"customerid": "1063"}
    if case.get("name") and service == "vcr":
        data["assetname"] = case["name"]
        data["description"] = case["name"]
    if case.get("tag") and service == "vcr":
        data["tagnumber"] = case["tag"]

    files = {
        "assetimage": (asset_path.name, asset_path.read_bytes(), "application/octet-stream"),
        "barcodeimage": (barcode_path.name, barcode_path.read_bytes(), "application/octet-stream"),
    }
    t0 = time.perf_counter()
    try:
        resp = client.post(f"{base}{path}", data=data, files=files)
        wall_ms = round((time.perf_counter() - t0) * 1000, 2)
        try:
            body = resp.json()
        except Exception:
            body = {"raw": resp.text[:400]}
        fields = _extract(body if isinstance(body, dict) else {}, service)
        # Heuristics for the three bugs
        serial = str(fields["serial"] or "")
        tag = str(fields["tag"] or "")
        serial_as_tag = bool(
            serial
            and tag
            and serial.replace(" ", "").upper() == tag.replace(" ", "").upper()
            and any(c.isalpha() for c in serial)
        )
        hierarchy_ok = bool(fields["subcategory"] or fields["category"] or fields["asset_class"])
        return {
            "id": case["id"],
            "service": service,
            "ok": resp.status_code == 200 and not fields["error"],
            "status": resp.status_code,
            "wall_ms": wall_ms,
            **fields,
            "flags": {
                "serial_as_tag": serial_as_tag,
                "hierarchy_present": hierarchy_ok,
                "serial_present": bool(serial),
                "name_present": bool(fields["user_name"]),
            },
            "field_extraction_ms": (fields["timings_ms"] or {}).get("field_extraction"),
            "field_extraction_wait_ms": (fields["timings_ms"] or {}).get("field_extraction_wait"),
            "phase1_ms": (fields["timings_ms"] or {}).get("unified_phase1")
            or (fields["timings_ms"] or {}).get("phase1"),
        }
    except Exception as exc:
        return {
            "id": case["id"],
            "service": service,
            "ok": False,
            "status": 0,
            "wall_ms": round((time.perf_counter() - t0) * 1000, 2),
            "error": str(exc),
            "flags": {},
        }


def _summary(rows: list[dict]) -> dict:
    walls = [r["wall_ms"] for r in rows]
    waits = [r["field_extraction_wait_ms"] for r in rows if r.get("field_extraction_wait_ms") is not None]
    fes = [r["field_extraction_ms"] for r in rows if r.get("field_extraction_ms") is not None]
    return {
        "n": len(rows),
        "ok": sum(1 for r in rows if r.get("ok")),
        "wall_avg_ms": round(statistics.mean(walls), 1) if walls else None,
        "wall_p50_ms": round(statistics.median(walls), 1) if walls else None,
        "wall_max_ms": round(max(walls), 1) if walls else None,
        "serial_present": sum(1 for r in rows if (r.get("flags") or {}).get("serial_present")),
        "name_present": sum(1 for r in rows if (r.get("flags") or {}).get("name_present")),
        "hierarchy_present": sum(1 for r in rows if (r.get("flags") or {}).get("hierarchy_present")),
        "serial_as_tag_bugs": sum(1 for r in rows if (r.get("flags") or {}).get("serial_as_tag")),
        "fe_call_avg_ms": round(statistics.mean(fes), 1) if fes else None,
        "fe_wait_avg_ms": round(statistics.mean(waits), 1) if waits else None,
        "fe_wait_max_ms": round(max(waits), 1) if waits else None,
    }


def main() -> int:
    global IMG_AA, IMG_V
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--limit", type=int, default=12)
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--aa-only", action="store_true")
    ap.add_argument("--vcr-only", action="store_true")
    ap.add_argument("--yes-paid", action="store_true", help="confirm: every request makes paid model calls")
    ap.add_argument("--allow-remote", action="store_true", help="allow a non-local --base (e.g. an Azure app)")
    ap.add_argument("--images-aa", default=str(IMG_AA), help="folder with the AA test photo pairs")
    ap.add_argument("--images-vcr", default=str(IMG_V), help="folder with the validation test photo pairs")
    args = ap.parse_args()
    IMG_AA, IMG_V = Path(args.images_aa), Path(args.images_vcr)

    host = (urlparse(args.base).hostname or "").lower()
    if host not in ("127.0.0.1", "localhost", "::1") and not args.allow_remote:
        print(f"refusing non-local base {args.base!r} without --allow-remote", file=sys.stderr)
        return 2

    cases = _pick(max(1, min(15, args.limit)))
    if not cases:
        print("No image pairs found", file=sys.stderr)
        return 2

    out_dir = REPO / "debug" / "smoke_serial_hierarchy"
    out_dir.mkdir(parents=True, exist_ok=True)

    services = []
    if not args.vcr_only:
        services.append(("aa", "/api/additional_asset"))
    if not args.aa_only:
        services.append(("vcr", "/api/validation_catalogue"))
    n_requests = len(cases) * len(services)
    print(f"{n_requests} requests -> about {n_requests * 5} paid LLM calls, {n_requests} embeddings and "
          f"{n_requests} Pinecone queries against {args.base}", flush=True)
    if not args.yes_paid:
        print("not sent: add --yes-paid to run (every request is billed)", file=sys.stderr)
        return 2

    all_rows: list[dict] = []
    with httpx.Client(timeout=args.timeout) as client:
        try:
            h = client.get(f"{args.base.rstrip('/')}/api/health")
            print("health", h.status_code, h.text[:200], flush=True)
        except Exception as exc:
            print("health failed:", exc, file=sys.stderr)
            return 3

        for svc, path in services:
            print(f"\n=== {svc.upper()} {path} ({len(cases)} cases) ===", flush=True)
            for i, case in enumerate(cases, 1):
                print(f"[{i}/{len(cases)}] {case['id']} ...", flush=True)
                row = _run(client, args.base.rstrip("/"), path, case, svc)
                all_rows.append(row)
                f = row.get("flags") or {}
                print(
                    f"  wall={row.get('wall_ms')}ms ok={row.get('ok')} "
                    f"serial={row.get('serial')!r} name={row.get('user_name')!r} "
                    f"tag={row.get('tag')!r} sub={row.get('subcategory')!r} "
                    f"make={row.get('make')!r} "
                    f"fe_wait={row.get('field_extraction_wait_ms')} "
                    f"flags={f}",
                    flush=True,
                )

    by_svc = {
        svc: _summary([r for r in all_rows if r.get("service") == svc])
        for svc, _ in services
    }
    payload = {"base": args.base, "cases": [c["id"] for c in cases], "summary": by_svc, "rows": all_rows}
    out = out_dir / f"smoke_{int(time.time())}.json"
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print("\n=== SUMMARY ===")
    print(json.dumps(by_svc, indent=2))
    print("wrote", out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
