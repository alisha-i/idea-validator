"""Component tests for the HTTP API of M11."""

from fastapi.testclient import TestClient

from src.main import app

from .conftest import WORKED, make_req

client = TestClient(app)


def test_health_and_ready():
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/ready").json()
    assert r["status"] == "ready" and r["engine"] == "m11@v1"


def test_verdict_endpoint_worked_example():
    r = client.post("/verdict", json=make_req(WORKED).model_dump(mode="json"))
    assert r.status_code == 200
    body = r.json()
    assert body["score"] == 70.5
    assert body["verdict"] == "GO"
    assert body["stability"] == "BORDERLINE"
    assert body["sensitivity"]["runs"] == 14


def test_verdict_rejects_missing_dimension():
    payload = make_req(WORKED).model_dump(mode="json")
    payload["scores"] = payload["scores"][:5]
    assert client.post("/verdict", json=payload).status_code == 422


def test_verdict_rejects_score_without_evidence():
    payload = make_req(WORKED).model_dump(mode="json")
    payload["scores"][0]["evidence_ids"] = []
    assert client.post("/verdict", json=payload).status_code == 422


def test_whatif_endpoint():
    r = client.post("/whatif", json=make_req([3] * 6).model_dump(mode="json"))
    assert r.status_code == 200
    assert r.json()[0]["new_verdict"] == "GO"


def test_metrics_exposed():
    client.post("/verdict", json=make_req(WORKED).model_dump(mode="json"))
    assert "verdict_total" in client.get("/metrics").text
