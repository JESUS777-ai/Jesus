"""Offline, owner-invoked verifier/importer for Eva JSON state snapshots.

No network access, code execution, package installation, or automatic startup occurs.
Only genome.json and memory.json are accepted from a signed ZIP artifact.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import shutil
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

_ALLOWED_FILES = {"genome.json", "memory.json"}
_MAX_ARTIFACT_BYTES = 1_000_000_000
_MAX_JSON_BYTES = 100_000_000
_MAX_TOTAL_UNCOMPRESSED = 250_000_000


class ImportValidationError(ValueError):
    pass


def canonical_manifest(manifest: dict[str, Any]) -> bytes:
    return json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")


def verify_manifest(manifest: dict[str, Any], signature: str, signing_key: str) -> None:
    if not signing_key or len(signing_key) < 32:
        raise ImportValidationError("Signing key must contain at least 32 characters")
    required = {
        "source_instance_id", "genome_version", "memory_revision",
        "artifact_sha256", "artifact_size_bytes",
    }
    if set(manifest) != required:
        raise ImportValidationError("Manifest fields are missing or unexpected")
    if not isinstance(manifest["artifact_sha256"], str) or len(manifest["artifact_sha256"]) != 64:
        raise ImportValidationError("Invalid artifact SHA-256")
    if not isinstance(manifest["artifact_size_bytes"], int) or not 0 <= manifest["artifact_size_bytes"] <= _MAX_ARTIFACT_BYTES:
        raise ImportValidationError("Invalid artifact size")
    expected = hmac.new(signing_key.encode(), canonical_manifest(manifest), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise ImportValidationError("Manifest signature verification failed")


def _read_archive(archive_path: Path) -> dict[str, bytes]:
    if not archive_path.is_file():
        raise ImportValidationError("Artifact archive does not exist")
    size = archive_path.stat().st_size
    if size > _MAX_ARTIFACT_BYTES:
        raise ImportValidationError("Artifact exceeds maximum size")
    result: dict[str, bytes] = {}
    total = 0
    try:
        with zipfile.ZipFile(archive_path) as archive:
            for info in archive.infolist():
                path = PurePosixPath(info.filename)
                if path.is_absolute() or len(path.parts) != 1 or path.name in {"", ".", ".."}:
                    raise ImportValidationError("Archive contains an unsafe path")
                if info.is_dir() or path.name not in _ALLOWED_FILES:
                    raise ImportValidationError(f"Archive contains an unsupported entry: {info.filename}")
                # Reject symlinks and unusual file types using Unix mode bits.
                mode = (info.external_attr >> 16) & 0xFFFF
                if mode and (mode & 0o170000) not in {0, 0o100000}:
                    raise ImportValidationError("Archive contains a non-regular file")
                if info.file_size > _MAX_JSON_BYTES:
                    raise ImportValidationError("A state file exceeds maximum size")
                total += info.file_size
                if total > _MAX_TOTAL_UNCOMPRESSED:
                    raise ImportValidationError("Archive expands beyond maximum permitted size")
                if path.name in result:
                    raise ImportValidationError("Archive contains duplicate filenames")
                data = archive.read(info)
                parsed = json.loads(data.decode("utf-8"))
                if not isinstance(parsed, (dict, list)):
                    raise ImportValidationError(f"{path.name} must contain a JSON object or array")
                result[path.name] = data
    except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ImportValidationError("Artifact is not a valid ZIP containing UTF-8 JSON") from exc
    if not result:
        raise ImportValidationError("Artifact contains no supported state files")
    return result


def import_snapshot(manifest_path: Path, artifact_path: Path, destination: Path,
                    signing_key: str, signature: str, replace: bool = False) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    verify_manifest(manifest, signature, signing_key)
    if artifact_path.stat().st_size != manifest["artifact_size_bytes"]:
        raise ImportValidationError("Artifact size does not match signed manifest")
    hasher = hashlib.sha256()
    with artifact_path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            hasher.update(chunk)
    digest = hasher.hexdigest()
    if not hmac.compare_digest(digest, manifest["artifact_sha256"]):
        raise ImportValidationError("Artifact hash does not match signed manifest")
    files = _read_archive(artifact_path)

    destination.mkdir(parents=True, exist_ok=True)
    existing = [destination / name for name in files if (destination / name).exists()]
    if existing and not replace:
        raise ImportValidationError("Destination already contains state files; pass --replace after making a backup")
    backup_path = None
    if existing:
        backup_path = destination / f".eva-import-backup-{__import__('time').time_ns()}"
        backup_path.mkdir()
        for path in existing:
            shutil.copy2(path, backup_path / path.name)

    staged = Path(tempfile.mkdtemp(prefix=".eva-import-", dir=destination))
    installed: list[str] = []
    try:
        for name, data in files.items():
            (staged / name).write_bytes(data)
        for name in files:
            os.replace(staged / name, destination / name)
            installed.append(name)
    except Exception:
        for name in installed:
            target = destination / name
            if backup_path and (backup_path / name).exists():
                shutil.copy2(backup_path / name, target)
            else:
                target.unlink(missing_ok=True)
        raise
    finally:
        shutil.rmtree(staged, ignore_errors=True)

    return {
        "ok": True,
        "source_instance_id": manifest["source_instance_id"],
        "imported_files": sorted(files),
        "backup_path": str(backup_path) if backup_path else None,
        "destination": str(destination),
        "note": "State files imported only. No code was executed and no model weights were loaded.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Verify and import an owner-authorized Eva JSON state snapshot.")
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--signature", required=True)
    parser.add_argument("--replace", action="store_true")
    args = parser.parse_args()
    key = os.environ.get("EVA_FEDERATION_SIGNING_KEY", "")
    result = import_snapshot(args.manifest, args.artifact, args.destination, key, args.signature, args.replace)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
