"""Auditable capability proposals. Proposals never execute code or grant credentials."""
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

from pydantic import BaseModel, ConfigDict, Field

PROPOSALS_PATH = Path(os.environ.get("EVA_CAPABILITY_PROPOSALS_PATH", "/var/lib/eva/capability-proposals.json"))
_LOCK = threading.RLock()
ALLOWED_CAPABILITIES = {
    "local_tasks",
    "message_feed_read",
    "x_publish",
    "repository_changes",
}
CapabilityStatus = Literal["proposed", "approved", "rejected", "revoked"]
AuditEventType = Literal["proposal_created", "owner_approved", "owner_rejected", "owner_revoked"]


class CapabilityAuditEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    event_type: AuditEventType
    actor: Literal["eva", "owner"]
    timestamp: str
    note: str = ""


class CapabilityProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    title: str = Field(min_length=1, max_length=160)
    rationale: str = Field(min_length=1, max_length=2000)
    proposed_behavior: str = Field(min_length=1, max_length=4000)
    requested_capabilities: list[str] = Field(min_length=1, max_length=8)
    test_plan: str = Field(min_length=1, max_length=3000)
    status: CapabilityStatus = "proposed"
    created_at: str
    updated_at: str
    decision_note: str = ""
    # Defaults preserve compatibility with proposal records written before event history existed.
    audit_events: list[CapabilityAuditEvent] = Field(default_factory=list)


def _read() -> list[CapabilityProposal]:
    try:
        raw = json.loads(PROPOSALS_PATH.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError("proposal store must be a JSON array")
        return [CapabilityProposal.model_validate(item) for item in raw]
    except FileNotFoundError:
        return []
    except Exception as exc:
        raise RuntimeError("Capability proposal store is unavailable; no changes were made.") from exc


def _write(items: list[CapabilityProposal]) -> None:
    PROPOSALS_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{PROPOSALS_PATH.name}.", suffix=".tmp", dir=str(PROPOSALS_PATH.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump([item.model_dump(mode="json") for item in items], stream, ensure_ascii=False, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, PROPOSALS_PATH)
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def propose_capability(title: str, rationale: str, proposed_behavior: str,
                       requested_capabilities: list[str], test_plan: str) -> dict:
    title = title.strip()
    rationale = rationale.strip()
    proposed_behavior = proposed_behavior.strip()
    test_plan = test_plan.strip()
    if not title or not rationale or not proposed_behavior or not test_plan:
        raise ValueError("title, rationale, proposed_behavior, and test_plan are required")
    if not requested_capabilities or any(item not in ALLOWED_CAPABILITIES for item in requested_capabilities):
        raise ValueError(f"requested_capabilities must be selected from: {', '.join(sorted(ALLOWED_CAPABILITIES))}")
    if len(set(requested_capabilities)) != len(requested_capabilities):
        raise ValueError("requested_capabilities must not contain duplicates")
    now = datetime.now(timezone.utc).isoformat()
    proposal = CapabilityProposal(
        id=f"cap_{uuid4().hex[:16]}",
        title=title, rationale=rationale, proposed_behavior=proposed_behavior,
        requested_capabilities=requested_capabilities, test_plan=test_plan,
        created_at=now, updated_at=now,
        audit_events=[CapabilityAuditEvent(
            event_type="proposal_created", actor="eva", timestamp=now,
        )],
    )
    with _LOCK:
        items = _read()
        items.append(proposal)
        _write(items)
    return proposal.model_dump(mode="json")


def list_capability_proposals(status: str | None = None, limit: int = 50) -> dict:
    if status is not None and status not in {"proposed", "approved", "rejected", "revoked"}:
        raise ValueError("invalid proposal status")
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    with _LOCK:
        items = _read()
    if status:
        items = [item for item in items if item.status == status]
    items.sort(key=lambda item: item.created_at, reverse=True)
    return {"proposals": [item.model_dump(mode="json") for item in items[:limit]], "count": len(items)}


def decide_capability_proposal(proposal_id: str, decision: Literal["approved", "rejected", "revoked"],
                               note: str = "") -> dict:
    if not re.fullmatch(r"cap_[a-f0-9]{16}", proposal_id):
        raise ValueError("invalid proposal id")
    if len(note) > 1000:
        raise ValueError("decision note must be at most 1000 characters")
    with _LOCK:
        items = _read()
        for index, item in enumerate(items):
            if item.id == proposal_id:
                if item.status != "proposed" and not (decision == "revoked" and item.status == "approved"):
                    raise ValueError(f"cannot change {item.status} proposal to {decision}")
                now = datetime.now(timezone.utc).isoformat()
                event_type = {
                    "approved": "owner_approved",
                    "rejected": "owner_rejected",
                    "revoked": "owner_revoked",
                }[decision]
                updated = item.model_copy(update={
                    "status": decision,
                    "updated_at": now,
                    "decision_note": note.strip(),
                    "audit_events": [
                        *item.audit_events,
                        CapabilityAuditEvent(
                            event_type=event_type, actor="owner",
                            timestamp=now, note=note.strip(),
                        ),
                    ],
                })
                items[index] = updated
                _write(items)
                return updated.model_dump(mode="json")
    raise ValueError("capability proposal not found")
