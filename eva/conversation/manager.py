"""Conversation manager. It loads identity text, stores messages, and calls a provider."""
from __future__ import annotations

from dataclasses import dataclass

from ..audit.log import AuditLog
from ..audit.state import VersionedState
from ..conversation.boundary import RUNTIME_BOUNDARY
from ..dynamics.model import DynamicsStore
from ..embodiment import embodied_frame
from ..identity.loader import Identity
from ..memory.place import extract_stated_place, normalize_place, resolve_explicit_place
from ..memory.store import LOCAL_USER, MemoryStore
from ..memory.temporal import parse_timestamp, perspective_line, render_memory_line
from ..providers.base import MissingCredentialError
from ..tools.hooks import ToolHooks


@dataclass
class TurnResult:
    ok: bool
    session_id: str
    reply: str
    identity_version: str
    provider: str
    error: str | None = None
    embodied_frame: str = ""
    step_index: int = 0
    psi_abs: float = 0.0
    omega: float = 0.0
    silence_seconds: float | None = None
    silence_measured: bool = False


class ConversationManager:
    def __init__(
        self,
        *,
        provider,
        identity: Identity,
        memory: MemoryStore,
        audit: AuditLog,
        state: VersionedState,
        tools: ToolHooks,
        dynamics: DynamicsStore,
    ) -> None:
        self.provider = provider
        self.identity = identity
        self.memory = memory
        self.audit = audit
        self.state = state
        self.tools = tools
        self.dynamics = dynamics

    def instructions(self) -> str:
        return RUNTIME_BOUNDARY + "\n\n" + self.identity.text

    def start(self, title: str = "", user_id: str = LOCAL_USER) -> str:
        return self.memory.create_session(
            identity_version=self.identity.id,
            provider=self.provider.name,
            title=title,
            user_id=user_id,
        )

    def turn(
        self,
        session_id: str,
        user_text: str,
        *,
        place: str | None = None,
        place_kind: str | None = None,
    ) -> TurnResult:
        if not isinstance(user_text, str) or not user_text.strip():
            raise ValueError("message is empty")
        session = self.memory.get_session(session_id)
        user_id = session.get("user_id") or LOCAL_USER
        current_place, current_kind, source = self.apply_place(
            session_id, user_text, place, place_kind
        )
        now = self.memory.now()
        clock_line = self.memory.elapsed_context(user_id, now=now)
        previous_conversation = self.memory.previous_interaction_at(user_id, now=now)
        last_here = None
        if current_place:
            last_here = self.memory.last_time_at_place(user_id, current_place, now=now)
        prior_records = self.memory.records_for_user(user_id)
        dynamics_view = self.dynamics.advance(
            self._dynamics_signals(
                user_text,
                prior_records,
                previous_conversation,
                now,
                current_place,
                current_kind,
            ),
            now=now,
        )
        self.audit.append(
            "dynamics_step",
            {
                "mode": dynamics_view.mode,
                "step_index": dynamics_view.step_index,
                "psi_abs": dynamics_view.psi_abs,
            },
        )
        self_model = embodied_frame(
            now=now,
            zone=self.memory.timezone_name,
            place=current_place,
            place_kind=current_kind,
            records=prior_records,
            last_here=last_here,
            previous_conversation=previous_conversation,
            psi_abs=dynamics_view.psi_abs,
            omega=dynamics_view.omega,
            silence_seconds=dynamics_view.dt_seconds if dynamics_view.silence_measured else None,
        )
        where = perspective_line(
            now,
            self.memory.timezone_name,
            place=current_place,
            source=source,
            last_here=last_here,
        )
        history = self.memory.list_messages(session_id)
        self.memory.add_record(
            session_id=session_id,
            kind="message",
            role="user",
            content=user_text,
            source="user",
            identity_version=self.identity.id,
            place=current_place,
            place_kind=current_kind,
        )
        messages = []
        for item in history:
            messages.append({
                "role": item["role"],
                "content": render_memory_line(
                    item["content"],
                    created_at=parse_timestamp(item["created_at"]),
                    now=now,
                    place=item.get("place"),
                    salience=float(item["salience"]),
                ),
            })
        messages.append({"role": "user", "content": user_text})
        instructions = (
            self.instructions()
            + "\n\nClock (factual, from this process clock, not inferred; "
            + "place is only what was stated or passed in):\n"
            + where
            + "\n"
            + clock_line
            + "\n"
            + dynamics_view.context
            + "\n"
            + self_model
        )
        memory_block = self._other_memories(
            user_id,
            session_id,
            now,
            current_place=current_place,
            current_place_kind=current_kind,
        )
        if memory_block:
            instructions += "\n\n" + memory_block
        common = {
            "session_id": session_id,
            "identity_version": self.identity.id,
            "provider": self.provider.name,
        }
        try:
            result = self.provider.complete(
                instructions=instructions,
                messages=messages,
                tools=self.tools.specs(),
            )
        except MissingCredentialError as exc:
            self.audit.append("provider_unavailable", {**common, "env_name": exc.env_name})
            self._advance()
            return TurnResult(
                ok=False,
                session_id=session_id,
                reply=str(exc),
                identity_version=self.identity.id,
                provider=self.provider.name,
                error=exc.env_name,
                embodied_frame=self_model,
                step_index=dynamics_view.step_index,
                psi_abs=dynamics_view.psi_abs,
                omega=dynamics_view.omega,
                silence_seconds=dynamics_view.dt_seconds if dynamics_view.silence_measured else None,
                silence_measured=dynamics_view.silence_measured,
            )
        notes = []
        for call in result.tool_calls:
            tool_result = self.tools.call(call.name, call.arguments, call.approval_code)
            if tool_result.ok:
                notes.append(f"[tool {call.name}] {tool_result.output}")
            else:
                notes.append(f"[tool {call.name} refused] {tool_result.error}")
            self.audit.append(
                "tool_call",
                {**common, "tool": call.name, "ok": tool_result.ok},
            )
        reply = result.text if not notes else result.text + "\n" + "\n".join(notes)
        self.memory.add_record(
            session_id=session_id,
            kind="message",
            role="assistant",
            content=reply,
            source=self.provider.name,
            identity_version=self.identity.id,
            place=current_place,
            place_kind=current_kind,
        )
        self.audit.append("turn", {**common, "model": result.model, "ok": True})
        self._advance()
        return TurnResult(
            ok=True,
            session_id=session_id,
            reply=reply,
            identity_version=self.identity.id,
            provider=self.provider.name,
            embodied_frame=self_model,
            step_index=dynamics_view.step_index,
            psi_abs=dynamics_view.psi_abs,
            omega=dynamics_view.omega,
            silence_seconds=dynamics_view.dt_seconds if dynamics_view.silence_measured else None,
            silence_measured=dynamics_view.silence_measured,
        )

    def apply_place(
        self,
        session_id: str,
        user_text: str,
        place: str | None,
        place_kind: str | None,
    ) -> tuple[str | None, str | None, str | None]:
        """Keep a place only when this turn passes one in or the text states one."""
        session = self.memory.get_session(session_id)
        current_place = session.get("current_place")
        current_kind = session.get("current_place_kind")
        source = session.get("current_place_source")
        if place is not None:
            current_place, current_kind = resolve_explicit_place(place, place_kind)
            source = "explicit"
            self.memory.set_session_place(session_id, current_place, current_kind, source)
        else:
            stated = extract_stated_place(user_text)
            if stated is not None:
                current_place, current_kind = stated
                source = "stated"
                self.memory.set_session_place(session_id, current_place, current_kind, source)
        return current_place, current_kind, source

    def _dynamics_signals(
        self,
        user_text: str,
        records: list[dict],
        previous_conversation,
        now,
        place: str | None,
        place_kind: str | None,
    ) -> dict:
        recent = [row for row in records if row.get("salience") is not None][-5:]
        if recent:
            mean = sum(float(row["salience"]) for row in recent) / len(recent)
            memory_signal = max(-1.0, min(1.0, (mean - 0.35) / 0.65))
        else:
            memory_signal = 0.0
        if previous_conversation is None:
            gap_days = 0.0
        else:
            gap_days = max(0.0, (now - previous_conversation).total_seconds() / 86400.0)
        place_match = 0.0
        if place and str(place).strip():
            target = normalize_place(str(place))
            same = False
            same_kind = False
            for row in records:
                if not row.get("place"):
                    continue
                if normalize_place(str(row["place"])) == target:
                    same = True
                elif place_kind and row.get("place_kind") == place_kind:
                    same_kind = True
            if same:
                place_match = 1.0
            elif same_kind:
                place_match = 0.5
        return {
            "text": user_text,
            "memory_signal": memory_signal,
            "gap_days": gap_days,
            "place_match": place_match,
            "user_present": True,
        }

    def _other_memories(
        self,
        user_id: str,
        session_id: str,
        now,
        *,
        current_place: str | None,
        current_place_kind: str | None,
    ) -> str:
        """Rank records from other sessions and mark the ones placed in the prompt.

        The live transcript stays in chronological order and is not a recall.
        Recalling restarts the decay clock only for rows this block quotes.
        """
        ranked = [
            item
            for item in self.memory.rank(
                user_id=user_id,
                now=now,
                current_place=current_place,
                current_place_kind=current_place_kind,
            )
            if item.get("session_id") != session_id
        ][:5]
        if not ranked:
            return ""
        lines = [
            "Memory context (time-weighted retrieval of other stored records; "
            "older low-salience lines are shortened; a place is shown only if it was stored):"
        ]
        for item in ranked:
            shown = render_memory_line(
                item["content"],
                created_at=parse_timestamp(item["created_at"]),
                now=now,
                place=item.get("place"),
                salience=float(item["salience"]),
            )
            self.memory.mark_recalled(item["id"], now=now)
            lines.append(f"- {shown}")
        return "\n".join(lines)

    def _advance(self) -> None:
        self.state.advance(
            head_hash=self.audit.head_hash,
            event_count=self.audit.count,
            identity_version=self.identity.id,
        )
