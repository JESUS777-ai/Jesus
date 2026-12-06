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
