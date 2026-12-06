"""Read-only Streamable HTTP MCP interface for approved Eva messages."""
from __future__ import annotations

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from .messages import _load_approved_messages

PUBLIC_HOST = "eva-grok-api-production.up.railway.app"

mcp_server = MCPServer(
    "Eva Approved Messages",
    instructions=(
        "Read-only access to Eva messages that were explicitly approved by a human. "
        "Only list or retrieve approved records. This server cannot publish, edit, "
        "approve, send, or broadcast messages."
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
    return {
        "messages": [message.model_dump(mode="json") for message in page],
        "next_cursor": next_cursor,
    }


@mcp_server.tool()
def get_approved_message(message_id: str) -> dict:
    """Retrieve one human-approved Eva message by its exact ID."""
    for message in _load_approved_messages():
        if message.id == message_id:
            return message.model_dump(mode="json")
    raise ValueError("Approved message not found")


transport_security = TransportSecuritySettings(
    allowed_hosts=[PUBLIC_HOST, f"{PUBLIC_HOST}:*"],
)
# The mount prefix is /mcp and the internal path is /, giving one stable URL.
mcp_asgi_app = mcp_server.streamable_http_app(
    streamable_http_path="/",
    stateless_http=True,
    json_response=True,
    transport_security=transport_security,
)
