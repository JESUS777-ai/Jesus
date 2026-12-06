"""Local operational task store for Eva's bounded MCP actions."""
from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

TASKS_PATH = Path(os.environ.get("EVA_TASKS_PATH", "/var/lib/eva/tasks.json"))
_LOCK = threading.RLock()


class Task(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=4000)
    priority: str = Field(default="normal", pattern=r"^(low|normal|high)$")
    status: str = Field(default="open", pattern=r"^(open|in_progress|done|cancelled)$")
    created_at: str
    updated_at: str


def _read() -> list[Task]:
    try:
        raw = json.loads(TASKS_PATH.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError("task store must be a JSON array")
        return [Task.model_validate(item) for item in raw]
    except FileNotFoundError:
        return []
    except Exception as exc:
        raise RuntimeError("Task store is unavailable; no changes were made.") from exc


def _write(tasks: list[Task]) -> None:
    TASKS_PATH.parent.mkdir(parents=True, exist_ok=True)
    temp = TASKS_PATH.with_suffix(".tmp")
    temp.write_text(json.dumps([t.model_dump(mode="json") for t in tasks], indent=2) + "\n", encoding="utf-8")
    temp.replace(TASKS_PATH)


def create_task(title: str, description: str = "", priority: str = "normal") -> dict:
    title = title.strip()
    description = description.strip()
    if not title or len(title) > 200 or len(description) > 4000:
        raise ValueError("title must be 1-200 characters and description at most 4000 characters")
    if priority not in {"low", "normal", "high"}:
        raise ValueError("priority must be low, normal, or high")
    now = datetime.now(timezone.utc).isoformat()
    task = Task(id=f"task_{uuid4().hex[:12]}", title=title, description=description,
                priority=priority, created_at=now, updated_at=now)
    with _LOCK:
        tasks = _read()
        tasks.append(task)
        _write(tasks)
    return task.model_dump(mode="json")


def list_tasks(status: str | None = None, limit: int = 50) -> dict:
    if status is not None and status not in {"open", "in_progress", "done", "cancelled"}:
        raise ValueError("invalid task status")
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    with _LOCK:
        tasks = _read()
    if status:
        tasks = [task for task in tasks if task.status == status]
    tasks.sort(key=lambda task: task.created_at, reverse=True)
    return {"tasks": [task.model_dump(mode="json") for task in tasks[:limit]], "count": len(tasks)}


def update_task(task_id: str, status: str) -> dict:
    if status not in {"open", "in_progress", "done", "cancelled"}:
        raise ValueError("status must be open, in_progress, done, or cancelled")
    with _LOCK:
        tasks = _read()
        for index, task in enumerate(tasks):
            if task.id == task_id:
                updated = task.model_copy(update={"status": status, "updated_at": datetime.now(timezone.utc).isoformat()})
                tasks[index] = updated
                _write(tasks)
                return updated.model_dump(mode="json")
    raise ValueError("task not found")
