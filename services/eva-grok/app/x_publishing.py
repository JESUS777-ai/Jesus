"""Owner-authorized X publishing using OAuth 2.0 PKCE and one-use post approvals."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken

SCOPES = "tweet.read tweet.write users.read offline.access"
TOKEN_PATH = Path(os.environ.get("EVA_X_TOKEN_PATH", "/var/lib/eva/x-token.enc"))
_lock = threading.RLock()
_pending: dict[str, dict] = {}
_approvals: dict[str, dict] = {}


def _config() -> tuple[str, str, str]:
    client_id = os.environ.get("X_CLIENT_ID", "").strip()
    redirect_uri = os.environ.get("X_REDIRECT_URI", "").strip()
    if not client_id or not redirect_uri:
        raise RuntimeError("X OAuth is not configured: set X_CLIENT_ID and X_REDIRECT_URI")
    return client_id, os.environ.get("X_CLIENT_SECRET", "").strip(), redirect_uri


def _fernet() -> Fernet:
    key = os.environ.get("EVA_X_TOKEN_ENCRYPTION_KEY", "").strip()
    if not key:
        raise RuntimeError("X token encryption is not configured")
    try:
        return Fernet(key.encode("ascii"))
    except Exception as exc:
        raise RuntimeError("EVA_X_TOKEN_ENCRYPTION_KEY must be a valid Fernet key") from exc


def _read_tokens() -> dict | None:
    try:
        encrypted = TOKEN_PATH.read_bytes()
    except FileNotFoundError:
        return None
    try:
        value = json.loads(_fernet().decrypt(encrypted))
    except (InvalidToken, ValueError, json.JSONDecodeError) as exc:
        raise RuntimeError("Stored X credentials could not be decrypted; no changes made") from exc
    if not isinstance(value, dict) or not value.get("access_token"):
        raise RuntimeError("Stored X credential record is invalid")
    return value


def _write_tokens(tokens: dict) -> None:
    TOKEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = _fernet().encrypt(json.dumps(tokens).encode("utf-8"))
    temp = TOKEN_PATH.with_suffix(".tmp")
    temp.write_bytes(payload)
    os.chmod(temp, 0o600)
    os.replace(temp, TOKEN_PATH)


def start_oauth() -> str:
    client_id, _, redirect_uri = _config()
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    with _lock:
        now = time.time()
        for key in list(_pending):
            if _pending[key]["created"] < now - 600:
                _pending.pop(key, None)
        _pending[state] = {"verifier": verifier, "created": now}
    query = urlencode({
        "response_type": "code", "client_id": client_id,
        "redirect_uri": redirect_uri, "scope": SCOPES, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })
    return "https://x.com/i/oauth2/authorize?" + query


def finish_oauth(code: str, state: str) -> dict:
    client_id, client_secret, redirect_uri = _config()
    with _lock:
        pending = _pending.pop(state, None)
    if not pending or pending["created"] < time.time() - 600:
        raise ValueError("OAuth state is invalid, expired, or already used")
    data = {
        "grant_type": "authorization_code", "code": code,
        "redirect_uri": redirect_uri, "code_verifier": pending["verifier"],
    }
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    auth = (client_id, client_secret) if client_secret else None
    if not client_secret:
        data["client_id"] = client_id
    with httpx.Client(timeout=20) as client:
        response = client.post("https://api.x.com/2/oauth2/token", data=data, headers=headers, auth=auth)
        response.raise_for_status()
        tokens = response.json()
        scopes = set(tokens.get("scope", "").split())
        if not {"tweet.read", "tweet.write", "users.read"}.issubset(scopes):
            raise RuntimeError("X authorization did not grant all required posting scopes")
        me = client.get("https://api.x.com/2/users/me", headers={"Authorization": f"Bearer {tokens['access_token']}"})
        me.raise_for_status()
        tokens["account"] = me.json().get("data", {})
        tokens["expires_at"] = time.time() + int(tokens.get("expires_in", 7200))
    _write_tokens(tokens)
    return {"connected": True, "account": tokens["account"], "scopes": tokens.get("scope", "")}


def _access_token() -> str:
    tokens = _read_tokens()
    if not tokens:
        raise RuntimeError("No X account is connected. Owner must complete /v1/x/connect first.")
    if float(tokens.get("expires_at", 0)) < time.time() + 60:
        refresh = tokens.get("refresh_token")
        if not refresh:
            raise RuntimeError("X authorization expired; reconnect the account")
        client_id, client_secret, _ = _config()
        data = {"grant_type": "refresh_token", "refresh_token": refresh}
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        auth = (client_id, client_secret) if client_secret else None
        if not client_secret:
            data["client_id"] = client_id
        with httpx.Client(timeout=20) as client:
            response = client.post("https://api.x.com/2/oauth2/token", data=data, headers=headers, auth=auth)
            response.raise_for_status()
            updated = response.json()
        updated["refresh_token"] = updated.get("refresh_token") or refresh
        updated["account"] = tokens.get("account", {})
        updated["expires_at"] = time.time() + int(updated.get("expires_in", 7200))
        _write_tokens(updated)
        tokens = updated
    return tokens["access_token"]


def connection_status() -> dict:
    tokens = _read_tokens()
    if not tokens:
        return {"connected": False, "account": None}
    return {"connected": True, "account": tokens.get("account", {}), "expires_at": tokens.get("expires_at")}


def create_approval(text: str) -> dict:
    text = text.strip()
    if not text or len(text) > 280:
        raise ValueError("X post text must contain 1-280 characters")
    code = secrets.token_urlsafe(24)
    with _lock:
        now = time.time()
        for key in list(_approvals):
            if _approvals[key]["expires"] < now or _approvals[key]["used"]:
                _approvals.pop(key, None)
        _approvals[code] = {"digest": hashlib.sha256(text.encode()).hexdigest(), "expires": now + 600, "used": False}
    return {"approval_code": code, "text": text, "expires_in_seconds": 600, "single_use": True}


def publish_approved_post(text: str, approval_code: str) -> dict:
    text = text.strip()
    digest = hashlib.sha256(text.encode()).hexdigest()
    with _lock:
        approval = _approvals.get(approval_code)
        if not approval or approval["used"] or approval["expires"] < time.time() or not secrets.compare_digest(approval["digest"], digest):
            raise ValueError("Approval missing, expired, already used, or does not match this exact post")
        approval["used"] = True
    token = _access_token()
    with httpx.Client(timeout=20) as client:
        response = client.post(
            "https://api.x.com/2/tweets",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json={"text": text},
        )
        response.raise_for_status()
        result = response.json().get("data", {})
    if not result.get("id"):
        raise RuntimeError("X response did not include a post ID")
    return {"published": True, "post_id": result["id"], "text": result.get("text", text), "url": f"https://x.com/i/web/status/{result['id']}"}
