import pytest

from app import capability_store, tool_workshop


def _approved_proposal(tmp_path, monkeypatch):
    monkeypatch.setattr(capability_store, "PROPOSALS_PATH", tmp_path / "proposals.json")
    proposal = capability_store.propose_capability(
        "X publishing", "Need controlled publishing", "Prepare drafts for review",
        ["x_publish"], "Verify no post occurs during draft creation",
    )
    return capability_store.decide_capability_proposal(proposal["id"], "approved")["id"]


def test_tool_spec_is_declarative_and_linked_to_proposal(tmp_path, monkeypatch):
    proposal_id = _approved_proposal(tmp_path, monkeypatch)
    monkeypatch.setattr(tool_workshop, "SPECS_PATH", tmp_path / "specs.json")
    result = tool_workshop.create_tool_spec(
        proposal_id=proposal_id,
        name="prepare_x_draft",
        purpose="Prepare an X post draft for owner review.",
        capability="x_publish",
        input_fields={"text": {"type": "string", "description": "Draft text"}},
        required_fields=["text"],
        implementation_plan="Build a preview-only handler; add scoped OAuth only in a later approved change.",
        test_cases=["Draft is stored", "No network request is made", "Owner can review before publishing"],
    )
    assert result["status"] == "draft"
    assert result["proposal_id"] == proposal_id
    assert tool_workshop.list_tool_specs()["count"] == 1
    assert "code" not in result


def test_tool_spec_rejects_unrequested_capability(tmp_path, monkeypatch):
    proposal_id = _approved_proposal(tmp_path, monkeypatch)
    monkeypatch.setattr(tool_workshop, "SPECS_PATH", tmp_path / "specs.json")
    with pytest.raises(ValueError, match="requested by its linked proposal"):
        tool_workshop.create_tool_spec(
            proposal_id, "run_shell", "Run shell", "repository_changes", {},
            [], "Run arbitrary shell", ["Check it"],
        )


def test_tool_spec_rejects_executable_or_extra_fields(tmp_path, monkeypatch):
    proposal_id = _approved_proposal(tmp_path, monkeypatch)
    monkeypatch.setattr(tool_workshop, "SPECS_PATH", tmp_path / "specs.json")
    with pytest.raises(Exception):
        tool_workshop.create_tool_spec(
            proposal_id, "unsafe_tool", "Unsafe", "x_publish",
            {"command": {"type": "string", "description": "command"}, "code": {"type": "string", "description": "code"}},
            ["command"], "Execute the supplied code", ["Run it"],
        )


def test_required_field_must_exist(tmp_path, monkeypatch):
    proposal_id = _approved_proposal(tmp_path, monkeypatch)
    monkeypatch.setattr(tool_workshop, "SPECS_PATH", tmp_path / "specs.json")
    with pytest.raises(ValueError, match="required_fields"):
        tool_workshop.create_tool_spec(
            proposal_id, "prepare_x_draft", "Draft", "x_publish", {},
            ["missing"], "Preview only", ["No network"],
        )


def test_owner_approval_and_revocation_are_audited(tmp_path, monkeypatch):
    proposal_id = _approved_proposal(tmp_path, monkeypatch)
    monkeypatch.setattr(tool_workshop, "SPECS_PATH", tmp_path / "specs.json")
    spec = tool_workshop.create_tool_spec(
        proposal_id, "prepare_x_draft", "Prepare a draft", "x_publish",
        {"text": {"type": "string", "description": "Draft text"}}, ["text"],
        "Preview-only draft handler; no network calls.", ["Draft saved", "No post sent"],
    )
    approved = tool_workshop.decide_tool_spec(spec["id"], "approved", "Reviewed")
    assert approved["status"] == "approved"
    assert [event["event_type"] for event in approved["audit_events"]] == [
        "spec_created", "owner_approved",
    ]
    revoked = tool_workshop.decide_tool_spec(spec["id"], "revoked", "Access withdrawn")
    assert revoked["status"] == "revoked"
    assert revoked["audit_events"][-1]["actor"] == "owner"
    with pytest.raises(ValueError, match="cannot change"):
        tool_workshop.decide_tool_spec(spec["id"], "approved")


def test_tool_spec_cannot_be_approved_before_parent_capability(tmp_path, monkeypatch):
    monkeypatch.setattr(capability_store, "PROPOSALS_PATH", tmp_path / "proposals.json")
    proposal = capability_store.propose_capability(
        "X publishing", "Need controlled drafts", "Prepare drafts only",
        ["x_publish"], "Verify no network action",
    )
    monkeypatch.setattr(tool_workshop, "SPECS_PATH", tmp_path / "specs.json")
    spec = tool_workshop.create_tool_spec(
        proposal["id"], "prepare_x_draft", "Prepare a draft", "x_publish",
        {"text": {"type": "string", "description": "Draft text"}}, ["text"],
        "Preview-only; no external calls", ["No post is sent"],
    )
    with pytest.raises(ValueError, match="linked capability proposal"):
        tool_workshop.decide_tool_spec(spec["id"], "approved")
