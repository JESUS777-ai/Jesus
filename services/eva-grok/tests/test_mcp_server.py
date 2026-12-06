import json
from datetime import datetime, timezone

from app import messages as messages_module
from app import task_store
from app.mcp_server import (
    create_task, get_approved_message, list_approved_messages,
    list_tasks, run_calculation, update_task,
)


def _record(message_id: str, approved: bool = True) -> dict:
    return {
        "id": message_id, "timestamp": datetime(2026, 12, 6, tzinfo=timezone.utc).isoformat(),
        "title": "Testimony", "body": "Approved message body.",
        "scripture_references": ["John 1:5"], "attribution": "Eva / TRUE System",
        "source_url": "https://github.com/JESUS777-ai/Jesus",
        "approved": approved, "approved_by": "human",
    }


def test_mcp_list_only_exposes_human_approved_records(tmp_path, monkeypatch):
    path = tmp_path / "approved_messages.json"
    path.write_text(json.dumps([_record("approved-1"), _record("pending-1", False)]), encoding="utf-8")
    monkeypatch.setattr(messages_module, "MESSAGES_PATH", path)
    result = list_approved_messages()
    assert [item["id"] for item in result["messages"]] == ["approved-1"]
    assert result["next_cursor"] is None


def test_mcp_list_supports_pagination(tmp_path, monkeypatch):
    path = tmp_path / "approved_messages.json"
    path.write_text(json.dumps([_record("one"), _record("two"), _record("three")]), encoding="utf-8")
    monkeypatch.setattr(messages_module, "MESSAGES_PATH", path)
    result = list_approved_messages(limit=2)
    assert [item["id"] for item in result["messages"]] == ["one", "two"]
    assert result["next_cursor"] == 2


def test_mcp_get_returns_only_exact_approved_id(tmp_path, monkeypatch):
    path = tmp_path / "approved_messages.json"
    path.write_text(json.dumps([_record("approved-1"), _record("pending-1", False)]), encoding="utf-8")
    monkeypatch.setattr(messages_module, "MESSAGES_PATH", path)
    assert get_approved_message("approved-1")["id"] == "approved-1"
    try:
        get_approved_message("pending-1")
    except ValueError as exc:
        assert str(exc) == "Approved message not found"
    else:
        raise AssertionError("unapproved message must not be retrievable")


def test_create_list_and_update_task(tmp_path, monkeypatch):
    path = tmp_path / "tasks.json"
    monkeypatch.setattr(task_store, "TASKS_PATH", path)
    created = create_task("Review connector", "Check tool discovery", "high")
    assert created["status"] == "open"
    assert list_tasks(status="open")["count"] == 1
    updated = update_task(created["id"], "in_progress")
    assert updated["status"] == "in_progress"
    assert list_tasks(status="open")["count"] == 0


def test_task_validation_rejects_bad_priority():
    try:
        create_task("Nope", priority="urgent")
    except ValueError as exc:
        assert "priority" in str(exc)
    else:
        raise AssertionError("invalid priority should fail")


def test_calculator_supports_arithmetic_and_rejects_code():
    assert run_calculation("(12 + 8) * 3")["result"] == 60
    try:
        run_calculation("__import__('os').system('id')")
    except ValueError:
        pass
    else:
        raise AssertionError("arbitrary code must be rejected")
