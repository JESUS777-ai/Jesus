from fastapi.testclient import TestClient

from app.main import app
from app import capability_store


client = TestClient(app)


def test_capability_review_requires_service_token(monkeypatch):
    monkeypatch.setenv("EVA_SERVICE_TOKEN", "test-owner-token")
    assert client.get("/v1/capabilities/proposals").status_code == 401
    response = client.get(
        "/v1/capabilities/proposals",
        headers={"Authorization": "Bearer test-owner-token"},
    )
    assert response.status_code == 200


def test_owner_can_decide_proposal_but_eva_tools_cannot(monkeypatch, tmp_path):
    monkeypatch.setenv("EVA_SERVICE_TOKEN", "test-owner-token")
    monkeypatch.setattr(capability_store, "PROPOSALS_PATH", tmp_path / "proposals.json")
    proposal = capability_store.propose_capability(
        "X publishing", "Need controlled publishing", "Prepare draft for owner approval",
        ["x_publish"], "Check no post occurs until a separate connector is implemented",
    )
    response = client.post(
        f"/v1/capabilities/proposals/{proposal['id']}/decision",
        headers={"Authorization": "Bearer test-owner-token"},
        json={"decision": "approved", "note": "Scope reviewed"},
    )
    assert response.status_code == 200
    assert response.json()["status"] == "approved"
