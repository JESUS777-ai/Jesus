"""OpenAI chat-completions adapter. Reads OPENAI_API_KEY from the environment.

No connection to ChatGPT product history is implied. A key only authorizes
this process to call the API, which is billed separately from a ChatGPT plan.
"""
from __future__ import annotations

import os

from .base import ProviderResult, read_secret
from .http import post_chat_completions

OPENAI_CHAT_URL = "https://api.openai.com/v1/chat/completions"


class OpenAIProvider:
    name = "openai"

    def complete(
        self,
        *,
        instructions: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> ProviderResult:
        del tools
        api_key = read_secret("OPENAI_API_KEY")
        model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
        return post_chat_completions(
            url=OPENAI_CHAT_URL,
            api_key=api_key,
            model=model,
            instructions=instructions,
            messages=messages,
        )
