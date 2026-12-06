import json

from fastapi.testclient import TestClient

from app import main
from app import messages as messages_module


def test_route_saves_grok_response_only_when_requested(tmp_path, monkeypatch):
    path = tmp_path / "messages.json"
    monkeypatch.setattr(messages_module, "MESSAGES_PATH", path)
    monkeypatch.setenv("EVA_SERVICE_TOKEN", "test-token")
    monkeypatch.setattr(main, "route_query", lambda *args: {"specialist": "test"})
    monkeypatch.setattr(main, "generate_with_grok", lambda *args: {
        "model": "test-model", "answer": "Eva wrote this response."
    })

    client = TestClient(main.app)
    response = client.post(
        "/v1/route",
        headers={"Authorization": "Bearer test-token"},
        json={"query": "Write a short message", "save_to_feed": True},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["stored_message"]["generated_by"] == "eva"
    assert payload["stored_message"]["body"] == "Eva wrote this response."
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert len(stored) == 1
    assert stored[0]["id"] == payload["stored_message"]["id"]


def test_route_does_not_save_by_default(tmp_path, monkeypatch):
    path = tmp_path / "messages.json"
    monkeypatch.setattr(messages_module, "MESSAGES_PATH", path)
    monkeypatch.setenv("EVA_SERVICE_TOKEN", "test-token")
    monkeypatch.setattr(main, "route_query", lambda *args: {})
    monkeypatch.setattr(main, "generate_with_grok", lambda *args: {
        "model": "test-model", "answer": "Not automatically saved."
    })

    client = TestClient(main.app)
    response = client.post(
        "/v1/route",
        headers={"Authorization": "Bearer test-token"},
        json={"query": "Answer this"},
    )
    assert response.status_code == 200
    assert response.json()["stored_message"] is None
    assert not path.exists()


def test_route_rejects_missing_service_token(monkeypatch):
    monkeypatch.delenv("EVA_SERVICE_TOKEN", raising=False)
    client = TestClient(main.app)
    response = client.post("/v1/route", json={"query": "Answer this", "save_to_feed": True})
    assert response.status_code == 401
