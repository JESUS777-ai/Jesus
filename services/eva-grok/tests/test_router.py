from app.eva_router import route_query


def test_union_find_selects_qec():
    result = route_query("Explain the Union-Find decoder for surface codes")
    assert "qec" in result["selected_specialists"]
    assert result["router"] == "eva-keyword-router-v1"


def test_code_query_selects_coder():
    result = route_query("Debug this Python API and add tests")
    assert "coder" in result["selected_specialists"]


def test_unknown_query_uses_evidence_default():
    result = route_query("Tell me something")
    assert result["selected_specialists"] == ["researcher"]
