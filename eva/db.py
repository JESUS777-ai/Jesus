"""SQLite connections shared by the runtime and the heartbeat.

A heartbeat process steps the same dynamics_state row every few minutes.
Chat and the CLI write that row too. BEGIN IMMEDIATE takes the write lock
before changing it, and busy_timeout waits instead of failing the other writer.
"""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path

BUSY_TIMEOUT_MS = 30_000


def connect(path: Path) -> sqlite3.Connection:
    connection = sqlite3.connect(str(path), timeout=BUSY_TIMEOUT_MS / 1000.0, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


@contextmanager
def immediate(connection: sqlite3.Connection):
    """Write transaction. Rolls back on any error, including a failed commit."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield connection
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    else:
        connection.execute("COMMIT")
