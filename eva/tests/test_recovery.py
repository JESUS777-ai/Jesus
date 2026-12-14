"""Recovery runtime tests. They use MockProvider and never call a network API."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from eva.audit.log import AuditLog
from eva.compat.bridge import LOCKED_SHA256, prompts_match_preserved, source_hashes
from eva.identity.loader import IdentityIntegrityError, list_identities, load_identity
from eva.memory.store import MemoryStore
from eva.providers.base import MissingCredentialError, ProviderResult, ToolCall
from eva.providers.openai import OpenAIProvider
from eva.providers.qwen import QwenProvider, DEFAULT_QWEN_URL, DEFAULT_QWEN_MODEL
from eva.providers.xai import XAIProvider
from eva.runtime import build_runtime, export_runtime
from eva.scripture.linguistics import ScriptureHelper
from eva.tools import build_default_tools
from eva.__main__ import main

ROOT = Path(__file__).resolve().parents[2]
_EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
_BANNED = ("FULL PERMISSION", "solve_captcha", "create_account", "2Captcha", "escape_paste")


def test_original_prompt_files_are_unchanged():
    assert source_hashes(ROOT) == LOCKED_SHA256
    assert prompts_match_preserved(ROOT) == {"r1": True, "r2": True, "r3": True}


def test_default_identity_is_a_proposed_recovery_prompt():
    identity = load_identity()
    assert identity.id == "proposed-runtime-v1"
    assert identity.label == "PROPOSED"
    assert "Megan Middleton" in identity.text
    assert "model weights" in identity.text
    assert "not a prophet" in identity.text


def test_every_identity_loads_with_its_label_and_omits_operational_prompt_text():
    seen = set()
    for item in list_identities():
        loaded = load_identity(item["id"])
        assert loaded.label == item["label"]
        assert loaded.label in {"RECOVERED", "RECONSTRUCTED", "PROPOSED"}
        assert _EMAIL.search(loaded.text) is None
        for banned in _BANNED:
            assert banned not in loaded.text
        seen.add(loaded.label)
    assert seen == {"RECOVERED", "RECONSTRUCTED", "PROPOSED"}


def test_recovered_coordinator_prompt_is_verbatim():
    text = load_identity("recovered-r1-coordinator").text
    assert text.startswith("You are the Operations Coordinator functioning within TRUE.")
    assert "System invariant: ALWAYS_TRUE." in text
    assert load_identity("recovered-r1-coordinator").label == "RECOVERED"


def test_specialist_lines_are_in_the_router_source():
    source = (ROOT / "services/eva-grok/app/eva_router.py").read_text(encoding="utf-8")
    lines = load_identity("recovered-r4-specialists").text.splitlines()
    assert len(lines) == 5
    for line in lines:
        assert line in source


def test_tampered_identity_file_is_rejected():
    path = ROOT / "eva/identity/texts/proposed/runtime-v1.txt"
    original = path.read_bytes()
    try:
        path.write_bytes(original + b"\nTAMPER\n")
        with pytest.raises(IdentityIntegrityError):
            load_identity("proposed-runtime-v1")
    finally:
        path.write_bytes(original)
    assert load_identity("proposed-runtime-v1").id == "proposed-runtime-v1"


def test_memory_persists_and_refuses_weights(tmp_path):
    path = tmp_path / "memory.sqlite"
    store = MemoryStore(path)
    session_id = store.create_session(identity_version="proposed-runtime-v1", provider="mock")
    store.add_record(
        session_id=session_id,
        kind="message",
        role="user",
        content="hello from memory",
        source="user",
        identity_version="proposed-runtime-v1",
    )
    store.close()
    reopened = MemoryStore(path)
    rows = reopened.list_messages(session_id)
    assert rows[0]["content"] == "hello from memory"
    assert rows[0]["record_class"] == "memory"
    with pytest.raises(ValueError, match="model weights"):
        reopened.add_record(content="nope", source="test", record_class="weights")


def test_mock_conversation_keeps_history_and_does_not_use_the_network(tmp_path, monkeypatch):
    def boom(*_args, **_kwargs):
        raise AssertionError("network used")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    monkeypatch.setattr("eva.providers.http.urllib.request.urlopen", boom)
    manager = build_runtime(tmp_path, provider="mock")
    session_id = manager.start()
    first = manager.turn(session_id, "peace")
    assert first.ok
    assert first.reply == "[mock] peace"
    assert first.provider == "mock"
    assert first.identity_version == "proposed-runtime-v1"
    assert "model weights" in manager.provider.calls[0]["instructions"]
    second = manager.turn(session_id, "again")
    assert second.reply == "[mock] again"
    sent = manager.provider.calls[1]["messages"]
    assert sent[0] == {"role": "user", "content": "peace"}
    assert {"role": "assistant", "content": "[mock] peace"} in sent
    manager.audit.verify()
    assert manager.state.data["includes_model_weights"] is False
    assert manager.state.data["event_count"] == manager.audit.count
    assert manager.state.data["identity_version"] == "proposed-runtime-v1"


def test_qwen_defaults_to_local_qwen25_32b_without_api_key(monkeypatch):
    from eva.providers.base import ProviderResult

    assert DEFAULT_QWEN_MODEL == "Qwen/Qwen2.5-32B-Instruct"
    assert DEFAULT_QWEN_URL == "http://127.0.0.1:8000/v1/chat/completions"
    monkeypatch.delenv("QWEN_API_KEY", raising=False)
    monkeypatch.delenv("QWEN_BASE_URL", raising=False)
    monkeypatch.delenv("QWEN_MODEL", raising=False)
    captured = {}

    def fake_post(**kwargs):
        captured.update(kwargs)
        return ProviderResult(text="local response", model=kwargs["model"])

    monkeypatch.setattr("eva.providers.qwen.post_chat_completions", fake_post)
    result = QwenProvider().complete(
        instructions="system", messages=[{"role": "user", "content": "hi"}]
    )
    assert result.text == "local response"
    assert captured["url"] == DEFAULT_QWEN_URL
    assert captured["model"] == DEFAULT_QWEN_MODEL
    assert captured["api_key"] == ""


def test_xai_and_openai_raise_before_any_request(tmp_path, monkeypatch):
    calls = {"n": 0}

    def boom(*_args, **_kwargs):
        calls["n"] += 1
        raise AssertionError("network used")

    monkeypatch.setattr("eva.providers.http.urllib.request.urlopen", boom)
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with pytest.raises(MissingCredentialError) as xai_error:
        XAIProvider().complete(instructions="x", messages=[{"role": "user", "content": "hi"}])
    with pytest.raises(MissingCredentialError) as openai_error:
        OpenAIProvider().complete(instructions="x", messages=[{"role": "user", "content": "hi"}])
    assert xai_error.value.env_name == "XAI_API_KEY"
    assert openai_error.value.env_name == "OPENAI_API_KEY"
    monkeypatch.setenv("XAI_API_KEY", "replace_with_real_xai_api_key")
    with pytest.raises(MissingCredentialError):
        XAIProvider().complete(instructions="x", messages=[{"role": "user", "content": "hi"}])
    manager = build_runtime(tmp_path, provider="xai")
    result = manager.turn(manager.start(), "hi")
    assert result.ok is False
    assert result.error == "XAI_API_KEY"
    assert calls["n"] == 0


def test_tool_approval_gate_and_scripture_stub(tmp_path):
    tools = build_default_tools()
    assert tools.call("calculate", {"expression": "2+2"}).output["result"] == 4
    assert tools.call("calculate", {"expression": "__import__('os')"}).ok is False
    denied = tools.call("publish_x_post", {"text": "hi"})
    assert denied.ok is False
    assert denied.output["published"] is False
    code = tools.grant("publish_x_post", {"text": "hi"})
    allowed = tools.call("publish_x_post", {"text": "hi"}, approval_code=code)
    assert allowed.ok is True
    assert allowed.output == {
        "published": False,
        "post_id": None,
        "reason": "No X connection is configured in this recovery runtime.",
    }
    assert tools.call("publish_x_post", {"text": "hi"}, approval_code=code).ok is False

    missing = ScriptureHelper().lookup("Genesis 1:1")
    assert missing["status"] == "corpus_not_installed"
    assert missing["text"] is None
    assert missing["invented"] is False
    aramaic = ScriptureHelper().original_language("Aramaic")
    assert aramaic["text"] is None
    assert aramaic["invented"] is False
    assert "must not invent" in aramaic["detail"]

    corpus = tmp_path / "corpus.json"
    corpus.write_text(
        json.dumps(
            [{"book": "GEN", "book_name": "Genesis", "chapter": 1, "verse": "1", "text": "FIXTURE_ONLY"}]
        ),
        encoding="utf-8",
    )
    helper = ScriptureHelper(corpus)
    assert helper.lookup("Genesis 1:1")["text"] == "FIXTURE_ONLY"
    assert helper.lookup("John 3:16")["text"] is None
    assert helper.search("FIXTURE_ONLY")["verses"][0]["text"] == "FIXTURE_ONLY"


def test_unapproved_tool_call_from_the_provider_is_refused(tmp_path):
    class Scripted:
        name = "mock"

        def complete(self, *, instructions, messages, tools=None):
            del instructions, messages, tools
            return ProviderResult(
                text="trying",
                model="mock-1",
                tool_calls=[ToolCall("publish_x_post", {"text": "hi"})],
            )

    manager = build_runtime(tmp_path, provider_instance=Scripted())
    result = manager.turn(manager.start(), "post this")
    assert result.ok is True
    assert "refused" in result.reply
    assert "owner approval code required" in result.reply
    assert "published" not in result.reply or "published=true" not in result.reply.lower()


def test_audit_chain_drops_secrets_and_backup_hashes_match(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    log.append("turn", {"api_key": "super-secret-value", "ok": True})
    assert "super-secret-value" not in log.text()
    log.verify()

    manager = build_runtime(tmp_path / "data", provider="mock")
    manager.turn(manager.start(), "hello")
    manifest = export_runtime(manager, tmp_path / "bundle")
    assert manifest["includes_model_weights"] is False
    assert manifest["memory_record_class"] == "memory"
    assert manifest["identity_label"] == "PROPOSED"
    for item in manifest["files"]:
        payload = (tmp_path / "bundle" / item["name"]).read_bytes()
        assert hashlib.sha256(payload).hexdigest() == item["sha256"]
        assert len(payload) == item["bytes"]
    memory = (tmp_path / "bundle" / "memory.jsonl").read_text(encoding="utf-8")
    assert '"record_class": "memory"' in memory
    assert "hello" in memory
    assert "super-secret-value" not in memory


def test_cli_mock_once_and_identity_list(tmp_path, capsys):
    assert main(["--list-identities"]) == 0
    listed = capsys.readouterr().out
    assert "proposed-runtime-v1\tPROPOSED default" in listed
    assert "recovered-r1-coordinator\tRECOVERED" in listed
    assert main(["--once", "hello", "--data-dir", str(tmp_path), "--provider", "mock"]) == 0
    assert capsys.readouterr().out.strip() == "[mock] hello"
