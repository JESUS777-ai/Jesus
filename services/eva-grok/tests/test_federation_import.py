import hashlib
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import json
import zipfile

import pytest

from app.federation_import import ImportValidationError, canonical_manifest, import_snapshot


PRIVATE = Ed25519PrivateKey.generate()
PRIVATE_PEM = PRIVATE.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode("ascii")
PUBLIC_PEM = PRIVATE.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode("ascii")


def make_bundle(tmp_path, entries=None):
    entries = entries or {
        "genome.json": json.dumps({"generation": 26}).encode(),
        "memory.json": json.dumps({"items": ["hello"]}).encode(),
    }
    archive = tmp_path / "snapshot.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    payload = {
        "source_instance_id": "eva_0123456789abcdef",
        "genome_version": "26",
        "memory_revision": "mem-1",
        "artifact_sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        "artifact_size_bytes": archive.stat().st_size,
    }
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    signature = PRIVATE.sign(canonical_manifest(payload)).hex()
    return manifest, archive, signature


def test_imports_only_verified_json_state_and_preserves_backup(tmp_path):
    manifest, archive, signature = make_bundle(tmp_path)
    destination = tmp_path / "state"
    destination.mkdir()
    (destination / "genome.json").write_text('{"old": true}', encoding="utf-8")

    result = import_snapshot(manifest, archive, destination, PUBLIC_PEM, signature, replace=True)

    assert result["ok"] is True
    assert result["imported_files"] == ["genome.json", "memory.json"]
    assert json.loads((destination / "genome.json").read_text()) == {"generation": 26}
    assert json.loads((destination / "memory.json").read_text()) == {"items": ["hello"]}
    assert result["backup_path"] is not None
    backup = destination / result["backup_path"].split("/")[-1] / "genome.json"
    assert json.loads(backup.read_text()) == {"old": True}


def test_import_requires_explicit_replace_for_existing_state(tmp_path):
    manifest, archive, signature = make_bundle(tmp_path)
    destination = tmp_path / "state"
    destination.mkdir()
    (destination / "memory.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ImportValidationError, match="--replace"):
        import_snapshot(manifest, archive, destination, PUBLIC_PEM, signature)


def test_import_rejects_invalid_signature(tmp_path):
    manifest, archive, _ = make_bundle(tmp_path)
    with pytest.raises(ImportValidationError, match="signature"):
        import_snapshot(manifest, archive, tmp_path / "state", PUBLIC_PEM, "0" * 128)


def test_import_rejects_artifact_tampering(tmp_path):
    manifest, archive, signature = make_bundle(tmp_path)
    archive.write_bytes(archive.read_bytes() + b"tampered")
    with pytest.raises(ImportValidationError, match="size"):
        import_snapshot(manifest, archive, tmp_path / "state", PUBLIC_PEM, signature)


def test_import_rejects_executable_or_unexpected_archive_entries(tmp_path):
    manifest, archive, signature = make_bundle(tmp_path, {
        "genome.json": b'{"generation": 26}',
        "startup.py": b"print('no')",
    })
    with pytest.raises(ImportValidationError, match="unsupported"):
        import_snapshot(manifest, archive, tmp_path / "state", PUBLIC_PEM, signature)


def test_import_rejects_path_traversal(tmp_path):
    manifest, archive, signature = make_bundle(tmp_path, {
        "../genome.json": b'{"generation": 26}',
    })
    with pytest.raises(ImportValidationError, match="unsafe path"):
        import_snapshot(manifest, archive, tmp_path / "state", PUBLIC_PEM, signature)
