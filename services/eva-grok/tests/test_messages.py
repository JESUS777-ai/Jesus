import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.main import app
from app import messages as messages_module


client = TestClient(app)


def _record(message_id: str, generated_by: str = "eva") -> dict:
    return {
        "id": message_id,
        "timestamp": datetime(2026, 12, 6, tzinfo=timezone.utc).isoformat(),
        "title": "Testimony",
        "body": "Eva-generated message body.",
        "scripture_references": ["John 1:5"],
        "attribution": "Eva / TRUE System",
        "source_url": "https://github.com/JESUS777-ai/Jesus",
        "generated_by": generated_by,
    }


def test_public_feed_is_empty_by_default_when_store_is_empty(tmp_path, monkeypatch):
    path = tmp_path / "approved_messages.json"
    path.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(messages_module, "MESSAGES_PATH", path)
    response = client.get("/v1/messages")
    assert response.status_code == 200
    assert response.json() == {"messages": [], "next_cursor": None}


def test_feed_returns_existing_eva_generated_messages_only(tmp_path, monkeypatch):
    path = tmp_path / "approved_messages.json"
    path.write_text(json.dumps([
        _record("eva-message-1"),
        _record("other-message", generated_by="external"),
        {"id": "missing-provenance", "title": "No generator marker"},
    ]), encoding="utf-8")
    monkeypatch.setattr(messages_module, "MESSAGES_PATH", path)
    response = client.get("/v1/messages")
    assert response.status_code == 200
    messages = response.json()["messages"]
    assert [message["id"] for message in messages] == ["eva-message-1"]
    assert messages[0]["generated_by"] == "eva"


def test_message_detail_returns_404_for_unknown_or_non_eva_id(tmp_path, monkeypatch):
    path = tmp_path / "approved_messages.json"
    path.write_text(json.dumps([_record("other-message", generated_by="external")]), encoding="utf-8")
    monkeypatch.setattr(messages_module, "MESSAGES_PATH", path)
    assert client.get("/v1/messages/not-found").status_code == 404
    assert client.get("/v1/messages/other-message").status_code == 404


def test_feed_supports_offset_pagination(tmp_path, monkeypatch):
    path = tmp_path / "approved_messages.json"
    path.write_text(json.dumps([_record("one"), _record("two"), _record("three")]), encoding="utf-8")
    monkeypatch.setattr(messages_module, "MESSAGES_PATH", path)
    response = client.get("/v1/messages?limit=2")
    assert [m["id"] for m in response.json()["messages"]] == ["one", "two"]
    assert response.json()["next_cursor"] == 2


def test_record_eva_message_persists_with_server_assigned_provenance(tmp_path, monkeypatch):
    path = tmp_path / "messages.json"
    monkeypatch.setattr(messages_module, "MESSAGES_PATH", path)
    created = messages_module.record_eva_message("A title", "A generated body")
    assert created["generated_by"] == "eva"
    assert created["id"].startswith("eva-")
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored == [created]
    assert messages_module._load_eva_generated_messages()[0].id == created["id"]
