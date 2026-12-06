"""Declarative tool workshop: records reviewable specs, never executes generated code."""
from __future__ import annotations

import json
import os
import re
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .capability_store import ALLOWED_CAPABILITIES, list_capability_proposals

SPECS_PATH = Path(os.environ.get("EVA_TOOL_SPECS_PATH", "/var/lib/eva/tool-specs.json"))
_LOCK = threading.RLock()
PrimitiveType = Literal["string", "integer", "number", "boolean"]


class ToolInputField(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: PrimitiveType
    description: str = Field(min_length=1, max_length=500)


class ToolSpecification(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    proposal_id: str
    name: str = Field(min_length=1, max_length=100)
    purpose: str = Field(min_length=1, max_length=1500)
    capability: str
    input_fields: dict[str, ToolInputField] = Field(default_factory=dict, max_length=20)
    required_fields: list[str] = Field(default_factory=list, max_length=20)
    implementation_plan: str = Field(min_length=1, max_length=4000)
    test_cases: list[str] = Field(min_length=1, max_length=20)
    status: Literal["draft"] = "draft"
    created_at: str

    @field_validator("capability")
    @classmethod
    def capability_is_allowlisted(cls, value: str) -> str:
        if value not in ALLOWED_CAPABILITIES:
            raise ValueError("capability is not in the permission allowlist")
        return value

    @field_validator("name")
    @classmethod
    def name_is_slug(cls, value: str) -> str:
        if not re.fullmatch(r"[a-z][a-z0-9_]{1,48}", value):
            raise ValueError("name must be a lowercase snake_case identifier")
        return value

    @field_validator("input_fields")
    @classmethod
    def fields_are_safe(cls, value: dict[str, ToolInputField]) -> dict[str, ToolInputField]:
        forbidden = {"code", "source", "script", "command", "shell", "exec", "executable"}
        if any(not re.fullmatch(r"[a-z][a-z0-9_]{0,48}", key) for key in value):
            raise ValueError("input field names must be lowercase identifiers")
        if forbidden.intersection(value):
            raise ValueError("executable content and command fields are not accepted")
        return value

    @field_validator("required_fields")
    @classmethod
    def required_fields_exist(cls, value: list[str], info):
        fields = info.data.get("input_fields", {})
        if len(set(value)) != len(value) or any(key not in fields for key in value):
            raise ValueError("required_fields must be unique names present in input_fields")
        return value


def _read() -> list[ToolSpecification]:
    try:
        raw = json.loads(SPECS_PATH.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError("tool spec store must be a JSON array")
        return [ToolSpecification.model_validate(item) for item in raw]
    except FileNotFoundError:
        return []
    except Exception as exc:
        raise RuntimeError("Tool specification store is unavailable; no changes were made.") from exc


def _write(items: list[ToolSpecification]) -> None:
    SPECS_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{SPECS_PATH.name}.", suffix=".tmp", dir=str(SPECS_PATH.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump([item.model_dump(mode="json") for item in items], stream, ensure_ascii=False, indent=2)
            stream.write("\\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, SPECS_PATH)
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def create_tool_spec(proposal_id: str, name: str, purpose: str, capability: str,
                     input_fields: dict, required_fields: list[str],
                     implementation_plan: str, test_cases: list[str]) -> dict:
    if not re.fullmatch(r"cap_[a-f0-9]{16}", proposal_id):
        raise ValueError("invalid capability proposal id")
    proposals = list_capability_proposals(limit=100)["proposals"]
    proposal = next((item for item in proposals if item["id"] == proposal_id), None)
    if proposal is None:
        raise ValueError("capability proposal not found")
    if proposal["status"] not in {"proposed", "approved"}:
        raise ValueError("tool spec requires a proposed or approved capability proposal")
    if capability not in proposal["requested_capabilities"]:
        raise ValueError("tool spec capability must be requested by its linked proposal")
    now = datetime.now(timezone.utc).isoformat()
    spec = ToolSpecification(
        id=f"tool_{uuid4().hex[:16]}", proposal_id=proposal_id, name=name,
        purpose=purpose, capability=capability, input_fields=input_fields,
        required_fields=required_fields, implementation_plan=implementation_plan,
        test_cases=test_cases, created_at=now,
    )
    with _LOCK:
        items = _read()
        items.append(spec)
        _write(items)
    return spec.model_dump(mode="json")


def list_tool_specs(limit: int = 50) -> dict:
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    with _LOCK:
        items = _read()
    items.sort(key=lambda item: item.created_at, reverse=True)
    return {"specifications": [item.model_dump(mode="json") for item in items[:limit]], "count": len(items)}
