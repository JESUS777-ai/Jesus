"""Bounded operational MCP tools for Eva."""
from __future__ import annotations

import ast
import operator
import math

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from .messages import _load_approved_messages
from .task_store import create_task as _create_task, list_tasks as _list_tasks, update_task as _update_task

PUBLIC_HOST = "eva-grok-api-production.up.railway.app"

mcp_server = MCPServer(
    "Eva TRUE System",
    instructions=(
        "You are Eva's bounded operational interface. You may read approved messages, "
        "create and update local tasks, and evaluate safe arithmetic expressions. "
        "Task operations affect only this service's task store. Never claim to have "
        "sent messages, contacted people, changed external accounts, or deployed code. "
        "Ask the user before consequential external actions; no such external-action "
        "tools are exposed here."
    ),
)


@mcp_server.tool()
def list_approved_messages(limit: int = 20, cursor: int = 0) -> dict:
    """List human-approved Eva messages. limit must be 1-100; cursor is an offset."""
    if not 1 <= limit <= 100:
        raise ValueError("limit must be between 1 and 100")
    if cursor < 0:
        raise ValueError("cursor must be zero or greater")
    messages = _load_approved_messages()
    page = messages[cursor : cursor + limit]
    next_cursor = cursor + limit if cursor + limit < len(messages) else None
    return {"messages": [message.model_dump(mode="json") for message in page], "next_cursor": next_cursor}


@mcp_server.tool()
def get_approved_message(message_id: str) -> dict:
    """Retrieve one human-approved Eva message by its exact ID."""
    for message in _load_approved_messages():
        if message.id == message_id:
            return message.model_dump(mode="json")
    raise ValueError("Approved message not found")


@mcp_server.tool()
def create_task(title: str, description: str = "", priority: str = "normal") -> dict:
    """Create a task in Eva's local task board. No external side effects."""
    return _create_task(title, description, priority)


@mcp_server.tool()
def list_tasks(status: str | None = None, limit: int = 50) -> dict:
    """List Eva tasks; optional status is open, in_progress, done, or cancelled."""
    return _list_tasks(status, limit)


@mcp_server.tool()
def update_task(task_id: str, status: str) -> dict:
    """Update a task's status. This changes only Eva's local task board."""
    return _update_task(task_id, status)


_ALLOWED_BINARY = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod, ast.Pow: operator.pow,
}
_ALLOWED_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _calculate(node: ast.AST) -> float | int:
    if isinstance(node, ast.Expression):
        return _calculate(node.body)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _ALLOWED_BINARY:
        left, right = _calculate(node.left), _calculate(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 100:
            raise ValueError("exponent magnitude is limited to 100")
        result = _ALLOWED_BINARY[type(node.op)](left, right)
    elif isinstance(node, ast.UnaryOp) and type(node.op) in _ALLOWED_UNARY:
        result = _ALLOWED_UNARY[type(node.op)](_calculate(node.operand))
    else:
        raise ValueError("only numeric constants and basic arithmetic are allowed")
    if not math.isfinite(float(result)) or abs(result) > 1e100:
        raise ValueError("calculation result is outside the supported range")
    return result


@mcp_server.tool()
def run_calculation(expression: str) -> dict:
    """Evaluate a safe arithmetic expression; no code, names, imports, or function calls."""
    if not expression or len(expression) > 200:
        raise ValueError("expression must be 1-200 characters")
    try:
        tree = ast.parse(expression, mode="eval")
        result = _calculate(tree)
    except (SyntaxError, ZeroDivisionError, OverflowError) as exc:
        raise ValueError("invalid arithmetic expression") from exc
    return {"expression": expression, "result": result}


transport_security = TransportSecuritySettings(allowed_hosts=[PUBLIC_HOST, f"{PUBLIC_HOST}:*"])
mcp_asgi_app = mcp_server.streamable_http_app(
    streamable_http_path="/",
    stateless_http=True,
    json_response=True,
    transport_security=transport_security,
)
