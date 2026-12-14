"""Load versioned identity text and check its sha256.

The label on each version is RECOVERED, RECONSTRUCTED, or PROPOSED.
A loaded prompt is text. It is not model weights and it is not memory.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
_TEXTS = _ROOT / "texts"
_CATALOG = _ROOT / "catalog.json"
_LABELS = {"RECOVERED", "RECONSTRUCTED", "PROPOSED"}


class IdentityIntegrityError(RuntimeError):
    pass


@dataclass(frozen=True)
class Identity:
    id: str
    label: str
    text: str
    summary: str
    source: str
    sha256: str


def _catalog() -> dict:
    return json.loads(_CATALOG.read_text(encoding="utf-8"))


def list_identities() -> list[dict]:
    catalog = _catalog()
    return [
        {
            "id": item["id"],
            "label": item["label"],
            "summary": item["summary"],
            "source": item["source"],
            "default": item["id"] == catalog["default"],
        }
        for item in catalog["versions"]
    ]


def load_identity(version_id: str | None = None) -> Identity:
    catalog = _catalog()
    chosen = version_id or catalog["default"]
    entry = next((item for item in catalog["versions"] if item["id"] == chosen), None)
    if entry is None:
        known = ", ".join(item["id"] for item in catalog["versions"])
        raise IdentityIntegrityError(f"Unknown identity version '{chosen}'. Known: {known}")
    if entry["label"] not in _LABELS:
        raise IdentityIntegrityError(f"{chosen} has an unknown label")
    path = _TEXTS / entry["file"]
    text = path.read_text(encoding="utf-8")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if digest != entry["sha256"]:
        raise IdentityIntegrityError(
            f"Identity file {entry['file']} sha256 {digest} does not match catalog {entry['sha256']}"
        )
    return Identity(
        id=entry["id"],
        label=entry["label"],
        text=text,
        summary=entry["summary"],
        source=entry["source"],
        sha256=digest,
    )
