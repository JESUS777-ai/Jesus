"""Adapter exposing the supplied Eva past-maximum router to the HTTP service."""
from __future__ import annotations

from typing import Any
from threading import RLock

from .eva_router_past_maximum import Agent, ConsistencyVector, EvaRouterPastMaximum


def _noop(_state: dict[str, Any]) -> None:
    # The selected specialist context is sent to Grok; local agents are routing profiles.
    return None


_AGENTS = [
    Agent("qec", "Quantum error correction", _noop,
          ["qec", "decoder", "union-find", "mwpm", "belief", "gnn", "neural", "surface code", "syndrome"]),
    Agent("coder", "Software engineering", _noop,
          ["code", "python", "implement", "debug", "typescript", "test", "api", "deploy"]),
    Agent("researcher", "Research and evidence", _noop,
          ["research", "paper", "find", "source", "evidence", "compare", "latest", "citation"]),
    Agent("writer", "Writing and explanation", _noop,
          ["write", "summary", "explain", "rewrite", "draft", "document"]),
    Agent("reanchor", "Consistency re-anchoring", _noop, []),
]

# Stateful balancing statistics intentionally live for this process lifetime.
# Multi-worker deployments have independent router state; use one worker unless
# shared state is added deliberately.
_ROUTER = EvaRouterPastMaximum(_AGENTS, top_k=2, aux_window=64,
                               aux_alpha=0.01, bias_update_rate=0.01,
                               consistency_threshold=0.75)
_ROUTER_LOCK = RLock()


def route_query(query: str, top_k: int = 2, consistency: float = 1.0) -> dict[str, Any]:
    """Route through Eva's supplied balancing algorithm and return its telemetry."""
    cv = ConsistencyVector(consistency, consistency, consistency)
    # Protect mutable top_k and rolling balancing state across concurrent API requests.
    with _ROUTER_LOCK:
        _ROUTER.top_k = top_k
        selected = _ROUTER.route({"query": query}, cv)
        names = [agent.name for agent in selected]
        profiles = {agent.name: agent for agent in _AGENTS}
        metrics = {
            "load": {key: round(value, 4) for key, value in _ROUTER.load.items()},
            "ds_bias": {key: round(value, 4) for key, value in _ROUTER.ds_bias.bias.items()},
            "global_aux": round(_ROUTER.last_aux, 6),
            "consistency": round(cv.score, 3),
            "total_steps": _ROUTER.total_steps,
        }
    return {
        "selected_specialists": names,
        "specialist_context": [
            {
                "name": profiles[name].name,
                "description": profiles[name].description,
                "instruction": (
                    "Apply quantum error-correction expertise; distinguish established results from hypotheses."
                    if name == "qec" else
                    "Prioritize correct, secure, testable implementation details."
                    if name == "coder" else
                    "Separate source-supported facts from inference and identify missing evidence."
                    if name == "researcher" else
                    "Produce clear, structured prose appropriate to the requested audience."
                    if name == "writer" else
                    "Pause specialist execution and re-anchor the request to explicit, verifiable context."
                ),
            }
            for name in names
        ],
        "router": "eva-past-maximum-v1",
        "routing_metrics": metrics,
    }
