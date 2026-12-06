"""Server-side xAI Responses API client."""
from __future__ import annotations

import os

from openai import OpenAI


def generate_with_grok(query: str, eva_context: dict) -> dict:
    api_key = os.environ.get("XAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("XAI_API_KEY is not configured on the server.")

    model = os.environ.get("XAI_MODEL", "grok-4.7").strip() or "grok-4.7"
    client = OpenAI(
        api_key=api_key,
        base_url="https://api.x.ai/v1",
        timeout=45.0,
        max_retries=1,
    )

    instructions = (
        "You are Grok, the downstream expert in an Eva-to-Grok orchestration service. "
        "Eva has already selected the specialist perspectives below. Use them as task "
        "context, not as proof that any external action occurred. Be accurate, state "
        "uncertainty, and never claim to have changed external systems.\n\n"
        f"Eva routing context:\n{eva_context!r}"
    )
    response = client.responses.create(
        model=model,
        instructions=instructions,
        input=query,
    )
    answer = getattr(response, "output_text", None)
    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("xAI returned no text output.")
    return {"model": model, "answer": answer.strip()}
