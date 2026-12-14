"""Minimal chat-completions POST. Used by OpenAI-compatible providers."""
from __future__ import annotations

import json
import urllib.request

from .base import ProviderResult


def post_chat_completions(
    *,
    url: str,
    api_key: str,
    model: str,
    instructions: str,
    messages: list[dict],
    timeout: float = 45.0,
) -> ProviderResult:
    """Send one chat completion. Tool hooks stay local; they are not sent here.

    The response body is not attached to errors, so a payload cannot leak back
    into logs through an exception string. Local servers may omit bearer auth.
    """
    payload = {
        "model": model,
        "messages": [{"role": "system", "content": instructions}, *messages],
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read()
    try:
        body = json.loads(raw.decode("utf-8"))
        text = body["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeError("The provider returned an unexpected payload.") from exc
    if not isinstance(text, str) or not text.strip():
        raise RuntimeError("The provider returned no text.")
    return ProviderResult(text=text.strip(), model=model)
