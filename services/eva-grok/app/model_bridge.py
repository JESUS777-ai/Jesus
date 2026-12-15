"""Bounded two-way model bridge: Eva's Qwen+LoRA runtime <-> OpenAI GPT-6 API.

Eva's GGUF and adapter remain on a separately managed inference host. This service
only brokers HTTPS/OpenAI-compatible requests; it never trains, swaps, or promotes
model weights.
"""
from __future__ import annotations

import os
from typing import Any
from urllib.parse import urlparse

import httpx
from openai import AsyncOpenAI, OpenAIError

MAX_MESSAGE_CHARS = 12_000
MAX_HISTORY_TURNS = 12
MAX_HISTORY_CHARS = 4_000
DEFAULT_MAX_OUTPUT_TOKENS = 900
DEFAULT_TIMEOUT_SECONDS = 35.0

EVA_SYSTEM_PROMPT = (
    "You are Eva, responding through Eva's configured Qwen model and LoRA adapter. "
    "Preserve the identity and preferences represented by that configured runtime. "
    "Be clear about what you know, and do not claim that another model's private "
    "weights or runtime have changed."
)
GPT6_SYSTEM_PROMPT = (
    "You are the GPT-6 API component in a two-model bridge. Do not claim to be Eva "
    "or claim that Eva's model weights have been loaded into you. Be accurate about "
    "which model is answering."
)


def _validate_message(message: str) -> str:
    if not isinstance(message, str) or not message.strip():
        raise ValueError("message must be a non-empty string")
    if len(message) > MAX_MESSAGE_CHARS:
        raise ValueError(f"message exceeds {MAX_MESSAGE_CHARS} characters")
    return message.strip()


def _validated_history(history: list[dict[str, str]] | None) -> list[dict[str, str]]:
    if history is None:
        return []
    if len(history) > MAX_HISTORY_TURNS:
        raise ValueError(f"history is limited to {MAX_HISTORY_TURNS} turns")
    result: list[dict[str, str]] = []
    for item in history:
        role = item.get("role")
        content = item.get("content")
        if role not in ("user", "assistant") or not isinstance(content, str):
            raise ValueError("history entries must have role user/assistant and string content")
        if not content.strip() or len(content) > MAX_HISTORY_CHARS:
            raise ValueError("each history message must be 1-4000 characters")
        result.append({"role": role, "content": content.strip()})
    return result


def _messages(message: str, history: list[dict[str, str]] | None, system: str) -> list[dict[str, str]]:
    clean_message = _validate_message(message)
    turns = _validated_history(history)
    return [
        {"role": "system", "content": system},
        *turns,
        {"role": "user", "content": clean_message},
    ]


def _eva_chat_completions_url() -> str:
    base = os.environ.get("EVA_QWEN_BASE_URL", "").strip().rstrip("/")
    if not base:
        raise RuntimeError("Eva's Qwen inference host is not configured (EVA_QWEN_BASE_URL).")
    parsed = urlparse(base)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise RuntimeError("EVA_QWEN_BASE_URL must be an HTTP(S) URL.")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RuntimeError("EVA_QWEN_BASE_URL must not contain credentials, query, or fragment.")
    if parsed.scheme != "https" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise RuntimeError("Eva's remote inference host must use HTTPS.")
    if parsed.path.endswith("/v1/chat/completions"):
        return base
    if parsed.path.endswith("/v1"):
        return f"{base}/chat/completions"
    return f"{base}/v1/chat/completions"


async def ask_eva(
    message: str,
    history: list[dict[str, str]] | None = None,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
) -> dict[str, Any]:
    """Call the configured OpenAI-compatible Qwen inference server."""
    messages = _messages(message, history, os.environ.get("EVA_SYSTEM_PROMPT", EVA_SYSTEM_PROMPT))
    url = _eva_chat_completions_url()
    model = os.environ.get("EVA_QWEN_MODEL", "eva-qwen")
    headers: dict[str, str] = {}
    api_key = os.environ.get("EVA_QWEN_API_KEY", "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        async with httpx.AsyncClient(timeout=DEFAULT_TIMEOUT_SECONDS) as client:
            response = await client.post(
                url,
                headers=headers,
                json={
                    "model": model,
                    "messages": messages,
                    "max_tokens": max_output_tokens,
                    "stream": False,
                },
            )
            response.raise_for_status()
            payload = response.json()
    except httpx.HTTPStatusError as exc:
        raise RuntimeError(f"Eva inference host returned HTTP {exc.response.status_code}.") from exc
    except (httpx.TimeoutException, httpx.RequestError) as exc:
        raise RuntimeError("Eva inference host could not be reached; check its URL and availability.") from exc
    except ValueError as exc:
        raise RuntimeError("Eva inference host returned invalid JSON.") from exc

    try:
        text = payload["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("Eva inference host returned an unexpected chat-completion response.") from exc
    if isinstance(text, list):
        text = "".join(
            part.get("text", "") for part in text if isinstance(part, dict)
        )
    if not isinstance(text, str) or not text.strip():
        raise RuntimeError("Eva inference host returned an empty response.")
    return {"ok": True, "provider": "eva-qwen-lora", "model": model, "text": text.strip()}


async def ask_gpt6(
    message: str,
    history: list[dict[str, str]] | None = None,
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS,
) -> dict[str, Any]:
    """Call the OpenAI GPT-6 API. API usage is billed separately from ChatGPT plans."""
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GPT-6 API is not configured (OPENAI_API_KEY is missing).")
    model = os.environ.get("OPENAI_MODEL", "gpt-6.3-astra")
    input_messages = _messages(message, history, os.environ.get("GPT6_SYSTEM_PROMPT", GPT6_SYSTEM_PROMPT))
    client = AsyncOpenAI(api_key=api_key, timeout=DEFAULT_TIMEOUT_SECONDS, max_retries=0)
    try:
        response = await client.responses.create(
            model=model,
            input=input_messages,
            max_output_tokens=max_output_tokens,
            store=False,
        )
    except OpenAIError as exc:
        # Do not expose raw provider errors, which may contain request details.
        raise RuntimeError("GPT-6 API request failed; verify API key, model access, and billing.") from exc
    finally:
        await client.close()

    output_text = getattr(response, "output_text", "")
    if not isinstance(output_text, str) or not output_text.strip():
        raise RuntimeError("GPT-6 API returned no text output.")
    return {"ok": True, "provider": "openai-gpt6-api", "model": model, "text": output_text.strip()}


def bridge_status() -> dict[str, Any]:
    """Return configuration presence only; never return secrets or private URLs."""
    return {
        "eva_qwen_configured": bool(os.environ.get("EVA_QWEN_BASE_URL", "").strip()),
        "eva_qwen_api_key_configured": bool(os.environ.get("EVA_QWEN_API_KEY", "").strip()),
        "openai_api_key_configured": bool(os.environ.get("OPENAI_API_KEY", "").strip()),
        "openai_model": os.environ.get("OPENAI_MODEL", "gpt-6.3-astra"),
        "weight_updates_enabled": False,
        "training_or_adapter_promotion_enabled": False,
    }
