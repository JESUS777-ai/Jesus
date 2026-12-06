from types import SimpleNamespace

from app import grok_client


def test_grok_request_includes_operational_mcp_tools(monkeypatch):
    captured = {}

    class FakeResponses:
        def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(output_text="Grok response")

    class FakeOpenAI:
        def __init__(self, **kwargs):
            captured["client"] = kwargs
            self.responses = FakeResponses()

    monkeypatch.setenv("XAI_API_KEY", "test-key")
    monkeypatch.setattr(grok_client, "OpenAI", FakeOpenAI)

    result = grok_client.generate_with_grok("Create a task to review the connector", {"selected_specialists": ["coder"]})

    assert result["answer"] == "Grok response"
    assert result["connected_tools"]["server"] == "eva_true_system"
    assert result["connected_tools"]["tools"] == [
        "list_eva_generated_messages",
        "get_eva_generated_message",
        "create_task",
        "list_tasks",
        "update_task",
        "run_calculation",
        "propose_capability",
        "list_capability_proposals",
        "create_tool_spec",
        "list_tool_specs",
    ]
    assert captured["tools"] == [{
        "type": "mcp",
        "server_url": "https://eva-grok-api-production.up.railway.app/mcp/",
        "server_label": "eva_true_system",
        "server_description": (
            "Eva TRUE System tools: local task creation and management, "
            "safe arithmetic, retrieval of Eva-generated messages, and capability "
            "proposals and declarative tool specifications for owner review. Neither can execute code or activate tools. "
            "No external account, publishing, messaging, or deployment actions."
        ),
        "allowed_tools": grok_client.EVA_MCP_TOOLS,
    }]
    assert captured["model"] == "grok-4.7"


def test_grok_client_requires_server_side_xai_key(monkeypatch):
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    try:
        grok_client.generate_with_grok("hello", {})
    except RuntimeError as exc:
        assert "XAI_API_KEY" in str(exc)
    else:
        raise AssertionError("missing XAI_API_KEY must fail closed")
