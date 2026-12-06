from app.eva_router import route_query


def test_union_find_selects_qec():
    result = route_query("Explain the Union-Find decoder for surface codes")
    assert "qec" in result["selected_specialists"]
    assert result["router"] == "eva-past-maximum-v1"
    assert "routing_metrics" in result


def test_code_query_selects_coder():
    result = route_query("Debug this Python API and add tests")
    assert "coder" in result["selected_specialists"]


def test_low_consistency_reanchors():
    result = route_query("Explain quantum error correction", consistency=0.5)
    assert result["selected_specialists"] == ["reanchor"]


def test_unknown_query_still_returns_specialists():
    result = route_query("Tell me something")
    assert len(result["selected_specialists"]) == 2
