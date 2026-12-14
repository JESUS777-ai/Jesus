"""Deterministic provider for tests and offline use. It never opens a socket."""
from __future__ import annotations

from .base import ProviderResult


class MockProvider:
    name = "mock"

    def __init__(self, reply: str | None = None) -> None:
        self.reply = reply
        self.calls: list[dict] = []

    def complete(
        self,
        *,
        instructions: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> ProviderResult:
        self.calls.append(
            {"instructions": instructions, "messages": list(messages), "tools": tools}
        )
        last_user = ""
        for message in reversed(messages):
            if message.get("role") == "user":
                last_user = str(message.get("content", ""))
                break
        text = self.reply if self.reply is not None else f"[mock] {last_user}"
        return ProviderResult(text=text, model="mock-1")
