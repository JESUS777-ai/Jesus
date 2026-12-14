"""Provider interface. Adapters read credentials from the environment only."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


class MissingCredentialError(RuntimeError):
    """Raised before any network call when a required environment variable is absent."""

    def __init__(self, env_name: str) -> None:
        super().__init__(
            f"{env_name} is not set. No request was sent. "
            "Put the value in the host environment, not in the repository."
        )
        self.env_name = env_name


@dataclass
class ToolCall:
    name: str
    arguments: dict
    approval_code: str | None = None


@dataclass
class ProviderResult:
    text: str
    model: str
    tool_calls: list[ToolCall] = field(default_factory=list)


class Provider(Protocol):
    name: str

    def complete(
        self,
        *,
        instructions: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> ProviderResult: ...


_PLACEHOLDER_PREFIXES = ("replace_", "your_", "REPLACE_")


def read_secret(env_name: str) -> str:
    """Return a non-placeholder secret from the environment, or raise before any I/O."""
    import os

    value = os.environ.get(env_name, "").strip()
    if not value or value.startswith(_PLACEHOLDER_PREFIXES):
        raise MissingCredentialError(env_name)
    return value
