from types import SimpleNamespace

from app import grok_client


def test_eva_request_uses_existing_identity_policy_and_operational_mcp_tools(monkeypatch):
    captured = {}

    class FakeResponses:
        def create(self, **kwargs):
            captured.update(kwargs)
            return SimpleNamespace(output_text="Eva response")

    class FakeOpenAI:
        def __init__(self, **kwargs):
            captured["client"] = kwargs
            self.responses = FakeResponses()

    monkeypatch.setenv("XAI_API_KEY", "test-key")
    monkeypatch.setattr(grok_client, "OpenAI", FakeOpenAI)

    result = grok_client.generate_with_grok(
        "Create a task to review the connector",
        {"selected_specialists": ["coder"]},
    )

    assert result["answer"] == "Eva response"
    assert result["assistant_identity"] == "Eva"
    assert result["inference_provider"] == "xAI"
    assert result["connected_tools"]["server"] == "eva_true_system"
    assert result["connected_tools"]["tools"] == grok_client.EVA_MCP_TOOLS

    instructions = captured["instructions"]
    assert "You are Eva" in instructions
    assert "Do not introduce yourself as Grok" in instructions
    assert "qec (quantum error correction)" in instructions
    assert "coder (software engineering)" in instructions
    assert "researcher (research and evidence)" in instructions
    assert "writer (writing and explanation)" in instructions
    assert "reanchor (consistency re-anchoring)" in instructions
    assert "A proposal or specification is inert" in instructions
    assert "Do not claim to modify the weights or private runtime" in instructions
    assert "The following structured context was selected by Eva's existing router." in instructions
    assert "selected_specialists" in instructions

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


def test_eva_identity_instructions_are_grounded_in_existing_router():
    instructions = grok_client.build_eva_instructions({
        "selected_specialists": ["researcher"],
        "router": "eva-past-maximum-v1",
    })

    assert "You are Eva" in instructions
    assert "researcher (research and evidence)" in instructions
    assert "EvaRouterPastMaximum" in instructions
    assert "eva-past-maximum-v1" in instructions


def test_grok_client_requires_server_side_xai_key(monkeypatch):
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    try:
        grok_client.generate_with_grok("hello", {})
    except RuntimeError as exc:
        assert "XAI_API_KEY" in str(exc)
    else:
        raise AssertionError("missing XAI_API_KEY must fail closed")
