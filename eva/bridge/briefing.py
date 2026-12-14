"""Context and remember commands for a chat app on the same machine.

These paths read and write the SQLite memory and step the dynamics clock.
They do not call a model provider.
"""
from __future__ import annotations

import math
from pathlib import Path

from ..conversation.manager import ConversationManager
from ..dynamics.hearing import hearing_enabled
from ..embodiment import embodied_frame
from ..memory.place import extract_stated_place, resolve_explicit_place
from ..memory.store import LOCAL_USER
from ..memory.temporal import describe_elapsed, parse_timestamp, render_memory_line
from ..runtime import build_runtime

BRIDGE_SESSION = "bridge"


class _NoProvider:
    """Stands in for a provider so the CLI cannot make a model call."""

    name = "bridge"

    def complete(self, **kwargs):
        raise RuntimeError("context and remember do not call a provider")


def _open(data_dir: Path) -> ConversationManager:
    return build_runtime(data_dir, provider_instance=_NoProvider())


def _close(manager: ConversationManager) -> None:
    manager.memory.close()
    manager.dynamics.close()


def bridge_session(manager: ConversationManager) -> str:
    found = manager.memory.session_by_title(BRIDGE_SESSION)
    if found:
        return found
    return manager.memory.create_session(
        identity_version=manager.identity.id,
        provider="bridge",
        title=BRIDGE_SESSION,
    )


def _silence(measured: bool, seconds: float | None) -> str:
    if not measured or seconds is None:
        return "not measured"
    return describe_elapsed(max(0.0, float(seconds)))


def build_context(
    data_dir: Path,
    *,
    message: str = "",
    place: str | None = None,
    place_kind: str | None = None,
) -> dict:
    """Advance one clock-aware step and return the briefing. No provider call."""
    manager = _open(data_dir)
    try:
        session_id = bridge_session(manager)
        current_place, current_kind, source = manager.apply_place(
            session_id,
            message,
            place,
            place_kind,
        )
        now = manager.memory.now()
        previous = manager.memory.previous_interaction_at(LOCAL_USER, now=now)
        last_here = None
        if current_place:
            last_here = manager.memory.last_time_at_place(LOCAL_USER, current_place, now=now)
        records = manager.memory.records_for_user(LOCAL_USER)
        view = manager.dynamics.advance(
            manager._dynamics_signals(
                message,
                records,
                previous,
                now,
                current_place,
                current_kind,
            ),
            now=now,
        )
        manager.audit.append(
            "dynamics_step",
            {"mode": view.mode, "step_index": view.step_index, "psi_abs": view.psi_abs, "via": "context"},
        )
        frame = embodied_frame(
            now=now,
            zone=manager.memory.timezone_name,
            place=current_place,
            place_kind=current_kind,
            records=records,
            last_here=last_here,
            previous_conversation=previous,
            psi_abs=view.psi_abs,
            omega=view.omega,
            silence_seconds=view.dt_seconds if view.silence_measured else None,
        )
        ranked = manager.memory.rank(
            user_id=LOCAL_USER,
            query=message or None,
            now=now,
            limit=5,
            current_place=current_place,
            current_place_kind=current_kind,
        )
        memories = []
        for item in ranked:
            line = render_memory_line(
                item["content"],
                created_at=parse_timestamp(item["created_at"]),
                now=now,
                place=item.get("place"),
                salience=float(item["salience"]),
            )
            manager.memory.mark_recalled(item["id"], now=now)
            memories.append(
                {
                    "created_at": item["created_at"],
                    "place": item.get("place"),
                    "place_kind": item.get("place_kind"),
                    "line": line,
                }
            )
        silence = _silence(view.silence_measured, view.dt_seconds)
        state = manager.dynamics.read()
        return {
            "embodied_frame": frame,
            "memories": memories,
            "psi_abs": view.psi_abs,
            "omega": view.omega,
            "silence_seconds": view.dt_seconds if view.silence_measured else None,
            "silence_measured": view.silence_measured,
            "silence": silence,
            "step_index": view.step_index,
            "last_step_at": state.get("last_step_at"),
            "place": current_place,
            "place_source": source,
        }
    finally:
        _close(manager)


