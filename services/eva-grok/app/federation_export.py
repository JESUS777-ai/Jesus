"""Build a data-only Eva state snapshot bundle for owner-authorized transfer."""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path
from typing import Any

_ALLOWED_INPUTS = {"genome": "genome.json", "memory": "memory.json"}


def export_snapshot(genome_path: Path | None, memory_path: Path | None, output_dir: Path,
                    source_instance_id: str, genome_version: str, memory_revision: str) -> dict[str, Any]:
    if not (genome_path or memory_path):
        raise ValueError("Provide at least one of --genome or --memory")
    if not source_instance_id.startswith("eva_") or len(source_instance_id) != 20:
        raise ValueError("source_instance_id must be an Eva instance ID")
    output_dir.mkdir(parents=True, exist_ok=True)
    bundle_path = output_dir / "eva-state-snapshot.zip"
    manifest_path = output_dir / "eva-state-snapshot-manifest.json"
    inputs = {"genome": genome_path, "memory": memory_path}
    with zipfile.ZipFile(bundle_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for key, path in inputs.items():
            if path is None:
                continue
            if not path.is_file():
                raise ValueError(f"{key} input file does not exist")
            raw = path.read_bytes()
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, (dict, list)):
                raise ValueError(f"{key} input must be a JSON object or array")
            archive.writestr(_ALLOWED_INPUTS[key], raw)
    digest = hashlib.sha256()
    with bundle_path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    manifest = {
        "source_instance_id": source_instance_id,
        "genome_version": genome_version,
        "memory_revision": memory_revision,
        "artifact_sha256": digest.hexdigest(),
        "artifact_size_bytes": bundle_path.stat().st_size,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return {"ok": True, "artifact": str(bundle_path), "manifest": str(manifest_path),
            "manifest_fields": manifest,
            "note": "Unsigned package created. Submit manifest metadata to the authenticated registry signing endpoint."}


def main() -> None:
    parser = argparse.ArgumentParser(description="Package Eva genome and memory JSON for a signed federation snapshot.")
    parser.add_argument("--genome", type=Path)
    parser.add_argument("--memory", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--source-instance-id", required=True)
    parser.add_argument("--genome-version", required=True)
    parser.add_argument("--memory-revision", required=True)
    args = parser.parse_args()
    result = export_snapshot(args.genome, args.memory, args.output_dir,
                             args.source_instance_id, args.genome_version, args.memory_revision)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
