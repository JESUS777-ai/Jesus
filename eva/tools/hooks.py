"""In-process tool hooks.

Outward tools do nothing unless the owner has issued a one-use approval code
for that exact call. The publish hook still reports that no X connection exists.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import time
from dataclasses import dataclass
from typing import Callable


def _digest(name: str, arguments: dict) -> str:
    body = json.dumps(arguments, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(f"{name}\n{body}".encode("utf-8")).hexdigest()


@dataclass
class ToolResult:
    ok: bool
    name: str
    output: dict
    error: str | None = None


class ToolHooks:
    def __init__(self) -> None:
        self._handlers: dict[str, dict] = {}
        self._approvals: dict[str, dict] = {}

    def register(
        self,
        name: str,
        handler: Callable[[dict], dict],
        *,
        outward: bool = False,
        description: str = "",
    ) -> None:
        self._handlers[name] = {
            "handler": handler,
            "outward": outward,
            "description": description,
        }

    def specs(self) -> list[dict]:
        return [
            {"name": name, "description": spec["description"], "outward": spec["outward"]}
            for name, spec in self._handlers.items()
        ]

    def grant(self, name: str, arguments: dict, *, ttl_seconds: int = 600) -> str:
        if name not in self._handlers:
            raise KeyError(f"Unknown tool {name}")
        if not self._handlers[name]["outward"]:
            raise ValueError(f"{name} is not an outward tool and does not need approval")
        code = secrets.token_hex(8)
        self._approvals[code] = {
            "name": name,
            "digest": _digest(name, arguments),
            "expires": time.time() + ttl_seconds,
            "used": False,
        }
        return code

    def call(self, name: str, arguments: dict | None = None, approval_code: str | None = None) -> ToolResult:
        arguments = arguments or {}
        spec = self._handlers.get(name)
        if spec is None:
            return ToolResult(ok=False, name=name, output={}, error=f"Unknown tool {name}")
        if spec["outward"]:
            refusal = self._consume_approval(name, arguments, approval_code)
            if refusal:
                return ToolResult(ok=False, name=name, output={"published": False}, error=refusal)
        try:
            output = spec["handler"](arguments)
        except ValueError as exc:
            return ToolResult(ok=False, name=name, output={}, error=str(exc))
        if not isinstance(output, dict):
            raise TypeError("Tool handlers must return a dict")
        return ToolResult(ok=True, name=name, output=output)

    def _consume_approval(self, name: str, arguments: dict, approval_code: str | None) -> str | None:
        if not approval_code:
            return "owner approval code required"
        record = self._approvals.get(approval_code)
        if record is None or record["used"] or record["expires"] < time.time():
            return "approval code is missing, used, or expired"
        if record["name"] != name or record["digest"] != _digest(name, arguments):
            return "approval code does not match this tool call"
        record["used"] = True
        return None
