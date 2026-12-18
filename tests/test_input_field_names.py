"""Request field names work in any letter case, with or without underscores, on both routes.

The integration guide promised it ("CustomerId, customerid and customer_id are the same input") but the parsers
read only two exact spellings: customer_id was a 400 and a lowercase acquisitioncost was silently ignored (yet
echoed back as if it had been accepted). Offline.
"""

from __future__ import annotations

import textwrap

from additional_asset.utils.input_fields import InputFields
from tests.test_llm_providers import run
from tests.test_vcr_check_flags import _e2e


def test_any_case_and_underscores_name_the_same_field():
    for key in ("CustomerId", "customerid", "CUSTOMERID", "customer_id", "Customer_Id"):
        assert InputFields([(key, 7)]).get("customerid") == 7, key
    later = InputFields([("customerid", 1), ("CustomerId", 2)])
    assert later.get("customerid") == 2  # the later spelling wins, as in the reference
    aliases = InputFields([("AcquisitionCost", 4500)])
    assert aliases.get("cost", "acquisitioncost") == 4500
    blank = InputFields([("TagNumber", "  "), ("Barcode", "AT-0001")])
    assert blank.get("tagnumber", "barcode") == "AT-0001"  # blank counts as not sent
    assert InputFields([("x", None)]).get("x") is None


def test_validation_route_reads_any_spelling():
    res = _e2e("""
        j = client.post("/api/validation_catalogue", json={
            "TaggingAI": False, "customer_id": 7, "acquisitioncost": 4500, "ACQUISITIONDATE": "2024-03-15",
            "assetname": "Office chair", "Tag_Number": "TAG-1"})
        m = client.post("/api/validation_catalogue", data={
            "TaggingAI": "false", "Customer_Id": "7", "acquisition_cost": "4500", "asset_name": "Office chair"})
        pick = lambda r: [r.status_code, r.json().get("customerid"), r.json().get("cost"),
                          r.json().get("acquisitiondate"), r.json().get("assetname")]
        print(json.dumps({"json": pick(j), "multipart": pick(m)}))
    """)
    assert res["json"] == [200, 7, 4500.0, "2024-03-15", "Office chair"]
    assert res["multipart"][:3] == [200, 7, 4500.0] and res["multipart"][4] == "Office chair"


def test_additional_asset_route_reads_customer_id():
    res = run("aa", textwrap.dedent("""
        import dotenv
        dotenv.load_dotenv = lambda *a, **k: False  # never load the service's real .env here
        from fastapi.testclient import TestClient
        import main
        client = TestClient(main.app)
        r = client.post("/api/additional_asset", json={"customer_id": 7})
        print(json.dumps([r.status_code, r.json().get("error")]))
    """), {"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "test", "OPENAI_MODEL_NAME": "gpt-test",
           "OPENAI_BASE_URL": "http://127.0.0.1:9/v1", "GEMINI_API_KEY": "test", "PINECONE_API_KEY": "test"})
    status, error = res
    assert status == 400 and "customerid" not in (error or "").lower()  # it got past the id: the photos are next
