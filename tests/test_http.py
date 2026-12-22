import httpx
import pytest
from conftest import API_APP
from starlette.testclient import TestClient

from document_review_mcp.server import create_app

ROW = {
    "id": 7,
    "name": "From REST",
    "description": "Live adapter test",
    "status": "Approved",
    "version": 2,
}


class Exchange:
    def __init__(self):
        self.assertions = []

    async def exchange(self, assertion):
        self.assertions.append(assertion)
        return "api-specific-token"


@pytest.fixture
def app_client(settings, verifier):
    requests = []
    exchange = Exchange()

    def api(request):
        requests.append(request)
        assert request.headers["Authorization"] == "Bearer api-specific-token"
        if request.url.path == "/documents/999":
            return httpx.Response(404)
        return httpx.Response(200, json=[ROW] if request.url.path == "/documents" else ROW)

    app = create_app(
        settings,
        token_verifier=verifier,
        token_exchange=exchange,
        api_transport=httpx.MockTransport(api),
    )
    with TestClient(app) as client:
        yield client, exchange, requests


def rpc(client, token, method, params=None, request_id=1):
    headers = {
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2025-11-25",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}},
        headers=headers,
    )


def test_public_metadata_and_health(app_client, settings):
    client, _, _ = app_client
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200
    response = client.get("/.well-known/oauth-protected-resource/mcp")
    assert response.status_code == 200
    assert response.json()["resource"] == settings.resource_url
    assert response.json()["authorization_servers"] == [settings.authorization_server]
    assert response.json()["scopes_supported"] == [settings.mcp_scope]


def test_unauthenticated_post_returns_discovery_challenge(app_client, settings):
    client, exchange, requests = app_client
    response = rpc(client, None, "tools/list")
    assert response.status_code == 401
    assert settings.public_base_url in response.headers["WWW-Authenticate"]
    assert settings.mcp_scope in response.headers["WWW-Authenticate"]
    assert exchange.assertions == requests == []


@pytest.mark.parametrize("overrides", [{"aud": API_APP}, {"scp": "wrong"}, {"tid": "other"}])
def test_bad_http_credentials_never_call_obo_or_api(app_client, token_factory, overrides):
    client, exchange, requests = app_client
    assert rpc(client, token_factory(overrides), "tools/list").status_code in (401, 403)
    assert exchange.assertions == requests == []


def test_initialize_list_and_call_over_real_http_transport(app_client, token_factory):
    client, exchange, requests = app_client
    token = token_factory()
    response = rpc(
        client,
        token,
        "initialize",
        {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "integration-test", "version": "1"},
        },
    )
    assert response.status_code == 200, response.text
    assert response.json()["result"]["serverInfo"]["name"] == "DocumentReview.PythonMcp"
    tools = rpc(client, token, "tools/list").json()["result"]["tools"]
    assert {tool["name"] for tool in tools} == {"list_documents", "get_document"}
    assert all(tool["annotations"]["readOnlyHint"] for tool in tools)
    assert all(tool["_meta"]["securitySchemes"][0]["type"] == "oauth2" for tool in tools)
    listed = rpc(
        client,
        token,
        "tools/call",
        {"name": "list_documents", "arguments": {"page": 1, "pageSize": 20}},
    ).json()["result"]
    assert listed.get("isError") is not True, listed
    assert listed["structuredContent"]["documents"][0]["id"] == 7
    found = rpc(
        client, token, "tools/call", {"name": "get_document", "arguments": {"id": 7}}
    ).json()["result"]
    assert found["structuredContent"]["document"]["name"] == "From REST"
    missing = rpc(
        client, token, "tools/call", {"name": "get_document", "arguments": {"id": 999}}
    ).json()["result"]
    assert missing["structuredContent"]["found"] is False
    assert exchange.assertions == [token, token, token]
    assert len(requests) == 3


@pytest.mark.parametrize(
    "name,arguments",
    [
        ("list_documents", {"page": 0}),
        ("list_documents", {"pageSize": 101}),
        ("list_documents", {"page": 2_147_483_647, "pageSize": 100}),
        ("get_document", {"id": -1}),
        ("get_document", {"id": "7"}),
        ("get_document", {"id": True}),
        ("create_document", {"name": "Unsupported"}),
    ],
)
def test_invalid_or_write_requests_never_call_api(app_client, token_factory, name, arguments):
    client, exchange, requests = app_client
    response = rpc(client, token_factory(), "tools/call", {"name": name, "arguments": arguments})
    data = response.json()
    assert "error" in data or data.get("result", {}).get("isError") is True
    assert exchange.assertions == requests == []
