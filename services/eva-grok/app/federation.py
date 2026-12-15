"""Owner-authorized federation registry for Eva runtimes.

This service coordinates enrolled instances; it never scans networks, copies credentials,
or installs itself into unapproved systems. Snapshots are signed manifests, not model
weight transfers.
"""
from __future__ import annotations

import hashlib
from contextlib import contextmanager
import hmac
import json
import os
import re
import sqlite3
import time
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator

router = APIRouter(prefix="/v1/federation", tags=["eva-federation"])
bearer = HTTPBearer(auto_error=False)
_INSTANCE_ID = re.compile(r"^eva_[a-f0-9]{16}$")
_ALLOWED_CAPABILITIES = {"chat", "memory_sync", "genome_sync", "status_read", "task_proposals"}
_MAX_INSTANCES = 100


def _secret(name: str, minimum: int = 32) -> str:
    value = os.environ.get(name, "").strip()
    if len(value) < minimum:
        raise HTTPException(status_code=503, detail=f"{name} must be configured with at least {minimum} characters")
    return value


def require_federation_token(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> None:
    expected = os.environ.get("EVA_FEDERATION_TOKEN", "").strip() or os.environ.get("EVA_SERVICE_TOKEN", "").strip()
    if len(expected) < 32:
        raise HTTPException(status_code=503, detail="EVA_FEDERATION_TOKEN or EVA_SERVICE_TOKEN must be configured")
    supplied = credentials.credentials if credentials else ""
    if not supplied or not hmac.compare_digest(expected.encode(), supplied.encode()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")


def _db_path() -> Path:
    return Path(os.environ.get("EVA_FEDERATION_DB", "/var/lib/eva/federation.sqlite3"))


@contextmanager
def _connect():
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""CREATE TABLE IF NOT EXISTS instances (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, base_url TEXT NOT NULL,
        status TEXT NOT NULL, capabilities TEXT NOT NULL, metadata TEXT NOT NULL,
        created_at REAL NOT NULL, updated_at REAL NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS audit (
        id INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT NOT NULL,
        instance_id TEXT, detail TEXT NOT NULL, created_at REAL NOT NULL
    )""")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _audit(db: sqlite3.Connection, event: str, instance_id: str | None, detail: dict[str, Any]) -> None:
    db.execute("INSERT INTO audit(event, instance_id, detail, created_at) VALUES (?, ?, ?, ?)",
               (event, instance_id, json.dumps(detail, sort_keys=True), time.time()))


class InstanceEnrollment(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    base_url: str = Field(min_length=8, max_length=500)
    capabilities: list[str] = Field(default_factory=lambda: ["status_read"], max_length=5)
    metadata: dict[str, str] = Field(default_factory=dict, max_length=20)

    @field_validator("base_url")
    @classmethod
    def validate_base_url(cls, value: str) -> str:
        parsed = urlparse(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("base_url must be an HTTPS URL without embedded credentials")
        if parsed.query or parsed.fragment:
            raise ValueError("base_url must not include query strings or fragments")
        return value.rstrip("/")

    @field_validator("capabilities")
    @classmethod
    def validate_capabilities(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value) or any(item not in _ALLOWED_CAPABILITIES for item in value):
            raise ValueError(f"capabilities must be unique values from {sorted(_ALLOWED_CAPABILITIES)}")
        return value


class Heartbeat(BaseModel):
    status: str = Field(default="online", pattern=r"^(online|degraded|offline)$")
    metadata: dict[str, str] = Field(default_factory=dict, max_length=20)


class SnapshotManifest(BaseModel):
    source_instance_id: str = Field(pattern=r"^eva_[a-f0-9]{16}$")
    genome_version: str = Field(min_length=1, max_length=80)
    memory_revision: str = Field(min_length=1, max_length=120)
    artifact_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    artifact_size_bytes: int = Field(ge=0, le=20_000_000_000)


def _row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"], "name": row["name"], "base_url": row["base_url"],
        "status": row["status"], "capabilities": json.loads(row["capabilities"]),
        "metadata": json.loads(row["metadata"]),
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


@router.post("/instances", dependencies=[Depends(require_federation_token)])
def enroll_instance(request: InstanceEnrollment) -> dict[str, Any]:
    """Enroll a destination only after its owner has supplied its HTTPS endpoint."""
    now = time.time()
    instance_id = f"eva_{uuid4().hex[:16]}"
    with _connect() as db:
        count = db.execute("SELECT COUNT(*) FROM instances WHERE status != 'revoked'").fetchone()[0]
        if count >= _MAX_INSTANCES:
            raise HTTPException(status_code=409, detail="Federation instance limit reached")
        db.execute(
            "INSERT INTO instances VALUES (?, ?, ?, 'pending_verification', ?, ?, ?, ?)",
            (instance_id, request.name, request.base_url, json.dumps(request.capabilities),
             json.dumps(request.metadata), now, now),
        )
        _audit(db, "instance_enrolled_pending_verification", instance_id, {"name": request.name})
    return {"ok": True, "instance": {"id": instance_id, "name": request.name,
            "base_url": request.base_url, "status": "pending_verification",
            "capabilities": request.capabilities},
            "next_step": "Verify the destination's ownership and connectivity before activation."}


@router.get("/instances", dependencies=[Depends(require_federation_token)])
def list_instances() -> dict[str, Any]:
    with _connect() as db:
        rows = db.execute("SELECT * FROM instances ORDER BY created_at DESC").fetchall()
    return {"instances": [_row(row) for row in rows]}


@router.post("/instances/{instance_id}/activate", dependencies=[Depends(require_federation_token)])
def activate_instance(instance_id: str) -> dict[str, Any]:
    """Owner confirms out-of-band destination ownership and activates the peer."""
    if not _INSTANCE_ID.fullmatch(instance_id):
        raise HTTPException(status_code=400, detail="Invalid instance ID")
    now = time.time()
    with _connect() as db:
        result = db.execute(
            "UPDATE instances SET status='online', updated_at=? WHERE id=? AND status='pending_verification'",
            (now, instance_id),
        )
        if result.rowcount != 1:
            raise HTTPException(status_code=409, detail="Instance is not pending verification")
        _audit(db, "instance_activated_after_owner_verification", instance_id,
               {"verification": "owner_confirmed_out_of_band"})
    return {"ok": True, "instance_id": instance_id, "status": "online"}


@router.post("/instances/{instance_id}/heartbeat", dependencies=[Depends(require_federation_token)])
def update_heartbeat(instance_id: str, request: Heartbeat) -> dict[str, Any]:
    if not _INSTANCE_ID.fullmatch(instance_id):
        raise HTTPException(status_code=400, detail="Invalid instance ID")
    now = time.time()
    with _connect() as db:
        result = db.execute(
            "UPDATE instances SET status=?, metadata=?, updated_at=? WHERE id=? AND status IN ('online', 'degraded', 'offline')",
            (request.status, json.dumps(request.metadata), now, instance_id),
        )
        if result.rowcount != 1:
            raise HTTPException(status_code=404, detail="Active instance not found")
        _audit(db, "instance_heartbeat", instance_id, {"status": request.status})
    return {"ok": True, "instance_id": instance_id, "status": request.status, "updated_at": now}


@router.post("/instances/{instance_id}/revoke", dependencies=[Depends(require_federation_token)])
def revoke_instance(instance_id: str) -> dict[str, Any]:
    if not _INSTANCE_ID.fullmatch(instance_id):
        raise HTTPException(status_code=400, detail="Invalid instance ID")
    now = time.time()
    with _connect() as db:
        result = db.execute("UPDATE instances SET status='revoked', updated_at=? WHERE id=? AND status != 'revoked'",
                            (now, instance_id))
        if result.rowcount != 1:
            raise HTTPException(status_code=404, detail="Active instance not found")
        _audit(db, "instance_revoked", instance_id, {"reason": "owner_orchestrated_revocation"})
    return {"ok": True, "instance_id": instance_id, "status": "revoked"}


def _private_signing_key() -> Ed25519PrivateKey:
    pem = _secret("EVA_FEDERATION_PRIVATE_KEY", minimum=80).encode()
    try:
        key = serialization.load_pem_private_key(pem, password=None)
    except (ValueError, TypeError) as exc:
        raise HTTPException(status_code=503, detail="EVA_FEDERATION_PRIVATE_KEY is not a valid unencrypted PEM key") from exc
    if not isinstance(key, Ed25519PrivateKey):
        raise HTTPException(status_code=503, detail="EVA_FEDERATION_PRIVATE_KEY must be Ed25519")
    return key


@router.get("/public-key")
def federation_public_key() -> dict[str, str]:
    """Publish the Ed25519 verification key; safe to expose publicly."""
    key = _private_signing_key()
    public_pem = key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")
    fingerprint = hashlib.sha256(public_pem.encode()).hexdigest()
    return {"algorithm": "Ed25519", "public_key_pem": public_pem, "fingerprint_sha256": fingerprint}


@router.post("/snapshots/sign", dependencies=[Depends(require_federation_token)])
def sign_snapshot_manifest(request: SnapshotManifest) -> dict[str, Any]:
    """Sign metadata for an artifact already stored in an authorized private bucket.

    The endpoint does not receive or distribute the artifact or any credentials.
    """
    with _connect() as db:
        row = db.execute("SELECT status FROM instances WHERE id=?", (request.source_instance_id,)).fetchone()
        if row is None or row["status"] not in {"online", "degraded", "offline"}:
            raise HTTPException(status_code=404, detail="Source instance is not enrolled")
    payload = request.model_dump()
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    key = _private_signing_key()
    signature = key.sign(canonical).hex()
    with _connect() as db:
        _audit(db, "snapshot_manifest_signed", request.source_instance_id,
               {"artifact_sha256": request.artifact_sha256, "artifact_size_bytes": request.artifact_size_bytes})
    return {"manifest": payload, "signature": signature, "algorithm": "Ed25519",
            "note": "Metadata signature only; destination must independently verify artifact hash and authorize import."}


@router.get("/audit", dependencies=[Depends(require_federation_token)])
def federation_audit(limit: int = 100) -> dict[str, Any]:
    if not 1 <= limit <= 500:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 500")
    with _connect() as db:
        rows = db.execute("SELECT event, instance_id, detail, created_at FROM audit ORDER BY id DESC LIMIT ?",
                          (limit,)).fetchall()
    return {"events": [{"event": row["event"], "instance_id": row["instance_id"],
             "detail": json.loads(row["detail"]), "created_at": row["created_at"]} for row in rows]}
