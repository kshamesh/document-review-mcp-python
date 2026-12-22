import time
from types import SimpleNamespace

import anyio
import pytest
from azure.core.exceptions import ClientAuthenticationError
from conftest import API_APP
from fastmcp.exceptions import ToolError

from document_review_mcp.auth import OboTokenExchange


async def test_valid_delegated_token(verifier, token_factory):
    assert await verifier.verify_token(token_factory()) is not None


async def test_invalid_signature_is_rejected(verifier, token_factory):
    header, payload, _ = token_factory().split(".")
    assert await verifier.verify_token(f"{header}.{payload}.invalid-signature") is None


@pytest.mark.parametrize(
    "overrides,remove",
    [
        ({"aud": API_APP}, ()),
        ({"iss": "https://untrusted.example"}, ()),
        ({"tid": "different-tenant"}, ()),
        ({"ver": "1.0"}, ()),
        ({"oid": "not-a-user-id"}, ()),
        ({"scp": "other_scope"}, ()),
        ({"exp": int(time.time()) - 60}, ()),
        ({"nbf": int(time.time()) + 3600}, ()),
        ({}, ("exp",)),
        ({}, ("oid",)),
        ({"roles": ["access_as_user"]}, ("scp",)),
    ],
)
async def test_invalid_credentials_never_validate(verifier, token_factory, overrides, remove):
    assert await verifier.verify_token(token_factory(overrides, remove)) is None


class Credential:
    def __init__(self, record, error=None, returned_token="downstream-api-token"):
        self.record = record
        self.error = error
        self.returned_token = returned_token

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self.record["closed"] = True

    async def get_token(self, scope):
        self.record["scope"] = scope
        if self.error:
            raise self.error
        return SimpleNamespace(token=self.returned_token)


async def test_obo_uses_mcp_credential_and_requests_only_api_scope(settings):
    record = {}

    def factory(**kwargs):
        record.update(kwargs)
        return Credential(record)

    result = await OboTokenExchange(settings, factory).exchange("incoming-mcp-token")
    assert result == "downstream-api-token"
    assert record["user_assertion"] == "incoming-mcp-token"
    assert record["client_id"] == str(settings.mcp_client_id)
    assert record["scope"] == settings.api_scope
    assert record["closed"]


async def test_token_exchange_error_is_sanitized(settings):
    def factory(**kwargs):
        return Credential({}, ClientAuthenticationError("provider-secret-should-not-appear"))

    with pytest.raises(ToolError) as raised:
        await OboTokenExchange(settings, factory).exchange("incoming-mcp-token")
    assert "provider-secret" not in str(raised.value)


@pytest.mark.parametrize("returned_token", ["incoming-mcp-token", ""])
async def test_missing_or_identical_downstream_token_is_rejected(settings, returned_token):
    def factory(**kwargs):
        return Credential({}, returned_token=returned_token)

    with pytest.raises(ToolError):
        await OboTokenExchange(settings, factory).exchange("incoming-mcp-token")


async def test_token_exchange_timeout_closes_credential(settings):
    record = {}

    class SlowCredential(Credential):
        async def get_token(self, scope):
            await anyio.sleep_forever()

    def factory(**kwargs):
        return SlowCredential(record)

    settings.request_timeout_seconds = 0.01
    with pytest.raises(ToolError, match="timed out"):
        await OboTokenExchange(settings, factory).exchange("incoming-mcp-token")
    assert record["closed"]
