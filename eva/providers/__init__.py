"""Model providers. MockProvider is the default and performs no network I/O."""
from .base import MissingCredentialError, ProviderResult, ToolCall
from .mock import MockProvider
from .openai import OpenAIProvider
from .xai import XAIProvider

__all__ = [
    "MissingCredentialError",
    "MockProvider",
    "OpenAIProvider",
    "ProviderResult",
    "ToolCall",
    "XAIProvider",
    "make_provider",
]


def make_provider(name: str):
    key = (name or "mock").strip().lower()
    if key == "mock":
        return MockProvider()
    if key == "xai":
        return XAIProvider()
    if key == "openai":
        return OpenAIProvider()
    raise ValueError(f"Unknown provider '{name}'. Use mock, xai, or openai.")
