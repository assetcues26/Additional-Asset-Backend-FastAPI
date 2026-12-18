"""Three extra AA + VCR smoke cases (Hitachi AC, Beetel phone, office desk) through a running gateway.

COSTS MONEY: 6 requests with real model calls (about 30 LLM calls, 6 embeddings, 6 Pinecone queries), so
nothing is sent without --yes-paid. Runs against a local gateway unless --allow-remote. Reads the integration
response keys. Writes debug/smoke_serial_hierarchy/extra3.json (git-ignored; it can hold names read from photos).

    python scripts/_smoke_extra3.py --yes-paid [--base http://127.0.0.1:8000] [--images <folder>]
"""

import argparse
import os
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import httpx

CASES = [
    ("hitachi_ac", "Hitachi DC Inverter AC Outdoor Unit.jpg", "Hitachi DC Inverter AC Outdoor Unit -Barcode.jpg", "Hitachi DC Inverter AC"),
    ("beetel_phone", "Beetel telephone.jpg", "Beetel telephone -Barcode.jpg", "Beetel telephone"),
    ("office_desk", "office desk.jpg", "office desk -Barcode.jpg", "Office desk"),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--images", default=os.environ.get("SMOKE_IMAGES_VCR", "test-images/vcr"))
    ap.add_argument("--yes-paid", action="store_true", help="confirm: every request makes paid model calls")
    ap.add_argument("--allow-remote", action="store_true", help="allow a non-local --base")
    args = ap.parse_args()
    host = (urlparse(args.base).hostname or "").lower()
    if host not in ("127.0.0.1", "localhost", "::1") and not args.allow_remote:
        print(f"refusing non-local base {args.base!r} without --allow-remote", file=sys.stderr)
        return 2
    print(f"6 requests -> about 30 paid LLM calls, 6 embeddings and 6 Pinecone queries against {args.base}")
    if not args.yes_paid:
        print("not sent: add --yes-paid to run (every request is billed)", file=sys.stderr)
        return 2

    img = Path(args.images)
    rows = []
    with httpx.Client(timeout=180.0) as c:
        for svc, path in (("aa", "/api/additional_asset"), ("vcr", "/api/validation_catalogue")):
            for cid, asset, barcode, name in CASES:
                data = {"customerid": "1063"}
                if svc == "vcr":
                    data["assetname"] = name
                    data["description"] = name
                files = {
                    "assetimage": (asset, (img / asset).read_bytes(), "application/octet-stream"),
                    "barcodeimage": (barcode, (img / barcode).read_bytes(), "application/octet-stream"),
                }
                t0 = time.perf_counter()
                r = c.post(args.base.rstrip("/") + path, data=data, files=files)
                wall = round((time.perf_counter() - t0) * 1000, 1)
                b = r.json() if "json" in r.headers.get("content-type", "") else {"raw": r.text[:300]}
                row = {
                    "id": cid, "service": svc, "status": r.status_code, "wall_ms": wall,
                    "detected": b.get("detectedAsset"),
                    "serial": b.get("suggested_serial_no"),
                    "name": b.get("suggested_user_name"),
                    "tag": b.get("finaltagnumber"),
                    "tag_source": b.get("finaltagsource"),
                    "sub": b.get("subcategoryname"),
                    "make": b.get("makemodel"),
                    "model": b.get("model"),
                    "asset_class": b.get("assetclassname"),
                    "category": b.get("categoryname"),
                    "name_match": b.get("namedescriptionmatch"),
                    "msg": b.get("msg"),
                    "error": b.get("error"),
                }
                rows.append(row)
                print(f"{svc}/{cid}: wall={wall} ok={r.status_code == 200} sub={row['sub']!r} make={row['make']!r} "
                      f"serial={row['serial']!r} tag={row['tag']!r} name_match={row['name_match']!r}", flush=True)

    out = Path("debug/smoke_serial_hierarchy/extra3.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    print("wrote", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
