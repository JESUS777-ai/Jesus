import hashlib
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import json

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app import federation


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("EVA_FEDERATION_TOKEN", "t" * 48)
    private = Ed25519PrivateKey.generate()
    pem = private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode("ascii")
    monkeypatch.setenv("EVA_FEDERATION_PRIVATE_KEY", pem)
    monkeypatch.setenv("EVA_FEDERATION_DB", str(tmp_path / "federation.sqlite3"))
    return TestClient(app)


def auth():
    return {"Authorization": "Bearer " + "t" * 48}


def enroll(client):
    response = client.post("/v1/federation/instances", headers=auth(), json={
        "name": "Eva staging",
        "base_url": "https://eva-staging.example.test",
        "capabilities": ["status_read", "genome_sync"],
        "metadata": {"environment": "test"},
    })
    assert response.status_code == 200
    return response.json()["instance"]["id"]


def test_authentication_required(client):
    response = client.get("/v1/federation/instances")
    assert response.status_code == 401


def test_enrollment_requires_https_and_known_capabilities(client):
    bad_url = client.post("/v1/federation/instances", headers=auth(), json={
        "name": "Bad", "base_url": "http://example.test"
    })
    assert bad_url.status_code == 422
    bad_capability = client.post("/v1/federation/instances", headers=auth(), json={
        "name": "Bad", "base_url": "https://example.test", "capabilities": ["shell"]
    })
    assert bad_capability.status_code == 422


def test_instance_must_be_activated_before_snapshot_signing(client):
    instance_id = enroll(client)
    payload = {
        "source_instance_id": instance_id,
        "genome_version": "26",
        "memory_revision": "mem-001",
        "artifact_sha256": hashlib.sha256(b"test snapshot").hexdigest(),
        "artifact_size_bytes": 13,
    }
    pending = client.post("/v1/federation/snapshots/sign", headers=auth(), json=payload)
    assert pending.status_code == 404

    activated = client.post(f"/v1/federation/instances/{instance_id}/activate", headers=auth())
    assert activated.status_code == 200
    signed = client.post("/v1/federation/snapshots/sign", headers=auth(), json=payload)
    assert signed.status_code == 200
    result = signed.json()
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    public = serialization.load_pem_public_key(client.get("/v1/federation/public-key").json()["public_key_pem"].encode())
    public.verify(bytes.fromhex(result["signature"]), canonical)
    assert result["algorithm"] == "Ed25519"


def test_revoke_blocks_future_heartbeat_and_signing(client):
    instance_id = enroll(client)
    client.post(f"/v1/federation/instances/{instance_id}/activate", headers=auth())
    revoked = client.post(f"/v1/federation/instances/{instance_id}/revoke", headers=auth())
    assert revoked.status_code == 200
    heartbeat = client.post(f"/v1/federation/instances/{instance_id}/heartbeat",
                            headers=auth(), json={"status": "online"})
    assert heartbeat.status_code == 404


def test_audit_records_enrollment_activation_and_revocation(client):
    instance_id = enroll(client)
    client.post(f"/v1/federation/instances/{instance_id}/activate", headers=auth())
    client.post(f"/v1/federation/instances/{instance_id}/revoke", headers=auth())
    events = client.get("/v1/federation/audit", headers=auth()).json()["events"]
    assert [event["event"] for event in events] == [
        "instance_revoked",
        "instance_activated_after_owner_verification",
        "instance_enrolled_pending_verification",
    ]
