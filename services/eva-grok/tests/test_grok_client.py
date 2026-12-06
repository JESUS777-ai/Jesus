from types import SimpleNamespace

from app import grok_client


def test_grok_request_includes_only_evas_read_only_mcp_tools(monkeypatch):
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

    result = grok_client.generate_with_grok("Summarize the approved messages", {"selected_specialists": ["writer"]})

    assert result["answer"] == "Grok response"
    assert result["connected_tools"]["tools"] == [
        "list_approved_messages",
        "get_approved_message",
    ]
    assert captured["tools"] == [{
        "type": "mcp",
        "server_url": "https://eva-grok-api-production.up.railway.app/mcp",
        "server_label": "eva_approved_messages",
        "server_description": (
            "Read-only retrieval of human-approved Eva / TRUE System messages. "
            "No publishing, editing, approval, sending, or broadcasting."
        ),
        "allowed_tools": ["list_approved_messages", "get_approved_message"],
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
