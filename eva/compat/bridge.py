"""Read the three surviving prompts out of the untouched source files.

This module does not import or modify route.ts, grok_client.py, or mcp_server.py.
It only compares their prompt text to the copies under eva/identity/texts/recovered.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path

LOCKED_SHA256 = {
    "src/app/api/chat/route.ts": "f0681665808c2804664cb1c2edf848f9b715a0b745e734460cd88f6dc195daeb",
    "services/eva-grok/app/grok_client.py": "3931de2e6d53d429f0dc1d1200d972e128153a53031fbc45a6035a13e46e6923",
    "services/eva-grok/app/mcp_server.py": "6e93c4538f03187f71fd246a9192d73671544ce205cc068e4714b26738d4c08a",
}

PRESERVED = {
    "r1": "recovered/r1-coordinator-system-prompt.txt",
    "r2": "recovered/r2-eva-grok-instructions.txt",
    "r3": "recovered/r3-mcp-bounded-interface.txt",
}


def repo_root_from_here() -> Path:
    return Path(__file__).resolve().parents[2]


def skip_template(text: str, opening: int) -> tuple[str, int]:
    """Return the body of a template literal whose opening backtick is at `opening`."""
    if text[opening] != "`":
        raise ValueError("expected a template literal")
    index = opening + 1
    start = index
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == "`":
            return text[start:index], index + 1
        if char == "$" and text[index : index + 2] == "${":
            index += 2
            depth = 1
            while index < len(text) and depth:
                char = text[index]
                if char == "\\":
                    index += 2
                    continue
                if char == "`":
                    _, index = skip_template(text, index)
                    continue
                if char == "{":
                    depth += 1
                    index += 1
                elif char == "}":
                    depth -= 1
                    index += 1
                else:
                    index += 1
            continue
        index += 1
    raise ValueError("unclosed template literal")


def extract_coordinator_prompt(source: str) -> str:
    marker = "const SYSTEM_PROMPT = `"
    at = source.find(marker)
    if at < 0:
        raise ValueError("SYSTEM_PROMPT not found")
    body, _end = skip_template(source, source.find("`", at))
    return body


def extract_grok_instructions(source: str) -> str:
    """Static instruction prefix, before the interpolated routing context."""
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(target, ast.Name) and target.id == "instructions" for target in node.targets):
            continue
        value = node.value
        if not isinstance(value, ast.JoinedStr):
            raise ValueError("instructions assignment was not a joined string")
        parts: list[str] = []
        for piece in value.values:
            if isinstance(piece, ast.Constant) and isinstance(piece.value, str):
                parts.append(piece.value)
            else:
                break
        return "".join(parts)
    raise ValueError("instructions assignment not found")


def extract_mcp_instructions(source: str) -> str:
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        for keyword in node.keywords:
            if keyword.arg != "instructions":
                continue
            if isinstance(keyword.value, ast.Constant) and isinstance(keyword.value.value, str):
                return keyword.value.value
    raise ValueError("MCP instructions not found")


def source_hashes(root: Path | None = None) -> dict[str, str]:
    root = root or repo_root_from_here()
    found = {}
    for relative in LOCKED_SHA256:
        digest = hashlib.sha256((root / relative).read_bytes()).hexdigest()
        found[relative] = digest
    return found


def prompts_match_preserved(root: Path | None = None) -> dict[str, bool]:
    root = root or repo_root_from_here()
    texts = root / "eva" / "identity" / "texts"
    extracted = {
        "r1": extract_coordinator_prompt((root / "src/app/api/chat/route.ts").read_text(encoding="utf-8")),
        "r2": extract_grok_instructions((root / "services/eva-grok/app/grok_client.py").read_text(encoding="utf-8")),
        "r3": extract_mcp_instructions((root / "services/eva-grok/app/mcp_server.py").read_text(encoding="utf-8")),
    }
    result = {}
    for key, relative in PRESERVED.items():
        saved = (texts / relative).read_text(encoding="utf-8")
        # Preserved files end with a single trailing newline for editors.
        result[key] = saved == extracted[key] or saved == extracted[key] + "\n" or saved.rstrip("\n") == extracted[key]
    return result
