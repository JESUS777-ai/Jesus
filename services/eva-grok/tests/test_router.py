from app.eva_router import route_query
from app.eva_router_past_maximum import Agent, ConsistencyVector, EvaRouterPastMaximum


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


def test_bias_target_accounts_for_top_k():
    def noop(_state):
        return None

    agents = [
        Agent(name, name, noop, [])
        for name in ("a", "b", "c", "d", "reanchor")
    ]
    router = EvaRouterPastMaximum(agents, top_k=2)
    selected = router.route({"query": "neutral"}, ConsistencyVector())
    selected_names = {agent.name for agent in selected}

    # With 2 of 4 active agents selected, the per-agent target is 0.5.
    for name in ("a", "b", "c", "d"):
        if name in selected_names:
            assert router.ds_bias.bias[name] == -0.01
        else:
            assert router.ds_bias.bias[name] == 0.01


def test_router_returns_consistency_metric():
    result = route_query("Explain quantum error correction", consistency=0.9)
    assert result["routing_metrics"]["consistency"] == 0.9
