"""
Eva router — both balancing methods, tuned past maximum.
- Global-batch auxiliary term (Qwen-style, windowed)
- DeepSeek-style loss-free bias updates (exact sign-based)
Combined and strengthened for maximum load equalization.

Source supplied by the project owner. The orchestration adapter lives in
app/eva_router.py; this module preserves the supplied router implementation.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Dict, List, Any, Optional
from collections import deque
import random

@dataclass
class Agent:
    name: str
    description: str
    execute: Callable[[Dict[str, Any]], Any]
    tags: List[str] = field(default_factory=list)

@dataclass
class ConsistencyVector:
    voice: float = 1.0
    role: float = 1.0
    self_consistency: float = 1.0

    @property
    def score(self) -> float:
        return (self.voice + self.role + self.self_consistency) / 3.0

class GlobalBatchAuxiliary:
    def __init__(self, window_size: int = 64, alpha: float = 0.01):
        self.window_size = window_size
        self.alpha = alpha
        self.history: deque = deque(maxlen=window_size)

    def record(self, selected: List[str], scores: Dict[str, float]) -> None:
        self.history.append((selected, scores))

    def compute(self, agent_names: List[str]) -> float:
        if not self.history or not agent_names:
            return 0.0
        n = len(agent_names)
        frequency = {name: 0.0 for name in agent_names}
        probability = {name: 0.0 for name in agent_names}
        steps = len(self.history)
        for selected, scores in self.history:
            for name in selected:
                if name in frequency:
                    frequency[name] += 1.0
            for name, score in scores.items():
                if name in probability:
                    probability[name] += score
        for name in agent_names:
            frequency[name] /= steps
            probability[name] /= steps
        return self.alpha * n * sum(frequency[name] * probability[name] for name in agent_names)

class DeepSeekBias:
    def __init__(self, update_rate: float = 0.01):
        self.u = update_rate
        self.bias: Dict[str, float] = {}

    def init(self, names: List[str]) -> None:
        self.bias = {name: 0.0 for name in names}

    def update(self, load: Dict[str, float], target: float) -> None:
        for name, value in load.items():
            if name not in self.bias:
                continue
            if value > target:
                self.bias[name] -= self.u
            elif value < target:
                self.bias[name] += self.u

class EvaRouterPastMaximum:
    def __init__(self, agents: List[Agent], top_k: int = 2, aux_window: int = 64,
                 aux_alpha: float = 0.01, bias_update_rate: float = 0.01,
                 consistency_threshold: float = 0.75) -> None:
        self.agents = agents
        self.top_k = top_k
        self.consistency_threshold = consistency_threshold
        self.load: Dict[str, float] = {agent.name: 0.0 for agent in agents}
        self.total_steps = 0
        self.aux = GlobalBatchAuxiliary(aux_window, aux_alpha)
        self.ds_bias = DeepSeekBias(bias_update_rate)
        self.ds_bias.init([agent.name for agent in agents])
        self.last_aux = 0.0

    def _score(self, agent: Agent, state: Dict[str, Any], cv: ConsistencyVector) -> float:
        query = state.get("query", "").lower()
        score = sum(1.5 for tag in agent.tags if tag.lower() in query)
        score += 0.3 * cv.score
        score += 0.05 * random.random()
        return score

    def route(self, state: Dict[str, Any], cv: ConsistencyVector) -> List[Agent]:
        if cv.score < self.consistency_threshold:
            reanchor = next((agent for agent in self.agents if agent.name == "reanchor"), None)
            return [reanchor] if reanchor else []
        raw_scores: Dict[str, float] = {}
        scored = []
        for agent in self.agents:
            if agent.name == "reanchor":
                continue
            raw = self._score(agent, state, cv)
            raw_scores[agent.name] = raw
            scored.append((raw + self.ds_bias.bias.get(agent.name, 0.0), agent))
        scored.sort(key=lambda item: item[0], reverse=True)
        selected = [agent for _, agent in scored[:self.top_k]]
        self.aux.record([agent.name for agent in selected], raw_scores)
        self.last_aux = self.aux.compute([agent.name for agent in self.agents if agent.name != "reanchor"])
        self.total_steps += 1
        for agent in self.agents:
            delta = 1.0 if agent in selected else 0.0
            self.load[agent.name] = (self.load[agent.name] * (self.total_steps - 1) + delta) / self.total_steps
        active_agent_count = max(len([agent for agent in self.agents if agent.name != "reanchor"]), 1)
        target = min(self.top_k, active_agent_count) / active_agent_count
        self.ds_bias.update(self.load, target)
        return selected

    def run(self, state: Dict[str, Any], cv: Optional[ConsistencyVector] = None) -> Dict[str, Any]:
        cv = cv or ConsistencyVector()
        selected = self.route(state, cv)
        results = {agent.name: agent.execute(state) for agent in selected}
        return {
            "selected": [agent.name for agent in selected],
            "results": results,
            "load": {key: round(value, 4) for key, value in self.load.items()},
            "ds_bias": {key: round(value, 4) for key, value in self.ds_bias.bias.items()},
            "global_aux": round(self.last_aux, 6),
            "consistency": round(cv.score, 3),
        }
