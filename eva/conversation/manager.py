"""Conversation manager. It loads identity text, stores messages, and calls a provider."""
from __future__ import annotations

from dataclasses import dataclass

from ..audit.log import AuditLog
from ..audit.state import VersionedState
from ..conversation.boundary import RUNTIME_BOUNDARY
from ..identity.loader import Identity
from ..memory.store import MemoryStore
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

    def start(self, title: str = "") -> str:
        return self.memory.create_session(
            identity_version=self.identity.id,
            provider=self.provider.name,
            title=title,
        )

    def turn(self, session_id: str, user_text: str) -> TurnResult:
        if not isinstance(user_text, str) or not user_text.strip():
            raise ValueError("message is empty")
        self.memory.get_session(session_id)
        history = self.memory.list_messages(session_id)
        self.memory.add_record(
            session_id=session_id,
            kind="message",
            role="user",
            content=user_text,
            source="user",
            identity_version=self.identity.id,
        )
        messages = [{"role": item["role"], "content": item["content"]} for item in history]
        messages.append({"role": "user", "content": user_text})
        common = {
            "session_id": session_id,
            "identity_version": self.identity.id,
            "provider": self.provider.name,
        }
        try:
            result = self.provider.complete(
                instructions=self.instructions(),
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

    def _advance(self) -> None:
        self.state.advance(
            head_hash=self.audit.head_hash,
            event_count=self.audit.count,
            identity_version=self.identity.id,
        )
