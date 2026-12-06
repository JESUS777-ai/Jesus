import json

import pytest

from app import capability_store as store


def _proposal():
    return store.propose_capability(
        title="Draft X post connector",
        rationale="Eva needs a reviewed path to propose social publishing.",
        proposed_behavior="Prepare a draft and request owner approval before publishing.",
        requested_capabilities=["x_publish"],
        test_plan="Verify draft preview, owner approval, revocation, and no network call during proposal.",
    )


def test_proposal_is_persisted_inert_and_listable(tmp_path, monkeypatch):
    path = tmp_path / "capabilities.json"
    monkeypatch.setattr(store, "PROPOSALS_PATH", path)
    created = _proposal()
    assert created["status"] == "proposed"
    assert store.list_capability_proposals()["proposals"][0]["id"] == created["id"]
    persisted = json.loads(path.read_text(encoding="utf-8"))
    assert persisted[0]["requested_capabilities"] == ["x_publish"]


def test_unknown_capability_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "PROPOSALS_PATH", tmp_path / "capabilities.json")
    with pytest.raises(ValueError, match="requested_capabilities"):
        store.propose_capability("Unsafe", "Reason", "Run arbitrary shell", ["shell"], "Test it")


def test_owner_decision_approve_then_revoke(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "PROPOSALS_PATH", tmp_path / "capabilities.json")
    created = _proposal()
    approved = store.decide_capability_proposal(created["id"], "approved", "Reviewed")
    assert approved["status"] == "approved"
    revoked = store.decide_capability_proposal(created["id"], "revoked", "Access withdrawn")
    assert revoked["status"] == "revoked"
    with pytest.raises(ValueError, match="cannot change"):
        store.decide_capability_proposal(created["id"], "approved")


def test_only_proposed_items_can_be_approved(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "PROPOSALS_PATH", tmp_path / "capabilities.json")
    created = _proposal()
    store.decide_capability_proposal(created["id"], "rejected")
    with pytest.raises(ValueError, match="cannot change"):
        store.decide_capability_proposal(created["id"], "approved")