def render_context(payload: dict) -> str:
    lines = ["Embodied self", payload["embodied_frame"], "", "Memories"]
    if payload["memories"]:
        for item in payload["memories"]:
            lines.append(f"- {item['line']}")
    else:
        lines.append("No stored memories.")
    lines.extend(
        [
            "",
            "State",
            (
                f"|Psi|={payload['psi_abs']:.6f} omega={payload['omega']:.6f} "
                f"silence={payload['silence']} step={payload['step_index']}"
            ),
        ]
    )
    return "\n".join(lines)


def remember(
    data_dir: Path,
    *,
    role: str,
    content: str,
    place: str | None = None,
    place_kind: str | None = None,
    heard_p: float | None = None,
    heard_phi: float | None = None,
    no_place: bool = False,
) -> dict:
    """Save one turn. Salience comes from the stored text. No provider call.

    A heard clip can pass loudness and pitch class. The inner-state ripple runs
    only when EVA_HEARING_COUPLING is on and the clip is not silent. --no-place
    stores the row with no place, even if the session already has one.
    """
    if role not in {"user", "assistant"}:
        raise ValueError("role must be user or assistant")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("content is empty")
    if no_place and place is not None:
        raise ValueError("pass either a place or no place, not both")
    if (heard_p is None) != (heard_phi is None):
        raise ValueError("heard pressure and phase are set together")
    if heard_p is not None:
        if not math.isfinite(heard_p) or not 0.0 <= float(heard_p) <= 1.0:
            raise ValueError("heard pressure p must be between 0 and 1")
        if not math.isfinite(heard_phi):
            raise ValueError("heard phase must be a finite number of radians")
    manager = _open(data_dir)
    try:
        session_id = bridge_session(manager)
        session = manager.memory.get_session(session_id)
        if no_place:
            current_place = None
            current_kind = None
        elif place is not None:
            current_place, current_kind = resolve_explicit_place(place, place_kind)
            manager.memory.set_session_place(session_id, current_place, current_kind, "explicit")
        else:
            stated = extract_stated_place(content)
            if stated is not None:
                current_place, current_kind = stated
                manager.memory.set_session_place(session_id, current_place, current_kind, "stated")
            else:
                current_place = session.get("current_place")
                current_kind = session.get("current_place_kind")
        record_id = manager.memory.add_record(
            session_id=session_id,
            kind="message",
            role=role,
            content=content,
            source="bridge",
            identity_version=manager.identity.id,
            place=current_place,
            place_kind=current_kind,
        )
        stored = next(row for row in manager.memory.list_records() if row["id"] == record_id)
        fields = {
            "role": role,
            "record_id": record_id,
            "place": current_place or "",
            "session_id": session_id,
        }
        if heard_p is not None:
            fields["heard_p"] = float(heard_p)
            fields["heard_phi"] = float(heard_phi)
        manager.audit.append("remember", fields)
        manager._advance()
        hearing_applied = False
        psi_abs = None
        if heard_p is not None and float(heard_p) > 0.0 and hearing_enabled():
            view = manager.dynamics.advance(
                signals={"heard": {"p": float(heard_p), "phi": float(heard_phi)}, "user_present": True}
            )
            hearing_applied = True
            psi_abs = view.psi_abs
        return {
            "ok": True,
            "record_id": record_id,
            "role": role,
            "place": current_place,
            "salience": stored["salience"],
            "heard_p": None if heard_p is None else float(heard_p),
            "heard_phi": None if heard_phi is None else float(heard_phi),
            "hearing_applied": hearing_applied,
            "psi_abs": psi_abs,
        }
    finally:
        _close(manager)


def state_summary(data_dir: Path) -> dict:
    """Counts and the dynamics row. No memory text."""
    manager = _open(data_dir)
    try:
        state = manager.dynamics.read()
        real = float(state["psi_real"])
        imag = float(state["psi_imag"])
        return {
            "psi_abs": math.hypot(real, imag),
            "omega": float(state["omega"]),
            "last_step_at": state.get("last_step_at"),
            "memory_count": manager.memory.count_records(),
        }
    finally:
        _close(manager)
