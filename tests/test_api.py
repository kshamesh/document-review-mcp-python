import httpx
import pytest
from fastmcp.exceptions import ToolError

from document_review_mcp.api import MAX_RESPONSE_BYTES, DocumentApi

ROW = {
    "id": 1,
    "name": "Sample",
    "description": "A document",
    "status": "Pending",
    "version": 1,
    "assignedReviewerId": "not-public",
}


async def test_list_uses_pagination_and_only_downstream_token():
    def handler(request):
        assert request.method == "GET"
        assert request.url.path == "/documents"
        assert dict(request.url.params) == {"page": "2", "pageSize": "10"}
        assert request.headers["Authorization"] == "Bearer downstream-token"
        return httpx.Response(200, json=[ROW])

    async with httpx.AsyncClient(
        base_url="https://api.test", transport=httpx.MockTransport(handler)
    ) as client:
        result = await DocumentApi(client).list_documents("downstream-token", 2, 10)
    assert result.page == 2
    assert "assignedReviewerId" not in result.model_dump_json()


async def test_404_is_missing_document():
    async with httpx.AsyncClient(
        base_url="https://api.test", transport=httpx.MockTransport(lambda r: httpx.Response(404))
    ) as client:
        assert not (await DocumentApi(client).get_document("token", 999)).found


@pytest.mark.parametrize("status", [301, 400, 401, 403, 404, 429, 500, 503])
async def test_failed_list_never_becomes_empty_success(status):
    async with httpx.AsyncClient(
        base_url="https://api.test",
        transport=httpx.MockTransport(
            lambda r: httpx.Response(status, text="private-provider-data")
        ),
    ) as client:
        with pytest.raises(ToolError) as raised:
            await DocumentApi(client).list_documents("token", 1, 20)
    assert "private-provider-data" not in str(raised.value)


@pytest.mark.parametrize(
    "body", [{"documents": [ROW]}, [{**ROW, "version": "1"}], [{**ROW, "id": 0}], "invalid"]
)
async def test_invalid_api_payloads_are_rejected(body):
    async with httpx.AsyncClient(
        base_url="https://api.test",
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body)),
    ) as client:
        with pytest.raises(ToolError):
            await DocumentApi(client).list_documents("token", 1, 20)


async def test_timeout_is_controlled():
    def handler(request):
        raise httpx.ReadTimeout("private-message")

    async with httpx.AsyncClient(
        base_url="https://api.test", transport=httpx.MockTransport(handler)
    ) as client:
        with pytest.raises(ToolError, match="timed out"):
            await DocumentApi(client).get_document("token", 1)


async def test_oversized_response_is_rejected():
    async with httpx.AsyncClient(
        base_url="https://api.test",
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, content=b"x" * (MAX_RESPONSE_BYTES + 1))
        ),
    ) as client:
        with pytest.raises(ToolError, match="size limit"):
            await DocumentApi(client).list_documents("token", 1, 20)


async def test_wrong_document_id_is_rejected():
    async with httpx.AsyncClient(
        base_url="https://api.test",
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=ROW)),
    ) as client:
        with pytest.raises(ToolError, match="different document"):
            await DocumentApi(client).get_document("token", 2)
