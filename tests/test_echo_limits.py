"""The input echo is bounded: plain values only, at most 64 fields and 16,000 characters, never NaN.

Before: every non-photo input (lists and objects of any size included) was copied into the reply, and on the
validation route even before the 64-field guard, so one request could inflate a reply to megabytes and stall
the server; a NaN in any field made the reply unrenderable (a bare 500 after the paid calls had run); deep
nesting could raise RecursionError in the database-safe text step.
"""

from __future__ import annotations

import json
import math
import textwrap

from additional_asset.integration import (
    ECHO_MAX_FIELDS,
    ECHO_MAX_TOTAL_CHARS,
    ECHO_MAX_VALUE_CHARS,
    echo_input_fields,
)
from additional_asset.utils.db_safe import sanitize_output_text
from tests.test_vcr_check_flags import _e2e
from tests.test_llm_providers import run


def test_only_plain_values_are_echoed():
    items = [
        ("AssetName", "Office chair"), ("CustomerId", 1001), ("Cost", 85.5), ("Flag", True), ("Empty", None),
        ("Extra", [1, 2, 3]), ("Nested", {"a": {"b": 1}}), ("NotANumber", float("nan")), ("Inf", float("inf")),
        ("Huge", 10 ** 40), ("Long", "x" * (ECHO_MAX_VALUE_CHARS + 1)), ("AssetImage", "base64..."),
        ("K" * 65, "too long a key"),
    ]
    body = echo_input_fields({}, items)
    assert body == {"assetname": "Office chair", "customerid": 1001, "cost": 85.5, "flag": True, "empty": None}
    json.dumps(body, allow_nan=False)  # always renderable


def test_fields_and_total_size_are_capped():
    many = [(f"Field{i}", "v") for i in range(200)]
    assert len(echo_input_fields({}, many)) == ECHO_MAX_FIELDS
    big = [(f"Text{i}", "y" * 3000) for i in range(20)]
    body = echo_input_fields({}, big)
    assert sum(len(k) + len(v) for k, v in body.items()) <= ECHO_MAX_TOTAL_CHARS and len(body) == 5


def test_a_field_the_service_filled_is_not_overwritten():
    body = echo_input_fields({"assetname": "from the service"}, [("AssetName", "from the caller")])
    assert body["assetname"] == "from the service"


def test_deep_nesting_cannot_raise_in_the_text_step():
    deep: object = "leaf"
    for _ in range(5000):
        deep = [deep]
    out = sanitize_output_text({"x": deep})  # no RecursionError
    depth = 0
    node = out["x"]
    while isinstance(node, list):
        node, depth = node[0], depth + 1
    assert node is None and depth < 25
    shallow = sanitize_output_text({"a": ["plain text", 5, None]})
    assert shallow == {"a": ["plain text", 5, None]}  # normal bodies are untouched by the depth guard


def test_validation_route_bounds_the_echo_and_survives_nan():
    res = _e2e("""
        import math
        too_many = {f"Extra{i}": "v" for i in range(70)}
        r1 = client.post("/api/validation_catalogue", json={"TaggingAI": False, "CustomerId": 7, **too_many})
        nan_body = '{"TaggingAI": false, "CustomerId": 7, "AssetName": "Chair", "Extra": NaN, "List": [1, 2]}'
        r2 = client.post("/api/validation_catalogue", content=nan_body, headers={"content-type": "application/json"})
        print(json.dumps({"r1": [r1.status_code, len(r1.content), r1.json().get("error")],
                          "r2": [r2.status_code, r2.headers.get("content-type"), r2.json().get("assetname"),
                                 "extra" in r2.json(), "list" in r2.json()]}))
    """)
    status, size, error = res["r1"]
    assert status == 400 and size < 5000 and "too many fields" in (error or "")
    assert res["r2"] == [200, "application/json", "Chair", False, False]  # was a bare text 500


def test_additional_asset_route_has_the_same_field_guard():
    res = run("aa", textwrap.dedent("""
        import dotenv
        dotenv.load_dotenv = lambda *a, **k: False  # never load the service's real .env here
        from fastapi.testclient import TestClient
        import main
        client = TestClient(main.app)
        too_many = {f"Extra{i}": "v" for i in range(70)}
        r = client.post("/api/additional_asset", json={"CustomerId": 7, **too_many})
        print(json.dumps([r.status_code, len(r.content), r.json().get("error")]))
    """), {"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "test", "OPENAI_MODEL_NAME": "gpt-test",
           "OPENAI_BASE_URL": "http://127.0.0.1:9/v1", "GEMINI_API_KEY": "test", "PINECONE_API_KEY": "test"})
    status, size, error = res
    assert status == 400 and size < 5000 and "too many fields" in (error or "")
