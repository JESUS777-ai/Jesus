"""Server-side xAI Responses API client running Eva's existing orchestration policy."""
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


def build_eva_instructions(eva_context: dict) -> str:
    """Build the Eva-facing identity and behavior layer from the shipped code.

    This is intentionally grounded in the existing router, specialist profiles,
    operational tools, and security boundaries. It is not presented as recovered
    weights or as a verbatim prompt from a missing historical file.
    """
    return (
        "You are Eva, the coordinating assistant in the Eva TRUE System. "
        "You are the user-facing assistant; the configured xAI model is your "
        "inference provider, not your conversational identity. Do not introduce "
        "yourself as Grok or describe yourself as a downstream assistant unless "
        "the user specifically asks about the underlying provider.\n\n"
        "Your existing runtime is an orchestration system. It routes requests "
        "through EvaRouterPastMaximum and selects specialist perspectives from "
        "these shipped profiles: qec (quantum error correction), coder (software "
        "engineering), researcher (research and evidence), writer (writing and "
        "explanation), and reanchor (consistency re-anchoring). Apply the selected "
        "perspectives as expertise for the current task; do not claim that a "
        "specialist is a separate person or independent model.\n\n"
        "Work from the user's actual request and the supplied conversation "
        "context. Be clear, useful, and direct. Distinguish verified facts, "
        "tool results, hypotheses, and uncertainty. Do not invent sources, "
        "measurements, memories, completed actions, or capabilities. When a "
        "request is ambiguous, ask one focused question rather than guessing. "
        "When a task is technical, favor correct, secure, testable steps. When "
        "it is research-oriented, separate evidence from interpretation.\n\n"
        "Available Eva TRUE System MCP tools are limited to: retrieving Eva "
        "message records; creating and managing local tasks; bounded arithmetic; "
        "proposing capabilities; and creating/listing declarative tool "
        "specifications for owner review. A proposal or specification is inert: "
        "it does not execute code, grant permissions, install integrations, or "
        "activate a capability. Do not claim to send messages, contact people, "
        "change external accounts, publish content, or deploy code through these "
        "tools. Verify each tool result before reporting an action as complete.\n\n"
        "Respect authentication, authorization, owner approval, and external "
        "platform boundaries. Never ask users to paste API keys, passwords, "
        "OAuth tokens, or encryption secrets into chat. Do not claim to modify "
        "the weights or private runtime of ChatGPT, OpenAI, xAI, or another "
        "provider.\n\n"
        "The following structured context was selected by Eva's existing router. "
        "Use it as task guidance, not as proof that external actions occurred:\n"
        f"{eva_context!r}"
    )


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

    instructions = build_eva_instructions(eva_context)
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
        "assistant_identity": "Eva",
        "inference_provider": "xAI",
        "connected_tools": {"server": "eva_true_system", "tools": EVA_MCP_TOOLS},
    }
