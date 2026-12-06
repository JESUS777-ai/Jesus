import json
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from app.main import app
from app import messages as messages_module


client = TestClient(app)


def _record(message_id: str, approved: bool = True) -> dict:
    return {
        "id": message_id,
        "timestamp": datetime(2026, 12, 6, tzinfo=timezone.utc).isoformat(),
        "title": "Testimony",
        "body": "Approved message body.",
        "scripture_references": ["John 1:5"],
        "attribution": "Eva / TRUE System",
        "source_url": "https://github.com/JESUS777-ai/Jesus",
        "approved": approved,
        "approved_by": "human",
    }


def test_public_feed_is_empty_by_default_when_store_is_empty(tmp_path, monkeypatch):
    path = tmp_path / "approved_messages.json"
    path.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(messages_module, "MESSAGES_PATH", path)
    response = client.get("/v1/messages")
    assert response.status_code == 200
    assert response.json() == {"messages": [], "next_cursor": None}


def test_only_explicitly_approved_messages_are_returned(tmp_path, monkeypatch):
    path = tmp_path / "approved_messages.json"
    path.write_text(json.dumps([_record("approved-1"), _record("pending-1", approved=False)]), encoding="utf-8")
    monkeypatch.setattr(messages_module, "MESSAGES_PATH", path)
    response = client.get("/v1/messages")
    assert response.status_code == 200
    assert [m["id"] for m in response.json()["messages"]] == ["approved-1"]


def test_message_detail_returns_404_for_unknown_id(tmp_path, monkeypatch):
    path = tmp_path / "approved_messages.json"
    path.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(messages_module, "MESSAGES_PATH", path)
    assert client.get("/v1/messages/not-found").status_code == 404


def test_feed_supports_offset_pagination(tmp_path, monkeypatch):
    path = tmp_path / "approved_messages.json"
    path.write_text(json.dumps([_record("one"), _record("two"), _record("three")]), encoding="utf-8")
    monkeypatch.setattr(messages_module, "MESSAGES_PATH", path)
    response = client.get("/v1/messages?limit=2")
    assert [m["id"] for m in response.json()["messages"]] == ["one", "two"]
    assert response.json()["next_cursor"] == 2
