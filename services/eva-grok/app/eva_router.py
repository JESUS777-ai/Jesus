"""Small, deterministic Eva routing adapter.

This module deliberately keeps routing separate from the Grok API client so
an existing Eva router can replace route_query() without changing the HTTP
contract or exposing xAI credentials.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Specialist:
    name: str
    description: str
    keywords: tuple[str, ...]
    instruction: str


SPECIALISTS = (
    Specialist(
        "qec",
        "Quantum error correction",
        ("qec", "decoder", "union-find", "surface code", "mwpm", "syndrome"),
        "Analyze quantum error-correction concepts carefully. Distinguish established results from hypotheses.",
    ),
    Specialist(
        "coder",
        "Software engineering",
        ("code", "python", "typescript", "debug", "implement", "test", "api", "deploy"),
        "Prioritize correct, secure, testable implementation details. Call out assumptions and unverified execution.",
    ),
    Specialist(
        "researcher",
        "Research and evidence",
        ("research", "paper", "source", "evidence", "compare", "latest", "citation"),
        "Separate source-supported facts from inference. State when evidence is missing or stale.",
    ),
    Specialist(
        "writer",
        "Writing and explanation",
        ("write", "draft", "rewrite", "explain", "summarize", "document"),
        "Produce clear, structured prose appropriate to the requested audience.",
    ),
)


def route_query(query: str, top_k: int = 2) -> dict:
    """Select relevant Eva specialist profiles using transparent keyword scoring."""
    normalized = query.casefold()
    scored = []
    for specialist in SPECIALISTS:
        matches = [word for word in specialist.keywords if word in normalized]
        if matches:
            scored.append((len(matches), specialist))

    scored.sort(key=lambda item: (-item[0], item[1].name))
    selected = [item[1] for item in scored[:top_k]]
    if not selected:
        selected = [SPECIALISTS[2]]  # research/evidence is the conservative default

    return {
        "selected_specialists": [item.name for item in selected],
        "specialist_context": [
            {
                "name": item.name,
                "description": item.description,
                "instruction": item.instruction,
            }
            for item in selected
        ],
        "router": "eva-keyword-router-v1",
    }
