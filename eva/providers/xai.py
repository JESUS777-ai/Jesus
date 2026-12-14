"""xAI / Grok adapter. This is not the FastAPI service's grok_client.

grok_client.py calls the xAI Responses API and is left unchanged. This adapter
uses the OpenAI-compatible chat-completions URL and only runs when XAI_API_KEY
is set in the environment. Nothing here is wired into the existing service.
"""
from __future__ import annotations

import os

from .base import ProviderResult, read_secret
from .http import post_chat_completions

XAI_CHAT_URL = "https://api.x.ai/v1/chat/completions"


class XAIProvider:
    name = "xai"

    def complete(
        self,
        *,
        instructions: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> ProviderResult:
        del tools  # local tool hooks are not forwarded to xAI by this adapter
        api_key = read_secret("XAI_API_KEY")
        model = os.environ.get("XAI_MODEL", "grok-4.7").strip() or "grok-4.7"
        return post_chat_completions(
            url=XAI_CHAT_URL,
            api_key=api_key,
            model=model,
            instructions=instructions,
            messages=messages,
        )
