"""Additional asset has one response type: the integration body, whatever the request asks for.

The route runs in a subprocess from the service folder (see test_service_fixes.run_in). The pipeline is
replaced by a fake, so nothing touches Gemini, Pinecone or the network.
"""

from __future__ import annotations

from tests.test_service_fixes import run_in

ROUTE = """
    import base64, json
    from fastapi.testclient import TestClient
    import main

    RESULT = {
        "customerid": 1, "detectedAsset": "Laptop", "detected_description": "Dell laptop",
        "imageAnalysis": "A Dell laptop.", "decodedtagnumber": "AT-1", "tagnumbersource": "decoded",
        "cost_lower_bound": 100, "cost_upper_bound": 200, "predicted_cost": 150,
        "cost_reasoning": "A reason.", "valuation_confidence": 0.9,
        "llm_provider": "gemini", "timings_ms": {"total": 1.0}, "llm_usage": {"llm_calls": 1}, "error": None,
    }
    mode = {"value": "ok"}

    def fake_pipeline(parsed, request_id):
        if mode["value"] == "raise":
            raise RuntimeError("boom")
        if mode["value"] == "phase1":
            return {"request_id": request_id, "error": "PHASE1_FAILED: model overloaded"}
        return {**RESULT, "request_id": request_id}

    main.run_additional_asset = fake_pipeline
    client = TestClient(main.app)
    photo = base64.b64encode(b"not-a-real-photo").decode()
    payload = {"CustomerId": 1, "AssetId": 9, "AssetImage": photo, "BarcodeImage": photo}

    def shot(response):
        return {"status": response.status_code, "format": response.headers.get("x-response-format"),
                "body": response.json()}

    out = {
        "plain": shot(client.post("/api/additional_asset", json=payload)),
        "flagged": shot(client.post("/api/additional_asset", json={**payload, "ResponseFormat": "integration"})),
        "form": shot(client.post(
            "/api/additional_asset", data={"CustomerId": "1", "AssetId": "9"},
            files={"AssetImage": ("a.jpg", b"aa", "image/jpeg"), "BarcodeImage": ("b.jpg", b"bb", "image/jpeg")},
        )),
        "bad_payload": shot(client.post("/api/additional_asset", json={"AssetImage": photo, "BarcodeImage": photo})),
    }
    mode["value"] = "phase1"
    out["phase1"] = shot(client.post("/api/additional_asset", json=payload))
    mode["value"] = "raise"
    out["crash"] = shot(client.post("/api/additional_asset", json=payload))
    print(json.dumps(out))
"""

OLD_BODY_KEYS = ("CustomerId", "AssetName", "ImageAnalysis", "TagNumber", "CostRecommendation", "SuggestedSerialNo")
OLD_ERROR_KEYS = ("detail", "timestamp")
HIDDEN_KEYS = ("imageAnalysis", "tagnumbersource", "predicted_cost", "cost_reasoning", "valuation_confidence",
               "llm_provider", "timings_ms", "llm_usage")


def test_additional_asset_always_returns_the_integration_body():
    res = run_in("aa", ROUTE)

    for name in ("plain", "flagged", "form"):
        got = res[name]
        assert got["status"] == 200 and got["format"] == "integration", name
        body = got["body"]
        assert body["customerid"] == 1 and body["detectedAsset"] == "Laptop", name
        assert body["finaltagnumber"] == "AT-1" and body["finaltagsource"] == "decoded", name
        assert body["cost_lower_bound"] == 100 and body["cost_upper_bound"] == 200, name
        assert body["error"] is None, name
        for key in OLD_BODY_KEYS + HIDDEN_KEYS:
            assert key not in body, f"{name}: {key}"

    # The request's own ResponseFormat no longer picks the body and is never copied back.
    plain, flagged = dict(res["plain"]["body"]), dict(res["flagged"]["body"])
    assert plain.pop("request_id") != flagged.pop("request_id")
    assert plain == flagged and "responseformat" not in flagged
    assert plain["assetid"] == 9 and res["form"]["body"]["assetid"] == "9"  # inputs are copied back


def test_additional_asset_errors_use_the_integration_body_too():
    res = run_in("aa", ROUTE)

    bad = res["bad_payload"]
    assert bad["status"] == 400 and bad["format"] == "integration"
    assert bad["body"]["error"].startswith("PAYLOAD_VALIDATION_FAILED: ")

    phase1 = res["phase1"]
    assert phase1["status"] == 502 and phase1["format"] == "integration"
    assert phase1["body"]["error"] == "PHASE1_FAILED: model overloaded"

    crash = res["crash"]
    assert crash["status"] == 500 and crash["format"] == "integration"
    # A fixed sentence, never the exception's own text ("boom"): that stays in the log.
    assert crash["body"]["error"] == "INTERNAL_SERVER_ERROR: Internal server error"

    for name in ("bad_payload", "phase1", "crash"):
        body = res[name]["body"]
        assert body["request_id"] and body["detectedAsset"] is None and body["finaltagnumber"] is None, name
        for key in OLD_BODY_KEYS + OLD_ERROR_KEYS:
            assert key not in body, f"{name}: {key}"
