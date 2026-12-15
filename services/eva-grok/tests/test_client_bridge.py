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
