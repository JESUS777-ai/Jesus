"""Conversation manager. It loads identity text, stores messages, and calls a provider."""
from __future__ import annotations

from dataclasses import dataclass

from ..audit.log import AuditLog
from ..audit.state import VersionedState
from ..conversation.boundary import RUNTIME_BOUNDARY
from ..identity.loader import Identity
from ..memory.store import LOCAL_USER, MemoryStore
from ..memory.temporal import parse_timestamp, texture_text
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
    ) -> None:
        self.provider = provider
        self.identity = identity
        self.memory = memory
        self.audit = audit
        self.state = state
        self.tools = tools

    def instructions(self) -> str:
        return RUNTIME_BOUNDARY + "\n\n" + self.identity.text

    def start(self, title: str = "", user_id: str = LOCAL_USER) -> str:
        return self.memory.create_session(
            identity_version=self.identity.id,
            provider=self.provider.name,
            title=title,
            user_id=user_id,
        )

    def turn(self, session_id: str, user_text: str) -> TurnResult:
        if not isinstance(user_text, str) or not user_text.strip():
            raise ValueError("message is empty")
        session = self.memory.get_session(session_id)
        user_id = session.get("user_id") or LOCAL_USER
        now = self.memory.now()
        clock_line = self.memory.elapsed_context(user_id, now=now)
        history = self.memory.list_messages(session_id)
        self.memory.add_record(
            session_id=session_id,
            kind="message",
            role="user",
            content=user_text,
            source="user",
            identity_version=self.identity.id,
        )
        messages = []
        for item in history:
            messages.append({
                "role": item["role"],
                "content": texture_text(
                    item["content"],
                    created_at=parse_timestamp(item["created_at"]),
                    now=now,
                    salience=float(item["salience"]),
                ),
            })
        messages.append({"role": "user", "content": user_text})
        instructions = (
            self.instructions()
            + "\n\nClock (factual, from this process clock, not inferred):\n"
            + clock_line
        )
        memory_block = self._other_memories(user_id, session_id, now)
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
        )
        self.audit.append("turn", {**common, "model": result.model, "ok": True})
        self._advance()
        return TurnResult(
            ok=True,
            session_id=session_id,
            reply=reply,
            identity_version=self.identity.id,
            provider=self.provider.name,
        )

    def _other_memories(self, user_id: str, session_id: str, now) -> str:
        """Rank records from other sessions and mark the ones placed in the prompt.

        The live transcript stays in chronological order and is not a recall.
        Recalling restarts the decay clock only for rows this block quotes.
        """
        ranked = [
            item
            for item in self.memory.rank(user_id=user_id, now=now)
            if item.get("session_id") != session_id
        ][:5]
        if not ranked:
            return ""
        lines = [
            "Memory context (time-weighted retrieval of other stored records; "
            "older low-salience lines are shortened):"
        ]
        for item in ranked:
            shown = texture_text(
                item["content"],
                created_at=parse_timestamp(item["created_at"]),
                now=now,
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
