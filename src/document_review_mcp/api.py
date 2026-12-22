"""Bounded, read-only adapter for the existing REST API."""

import httpx
from fastmcp.exceptions import ToolError
from pydantic import TypeAdapter, ValidationError

from .models import DocumentLookup, DocumentMetadata, DocumentPage

_documents = TypeAdapter(list[DocumentMetadata])
MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class DocumentApi:
    def __init__(self, client: httpx.AsyncClient):
        self._client = client

    async def _get(self, path: str, token: str, params: dict | None = None) -> bytes | None:
        try:
            async with self._client.stream(
                "GET", path, params=params, headers={"Authorization": f"Bearer {token}"}
            ) as response:
                if response.status_code == 404 and path != "/documents":
                    return None
                if response.status_code in (401, 403):
                    raise ToolError("The API denied this user access. Check consent and reconnect.")
                if not 200 <= response.status_code < 300:
                    raise ToolError("The document API is unavailable. Try again later.")
                body = bytearray()
                async for chunk in response.aiter_bytes():
                    body.extend(chunk)
                    if len(body) > MAX_RESPONSE_BYTES:
                        raise ToolError("The API response exceeded the metadata size limit.")
                return bytes(body)
        except httpx.TimeoutException:
            raise ToolError("The document API timed out. Try again later.") from None
        except httpx.HTTPError:
            raise ToolError("The document API could not be reached. Try again later.") from None

    async def list_documents(self, token: str, page: int, page_size: int) -> DocumentPage:
        if page < 1 or not 1 <= page_size <= 100 or (page - 1) * page_size > 2_147_483_647:
            raise ToolError("Use a positive page, pageSize from 1 to 100, and a valid page offset.")
        data = await self._get("/documents", token, {"page": page, "pageSize": page_size})
        try:
            rows = _documents.validate_json(data)
            if len(rows) > page_size:
                raise ToolError("The API returned more documents than the requested page size.")
            return DocumentPage(page=page, pageSize=page_size, documents=rows)
        except ValidationError:
            raise ToolError("The API returned an invalid document metadata response.") from None

    async def get_document(self, token: str, document_id: int) -> DocumentLookup:
        if not 1 <= document_id <= 2_147_483_647:
            raise ToolError("Use a positive 32-bit integer document ID.")
        data = await self._get(f"/documents/{document_id}", token)
        if data is None:
            return DocumentLookup(found=False)
        try:
            document = DocumentMetadata.model_validate_json(data)
            if document.id != document_id:
                raise ToolError("The API returned metadata for a different document ID.")
            return DocumentLookup(found=True, document=document)
        except ValidationError:
            raise ToolError("The API returned an invalid document metadata response.") from None
