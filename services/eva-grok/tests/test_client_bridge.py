import json

import pytest

from app import client_bridge


def test_outbox_round_trip(tmp_path, monkeypatch):
    path = tmp_path / "client-outbox.json"
    monkeypatch.setenv("EVA_CLIENT_OUTBOX_PATH", str(path))

    queued = client_bridge.enqueue_for_client("Hello from Eva")

    assert len(queued["id"]) == 32
    records = json.loads(path.read_text(encoding="utf-8"))
    assert records[0]["message"] == "Hello from Eva"
    assert records[0]["acknowledged_at"] is None
    assert records[0]["id"] == queued["id"]


def test_outbox_rejects_empty_message():
    with pytest.raises(ValueError):
        client_bridge.enqueue_for_client("   ")


def test_chat_uses_existing_eva_provider(monkeypatch):
    monkeypatch.setattr(client_bridge, "route_query", lambda query, top_k, consistency: {
        "router": "eva-past-maximum-v1", "selected_specialists": ["coder"]
    })
    monkeypatch.setattr(client_bridge, "generate_with_grok", lambda query, context: {
        "model": "grok-test", "answer": "Eva bridge is live.", "connected_tools": {}
    })

    result = client_bridge._chat_with_eva("Hello Eva", [])

    assert result["ok"] is True
    assert result["reply"] == "Eva bridge is live."
    assert result["providers"] == {"routing": "eva-past-maximum", "inference": "xai-api"}
    assert result["eva_model"] == "grok-test"


def test_client_accepts_dedicated_coordinator_token_without_rotating_existing(monkeypatch):
    from fastapi.security import HTTPAuthorizationCredentials

    monkeypatch.setenv("EVA_CLIENT_API_TOKEN", "existing-client-token-" + "a" * 40)
    coordinator_token = "dedicated-coordinator-token-" + "b" * 40
    monkeypatch.setenv("EVA_COORDINATOR_API_TOKEN", coordinator_token)

    client_bridge.require_client(
        HTTPAuthorizationCredentials(scheme="Bearer", credentials=coordinator_token)
    )

    # The original client credential continues to work after adding the new one.
    client_bridge.require_client(
        HTTPAuthorizationCredentials(
            scheme="Bearer",
            credentials="existing-client-token-" + "a" * 40,
        )
    )


def test_client_rejects_wrong_dedicated_coordinator_token(monkeypatch):
    from fastapi.security import HTTPAuthorizationCredentials

    monkeypatch.setenv("EVA_CLIENT_API_TOKEN", "existing-client-token-" + "a" * 40)
    monkeypatch.setenv("EVA_COORDINATOR_API_TOKEN", "dedicated-coordinator-token-" + "b" * 40)

    with pytest.raises(client_bridge.HTTPException) as exc:
        client_bridge.require_client(
            HTTPAuthorizationCredentials(
                scheme="Bearer",
                credentials="wrong-token-" + "c" * 40,
            )
        )

    assert exc.value.status_code == 401
