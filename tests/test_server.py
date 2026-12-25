import json
from fastapi.testclient import TestClient

import server
from config import CONFIG


def test_spa_routes_and_api(tmp_path, monkeypatch):
    monkeypatch.setattr(CONFIG, "output_dir", tmp_path)
    cp = {
        "leads": {
            "https://accountingnearyou.com/firms/acme": {
                "lead_id": "L-TEST01",
                "company_name": "Acme CPA LLP",
                "city": "Austin",
                "state": "TX",
                "emails": "hello@acmecpa.com",
                "phones": "+1 512-555-0101",
                "website": "https://acmecpa.com",
                "directory_profile_url": "https://accountingnearyou.com/firms/acme",
                "completeness": 83,
                "collection_status": "Complete",
            }
        },
        "errors": [],
        "counters": {"listings_discovered": 1},
    }
    (tmp_path / "checkpoint.json").write_text(json.dumps(cp), encoding="utf-8")

    client = TestClient(server.app)

    assert client.get("/api/health").json() == {"status": "ok"}

    ov = client.get("/api/overview").json()
    assert ov["kpis"]["total_leads"] == 1
    assert ov["kpis"]["complete_leads"] == 1

    leads = client.get("/api/leads?q=Acme&state=TX").json()
    assert leads["total"] == 1
    assert leads["items"][0]["lead_id"] == "L-TEST01"

    detail = client.get("/api/leads/L-TEST01").json()
    assert detail["company_name"] == "Acme CPA LLP"

    assert client.get("/api/leads/NONEXISTENT").status_code == 404
    assert client.get("/api/exports/download/..%2Fsecret.xlsx").status_code in (400, 404)

    for route in ("/", "/runs", "/leads", "/leads/L-TEST01", "/exports", "/errors"):
        res = client.get(route)
        assert res.status_code == 200
        assert "Cypraon LeadGen" in res.text
