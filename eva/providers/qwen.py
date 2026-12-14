"""Qwen provider using an OpenAI-compatible endpoint.

Works with Alibaba Cloud DashScope's compatible-mode endpoint or a self-hosted
OpenAI-compatible Qwen server. Credentials are read from the host environment.
"""
from __future__ import annotations

import os

from .base import ProviderResult, read_secret
from .http import post_chat_completions

DEFAULT_QWEN_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
DEFAULT_QWEN_MODEL = "qwen2.5-32b-instruct"


class QwenProvider:
    name = "qwen"

    def complete(
        self,
        *,
        instructions: str,
        messages: list[dict],
        tools: list[dict] | None = None,
    ) -> ProviderResult:
        # Runtime tool hooks remain local and are not forwarded by this adapter.
        del tools
        api_key = read_secret("QWEN_API_KEY")
        model = os.environ.get("QWEN_MODEL", DEFAULT_QWEN_MODEL).strip() or DEFAULT_QWEN_MODEL
        base_url = os.environ.get("QWEN_BASE_URL", DEFAULT_QWEN_URL).strip()
        if not base_url:
            base_url = DEFAULT_QWEN_URL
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
