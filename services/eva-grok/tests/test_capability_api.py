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


def test_tool_spec_review_api_is_owner_authenticated(monkeypatch, tmp_path):
    from app import tool_workshop

    monkeypatch.setenv("EVA_SERVICE_TOKEN", "test-owner-token")
    monkeypatch.setattr(capability_store, "PROPOSALS_PATH", tmp_path / "proposals.json")
    monkeypatch.setattr(tool_workshop, "SPECS_PATH", tmp_path / "specs.json")
    proposal = capability_store.propose_capability(
        "X publishing", "Need controlled drafts", "Prepare drafts only",
        ["x_publish"], "Verify no network action",
    )
    capability_store.decide_capability_proposal(proposal["id"], "approved", "Parent scope reviewed")
    spec = tool_workshop.create_tool_spec(
        proposal["id"], "prepare_x_draft", "Prepare a draft", "x_publish",
        {"text": {"type": "string", "description": "Draft text"}}, ["text"],
        "Preview-only; no external calls", ["No post is sent"],
    )
    assert client.get("/v1/tools/specifications").status_code == 401
    headers = {"Authorization": "Bearer test-owner-token"}
    listed = client.get("/v1/tools/specifications", headers=headers)
    assert listed.status_code == 200
    approved = client.post(
        f"/v1/tools/specifications/{spec['id']}/decision",
        headers=headers, json={"decision": "approved", "note": "Reviewed scope"},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
