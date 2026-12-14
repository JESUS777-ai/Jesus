"""Small versioned state file. It points at the audit head. It is not weights."""
from __future__ import annotations

import json
from pathlib import Path


class VersionedState:
    schema = 1

    def __init__(self, path: Path, *, identity_version: str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
            if self.data.get("schema") != self.schema:
                raise ValueError("Unsupported state schema")
        else:
            self.data = {
                "schema": self.schema,
                "identity_version": identity_version,
                "event_count": 0,
                "head_hash": "0" * 64,
                "includes_model_weights": False,
            }
            self._write()

    def advance(self, *, head_hash: str, event_count: int, identity_version: str) -> None:
        self.data["head_hash"] = head_hash
        self.data["event_count"] = event_count
        self.data["identity_version"] = identity_version
        self.data["includes_model_weights"] = False
        self._write()

    def _write(self) -> None:
        temporary = self.path.with_suffix(".json.tmp")
        temporary.write_text(
            json.dumps(self.data, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        temporary.replace(self.path)
