"""Export memory, audit, state, and the identity text that was loaded.

The bundle does not include model weights, environment variables, or API keys.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from ..audit.log import AuditLog
from ..audit.state import VersionedState
from ..identity.loader import Identity
from ..memory.store import MemoryStore


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def export_bundle(
    dest: Path,
    *,
    memory: MemoryStore,
    audit: AuditLog,
    state: VersionedState,
    identity: Identity,
) -> dict:
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    files = {
        "memory.jsonl": memory.export_jsonl().encode("utf-8"),
        "audit.jsonl": audit.text().encode("utf-8"),
        "state.json": json.dumps(state.data, indent=2, sort_keys=True).encode("utf-8") + b"\n",
        "identity.txt": identity.text.encode("utf-8"),
    }
    manifest_files = []
    for name, payload in files.items():
        (dest / name).write_bytes(payload)
        manifest_files.append({"name": name, "bytes": len(payload), "sha256": _sha256(payload)})
    manifest = {
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "identity_version": identity.id,
        "identity_label": identity.label,
        "identity_sha256": identity.sha256,
        "includes_model_weights": False,
        "memory_record_class": "memory",
        "note": (
            "Identity text, memory records, and model weights are separate. "
            "This bundle has the first two only for this runtime. It is not a transfer of Eva."
        ),
        "files": manifest_files,
    }
    encoded = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8") + b"\n"
    (dest / "manifest.json").write_bytes(encoded)
    manifest["manifest_sha256"] = _sha256(encoded)
    return manifest
