import pytest

from app import x_publishing


def test_owner_approval_is_bound_to_exact_text_and_single_use():
    approved = x_publishing.create_approval("Hello X")
    code = approved["approval_code"]
    with pytest.raises(ValueError):
        x_publishing.publish_approved_post("Different text", code)
    assert x_publishing._approvals[code]["used"] is False
    x_publishing._approvals.pop(code, None)


def test_approval_code_is_consumed_after_success(monkeypatch):
    class Response:
        def raise_for_status(self):
            return None

        def json(self):
            return {"data": {"id": "12345", "text": "Hello X"}}

    class Client:
        def __init__(self, timeout):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, *args, **kwargs):
            assert kwargs["json"] == {"text": "Hello X"}
            return Response()

    monkeypatch.setattr(x_publishing, "_access_token", lambda: "test-user-token")
    monkeypatch.setattr(x_publishing.httpx, "Client", Client)
    approved = x_publishing.create_approval("Hello X")
    result = x_publishing.publish_approved_post("Hello X", approved["approval_code"])
    assert result["published"] is True
    assert result["post_id"] == "12345"
    with pytest.raises(ValueError):
        x_publishing.publish_approved_post("Hello X", approved["approval_code"])


def test_oauth_start_uses_pkce_and_expected_scopes(monkeypatch):
    from urllib.parse import parse_qs, urlparse

    monkeypatch.setenv("X_CLIENT_ID", "client-id")
    monkeypatch.setenv("X_REDIRECT_URI", "https://example.test/v1/x/callback")
    url = x_publishing.start_oauth()
    query = parse_qs(urlparse(url).query)
    assert url.startswith("https://x.com/i/oauth2/authorize?")
    assert query["code_challenge_method"] == ["S256"]
    assert "tweet.write" in query["scope"][0]
    assert "offline.access" in query["scope"][0]
    assert query["state"][0] in x_publishing._pending
