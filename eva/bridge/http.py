"""Small HTTP server for the Eva runtime.

    python -m eva serve --data-dir /workspace/eva-live-data

The process refuses to listen without EVA_RUNTIME_TOKEN unless --dev binds
127.0.0.1. The token is compared in constant time and is not written to the log.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from ..providers.base import MissingCredentialError
from ..runtime import build_runtime

MAX_BODY = 32_000
_SECRET_ENV = ("EVA_RUNTIME_TOKEN", "OPENAI_API_KEY", "XAI_API_KEY", "QWEN_API_KEY", "EVA_OWNER_PASSPHRASE")


def tokens_equal(provided: str, expected: str) -> bool:
    """Compare digests so the check does not stop early on a shorter token."""
    left = hashlib.sha256(provided.encode("utf-8")).digest()
    right = hashlib.sha256(expected.encode("utf-8")).digest()
    return hmac.compare_digest(left, right)


def secret_values() -> list[str]:
    found = []
    for name in _SECRET_ENV:
        value = os.environ.get(name, "").strip()
        if value:
            found.append(value)
    return found


def _scrub_obj(value):
    secrets = secret_values()
    if isinstance(value, str):
        return scrub(value, secrets)
    if isinstance(value, dict):
        return {key: _scrub_obj(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_scrub_obj(item) for item in value]
    return value


def scrub(text: str, secrets: list[str] | None = None) -> str:
    cleaned = text
    for secret in secrets if secrets is not None else secret_values():
        if secret:
            cleaned = cleaned.replace(secret, "[redacted]")
    return cleaned


def _rate_limit() -> int:
    raw = os.environ.get("EVA_RUNTIME_RATE_PER_MINUTE", "30").strip() or "30"
    try:
        value = int(raw)
    except ValueError as exc:
        raise SystemExit("EVA_RUNTIME_RATE_PER_MINUTE must be an integer") from exc
    if value < 1:
        raise SystemExit("EVA_RUNTIME_RATE_PER_MINUTE must be at least 1")
    return value


class EvaHTTPServer(ThreadingHTTPServer):
    def __init__(self, address: tuple[str, int], data_dir: Path, token: str, rate: int) -> None:
        self.data_dir = Path(data_dir)
        self.token = token
        self.rate = rate
        self.hits: dict[str, list[float]] = {}
        self.hit_lock = threading.Lock()
        self.access_log: list[str] = []
        super().__init__(address, EvaHandler)

    def allow(self, ip: str) -> bool:
        now = time.monotonic()
        with self.hit_lock:
            recent = [stamp for stamp in self.hits.get(ip, []) if now - stamp < 60.0]
            if len(recent) >= self.rate:
                self.hits[ip] = recent
                return False
            recent.append(now)
            self.hits[ip] = recent
            return True


class EvaHandler(BaseHTTPRequestHandler):
    server_version = "EvaRuntime"
    protocol_version = "HTTP/1.0"

    def log_message(self, fmt: str, *args) -> None:
        # The request line is the method and path. Bodies and headers stay out.
        line = "eva-http " + (fmt % args)
        self.server.access_log.append(line)
        sys.stderr.write(line + "\n")

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path == "/health":
            self._send(200, {"ok": True})
            return
        if not self._admit():
            return
        if path == "/state":
            from .briefing import state_summary

            self._send(200, state_summary(self.server.data_dir))
            return
        self._send(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path != "/chat":
            self._send(404, {"error": "not found"})
            return
        if not self._admit():
            return
        payload = self._json_body()
        if payload is None:
            return
        message = payload.get("message")
        if not isinstance(message, str) or not message.strip():
            self._send(400, {"error": "message is empty"})
            return
        place = payload.get("place", None)
        if place is not None and not isinstance(place, str):
            self._send(400, {"error": "place must be a string"})
            return
        if isinstance(place, str) and not place.strip():
            place = None
        try:
            body = _chat(self.server.data_dir, message, place)
        except MissingCredentialError as exc:
            body = {
                "reply": scrub(str(exc)),
                "embodied_frame": "",
                "step_index": 0,
                "ok": False,
            }
        except ValueError as exc:
            self._send(400, {"error": scrub(str(exc))})
            return
        except Exception:
            self._send(502, {"error": "The provider call failed."})
            return
        self._send(200, body)

    def _admit(self) -> bool:
        ip = self.client_address[0]
        if not self.server.allow(ip):
            self._send(429, {"error": "slow down"})
            return False
        if not self._authorized():
            self._send(401, {"error": "unauthorized"})
            return False
        return True

    def _authorized(self) -> bool:
        expected = self.server.token
        if not expected:
            return True
        header = self.headers.get("Authorization", "")
        prefix = "Bearer "
        if not header.startswith(prefix):
            return False
        return tokens_equal(header[len(prefix):].strip(), expected)

    def _json_body(self) -> dict | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send(400, {"error": "bad request"})
            return None
        if length < 0 or length > MAX_BODY:
            self._send(413, {"error": "message is too large"})
            return None
        raw = self.rfile.read(length) if length else b""
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeError, json.JSONDecodeError):
            self._send(400, {"error": "bad request"})
            return None
        if not isinstance(payload, dict):
            self._send(400, {"error": "bad request"})
            return None
        return payload

    def _send(self, status: int, payload: dict) -> None:
        encoded = json.dumps(_scrub_obj(payload), ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)


def _chat(data_dir: Path, message: str, place: str | None) -> dict:
    manager = build_runtime(data_dir)
    try:
        session_id = manager.start(title="http")
        result = manager.turn(session_id, message, place=place)
    finally:
        manager.memory.close()
        manager.dynamics.close()
    aura = {
        "psi_abs": result.psi_abs,
        "omega": result.omega,
        "silence_seconds": result.silence_seconds,
        "silence_measured": result.silence_measured,
    }
    return {
        "reply": result.reply,
        "aura": aura,
        "embodied_frame": result.embodied_frame,
        "step_index": result.step_index,
        "ok": result.ok,
    }


def make_server(host: str, port: int, data_dir: Path, *, dev: bool = False) -> EvaHTTPServer:
    token = os.environ.get("EVA_RUNTIME_TOKEN", "").strip()
    if not token and not (dev and host == "127.0.0.1"):
        raise SystemExit(
            "Refusing to start. Set EVA_RUNTIME_TOKEN, or pass --dev and bind 127.0.0.1."
        )
    directory = Path(data_dir)
    directory.mkdir(parents=True, exist_ok=True)
    return EvaHTTPServer((host, port), directory, token, _rate_limit())


def serve(host: str, port: int, data_dir: Path, *, dev: bool = False) -> None:
    server = make_server(host, port, data_dir, dev=dev)
    bound_host, bound_port = server.server_address[:2]
    auth = "required" if server.token else "dev-loopback"
    sys.stderr.write(f"eva serve {bound_host}:{bound_port} auth={auth}\n")
    try:
        server.serve_forever()
    finally:
        server.server_close()
