"""Server-side xAI Responses API client with Eva's read-only MCP tools."""
from __future__ import annotations

import os

from openai import OpenAI

EVA_MCP_SERVER_URL = "https://eva-grok-api-production.up.railway.app/mcp"
EVA_MCP_TOOLS = ["list_approved_messages", "get_approved_message"]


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
        "uncertainty, and never claim to have changed external systems. You may use "
        "the Eva Approved Messages MCP tools to retrieve only human-approved messages "
        "when they are relevant; do not imply that unapproved or unpublished messages exist.\n\n"
        f"Eva routing context:\n{eva_context!r}"
    )
    response = client.responses.create(
        model=model,
        instructions=instructions,
        input=query,
        tools=[
            {
                "type": "mcp",
                "server_url": EVA_MCP_SERVER_URL,
                "server_label": "eva_approved_messages",
                "server_description": (
                    "Read-only retrieval of human-approved Eva / TRUE System messages. "
                    "No publishing, editing, approval, sending, or broadcasting."
                ),
                "allowed_tools": EVA_MCP_TOOLS,
            }
        ],
    )
    answer = getattr(response, "output_text", None)
    if not isinstance(answer, str) or not answer.strip():
        raise RuntimeError("xAI returned no text output.")
    return {
        "model": model,
        "answer": answer.strip(),
        "connected_tools": {
            "server": "eva_approved_messages",
            "tools": EVA_MCP_TOOLS,
        },
    }
