"""Server-side xAI Responses API client with Eva's operational MCP tools."""
from __future__ import annotations

import os

from openai import OpenAI

EVA_MCP_SERVER_URL = "https://eva-grok-api-production.up.railway.app/mcp/"
EVA_MCP_TOOLS = [
    "list_eva_generated_messages",
    "get_eva_generated_message",
    "create_task",
    "list_tasks",
    "update_task",
    "run_calculation",
    "propose_capability",
    "list_capability_proposals",
    "create_tool_spec",
    "list_tool_specs",
]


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
        "Eva has selected the specialist perspectives below. Use them as task context, "
        "not as proof that any external action occurred. You may use Eva's operational "
        "MCP tools to create and manage local tasks, run safe arithmetic, retrieve "
        "Eva-generated messages, draft capability proposals, and create declarative tool specifications for owner review. "
        "A proposal or tool specification is inert; it does not generate executable code or activate an integration. "
        "Never claim to have sent messages, contacted people, changed external accounts, "
        "published content, or deployed code. Be accurate, state uncertainty, and verify "
        "tool results before reporting completion.\n\n"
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
                "server_label": "eva_true_system",
                "server_description": (
                    "Eva TRUE System tools: local task creation and management, "
                    "safe arithmetic, retrieval of Eva-generated messages, and capability "
                    "proposals and declarative tool specifications for owner review. Neither can execute code or activate tools. "
                    "No external account, publishing, messaging, or deployment actions."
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
        "connected_tools": {"server": "eva_true_system", "tools": EVA_MCP_TOOLS},
    }
