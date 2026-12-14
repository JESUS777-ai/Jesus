"""Wire the recovery runtime. The default provider is MockProvider."""
from __future__ import annotations

import os
from pathlib import Path

from .audit.log import AuditLog
from .audit.state import VersionedState
from .backup.export import export_bundle
from .conversation.manager import ConversationManager
from .dynamics.model import DynamicsStore
from .identity.loader import load_identity
from .memory.store import MemoryStore
from .providers import make_provider
from .scripture.linguistics import ScriptureHelper
from .tools import build_default_tools


def default_data_dir() -> Path:
    override = os.environ.get("EVA_DATA_DIR", "").strip()
    if override:
        return Path(override)
    return Path.home() / ".local" / "share" / "psishift-eva"


def build_runtime(
    data_dir: Path | None = None,
    *,
    provider: str | None = None,
    identity_version: str | None = None,
    scripture_path: Path | None = None,
    provider_instance=None,
    clock=None,
    dynamics_mode: str | None = None,
) -> ConversationManager:
    directory = Path(data_dir) if data_dir is not None else default_data_dir()
    directory.mkdir(parents=True, exist_ok=True)
    chosen = provider if provider is not None else os.environ.get("EVA_PROVIDER", "mock")
    version = identity_version if identity_version is not None else os.environ.get("EVA_IDENTITY_VERSION") or None
    identity = load_identity(version)
    corpus = scripture_path
    if corpus is None:
        env_corpus = os.environ.get("EVA_SCRIPTURE_CORPUS", "").strip()
        corpus = Path(env_corpus) if env_corpus else None
    memory = MemoryStore(directory / "memory.sqlite", clock=clock)
    dynamics = DynamicsStore(memory.path, mode=dynamics_mode)
    audit = AuditLog(directory / "audit.jsonl")
    state = VersionedState(directory / "state.json", identity_version=identity.id)
    tools = build_default_tools(ScriptureHelper(corpus))
    model = provider_instance if provider_instance is not None else make_provider(chosen)
    return ConversationManager(
        provider=model,
        identity=identity,
        memory=memory,
        audit=audit,
        state=state,
        tools=tools,
        dynamics=dynamics,
    )


def export_runtime(manager: ConversationManager, dest: Path) -> dict:
    return export_bundle(
        dest,
        memory=manager.memory,
        audit=manager.audit,
        state=manager.state,
        identity=manager.identity,
    )
