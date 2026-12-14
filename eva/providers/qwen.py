"""Qwen provider for a local OpenAI-compatible inference server.

Defaults to a local vLLM-style endpoint. Override QWEN_BASE_URL and QWEN_MODEL
to match Ollama, LM Studio, llama.cpp, vLLM, or another compatible server.
"""
from __future__ import annotations

import os

from .base import ProviderResult
from .http import post_chat_completions

DEFAULT_QWEN_URL = "http://127.0.0.1:8000/v1/chat/completions"
DEFAULT_QWEN_MODEL = "Qwen/Qwen2.5-32B-Instruct"


class QwenProvider:
    name = "qwen"

    def complete(
        self,
        *,
        instructions: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> ProviderResult:
        # Runtime tool hooks remain local and are not forwarded as provider tools.
        del tools
        api_key = os.environ.get("QWEN_API_KEY", "").strip()
        model = os.environ.get("QWEN_MODEL", DEFAULT_QWEN_MODEL).strip() or DEFAULT_QWEN_MODEL
        base_url = os.environ.get("QWEN_BASE_URL", DEFAULT_QWEN_URL).strip() or DEFAULT_QWEN_URL
        url = base_url.rstrip("/")
        if not url.endswith("/chat/completions"):
            url += "/chat/completions"
        return post_chat_completions(
            url=url,
            api_key=api_key,
            model=model,
            instructions=instructions,
            messages=messages,
        )
