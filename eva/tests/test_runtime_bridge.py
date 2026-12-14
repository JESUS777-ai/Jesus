"""The HTTP bridge, the website proxy, and the bot CLI. No live deploy."""
from __future__ import annotations

import json
import socket
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from eva.audit.log import AuditLog
from eva.bridge.http import make_server
from eva.db import connect
from eva.dynamics.model import DynamicsStore
from eva.__main__ import main

ROOT = Path(__file__).resolve().parents[2]
TOKEN = "runtime-token-test-value-0123456789"
PLANTED_KEY = "sk-planted-openai-secret-value"


def _request(server, path, body=None, token=None):
    url = f"http://127.0.0.1:{server.server_address[1]}{path}"
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {}
    if token:
        headers["Authorization"] = "Bearer " + token
    if data is not None:
        headers["Content-Type"] = "application/json"
    method = "POST" if data is not None else "GET"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8")


def _serve(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return thread


def test_auth_is_required_and_secrets_stay_out_of_responses(tmp_path, monkeypatch):
    monkeypatch.setenv("EVA_RUNTIME_TOKEN", TOKEN)
    monkeypatch.setenv("OPENAI_API_KEY", PLANTED_KEY)
    monkeypatch.setenv("EVA_PROVIDER", "mock")
    monkeypatch.setenv("EVA_RUNTIME_RATE_PER_MINUTE", "30")
    server = make_server("127.0.0.1", 0, tmp_path)
    _serve(server)
    try:
        status, body = _request(server, "/health")
        assert status == 200
        assert json.loads(body) == {"ok": True}
        status, body = _request(server, "/chat", {"message": "hello"})
        assert status == 401
        status, body = _request(server, "/state")
        assert status == 401
        status, body = _request(server, "/chat", {"message": "hello"}, token="wrong-token-value")
        assert status == 401
        status, body = _request(server, "/chat", {"message": "hello from megan"}, token=TOKEN)
        assert status == 200
        payload = json.loads(body)
        assert payload["reply"].startswith("[mock]")
        assert "embodied_frame" in payload and "no physical body" in payload["embodied_frame"]
        assert payload["step_index"] == 1
        assert "psi_abs" in payload["aura"]
        status, state_body = _request(server, "/state", token=TOKEN)
        assert status == 200
        state = json.loads(state_body)
        assert set(state) == {"psi_abs", "omega", "last_step_at", "memory_count"}
        assert state["memory_count"] == 2
        assert "hello from megan" not in state_body
        combined = body + state_body + "\n".join(server.access_log)
        assert TOKEN not in combined
        assert PLANTED_KEY not in combined
        assert "hello from megan" not in "\n".join(server.access_log)
    finally:
        server.shutdown()
        server.server_close()


def test_dev_loopback_starts_without_a_token_and_a_public_bind_does_not(tmp_path, monkeypatch):
    monkeypatch.delenv("EVA_RUNTIME_TOKEN", raising=False)
    monkeypatch.setenv("EVA_PROVIDER", "mock")
    with pytest.raises(SystemExit):
        make_server("0.0.0.0", 0, tmp_path)
    with pytest.raises(SystemExit):
        make_server("127.0.0.1", 0, tmp_path, dev=False)
    server = make_server("127.0.0.1", 0, tmp_path, dev=True)
    _serve(server)
    try:
        status, body = _request(server, "/chat", {"message": "hello"})
        assert status == 200
        assert TOKEN not in body
    finally:
        server.shutdown()
        server.server_close()


def test_rate_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("EVA_RUNTIME_TOKEN", TOKEN)
    monkeypatch.setenv("EVA_PROVIDER", "mock")
    monkeypatch.setenv("EVA_RUNTIME_RATE_PER_MINUTE", "2")
    server = make_server("127.0.0.1", 0, tmp_path)
    _serve(server)
    try:
        assert _request(server, "/chat", {"message": "one"}, token=TOKEN)[0] == 200
        assert _request(server, "/chat", {"message": "two"}, token=TOKEN)[0] == 200
        status, body = _request(server, "/chat", {"message": "three"}, token=TOKEN)
        assert status == 429
        assert TOKEN not in body
    finally:
        server.shutdown()
        server.server_close()


def test_context_and_remember_do_not_touch_the_network(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("OPENAI_API_KEY", PLANTED_KEY)

    def refuse(*_args, **_kwargs):
        raise AssertionError("network")

    monkeypatch.setattr(socket, "create_connection", refuse)
    code = main(
        [
            "remember",
            "--data-dir",
            str(tmp_path),
            "--role",
            "user",
            "--content",
            "prayer beside the water",
            "--place",
            "the lake",
        ]
    )
    assert code == 0
    remembered = capsys.readouterr().out
    assert "salience=0.85" in remembered
    assert "place=the lake" in remembered
    assert PLANTED_KEY not in remembered
    code = main(["context", "--data-dir", str(tmp_path), "--message", "prayer", "--json"])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert "no physical body" in payload["embodied_frame"]
    assert payload["memories"][0]["place"] == "the lake"
    assert "prayer" in payload["memories"][0]["line"]
    assert "psi_abs" in payload and "omega" in payload and "silence" in payload
    assert PLANTED_KEY not in json.dumps(payload)
    audit = AuditLog(tmp_path / "audit.jsonl")
    audit.verify()
    text = audit.text()
    assert "remember" in text
    assert "prayer beside the water" not in text
    assert PLANTED_KEY not in text
    code = main(["context", "--data-dir", str(tmp_path), "--message", "again"])
    assert code == 0
    printed = capsys.readouterr().out
    assert "Embodied self" in printed
    assert "silence=" in printed
    assert "not measured" not in printed.split("State", 1)[1]


def test_write_lock_waits_for_the_other_holder(tmp_path):
    path = tmp_path / "memory.sqlite"
    store = DynamicsStore(path)
    store.close()
    holder = connect(path)
    holder.execute("BEGIN IMMEDIATE")
    started = threading.Event()
    finished = threading.Event()
    errors = []

    def writer():
        try:
            other = DynamicsStore(path)
            started.set()
            other.advance()
            other.close()
        except Exception as exc:  # pragma: no cover - failure path
            errors.append(exc)
            started.set()
        finally:
            finished.set()

    thread = threading.Thread(target=writer)
    thread.start()
    assert started.wait(2)
    assert finished.wait(0.2) is False
    holder.execute("COMMIT")
    holder.close()
    assert finished.wait(5)
    thread.join(1)
    assert errors == []


def test_website_proxy_keeps_the_token_on_the_server():
    page = (ROOT / "src/app/eva/page.tsx").read_text(encoding="utf-8")
    route = (ROOT / "src/app/api/eva/route.ts").read_text(encoding="utf-8")
    lib = (ROOT / "src/lib/eva/bridge.ts").read_text(encoding="utf-8")
    assert "EVA_RUNTIME_TOKEN" not in page
    assert "geolocation" not in page.lower()
    assert "analytics" not in page.lower()
    assert "runtimeChatRequest" in route
    assert "httpOnly: true" in route
    assert "EVA_RUNTIME_TOKEN" in lib
    assert 'authorization: "Bearer "' in lib
    assert "token:" not in route
