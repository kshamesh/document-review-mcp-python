"""Public metadata only: reviewer identities and document bytes are never exposed."""

from pydantic import BaseModel, ConfigDict, Field


class DocumentMetadata(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")

    id: int = Field(ge=1, le=2_147_483_647)
    name: str
    description: str | None = None
    status: str
    version: int = Field(ge=1)


class DocumentPage(BaseModel):
    page: int
    pageSize: int
    documents: list[DocumentMetadata]


class DocumentLookup(BaseModel):
    found: bool
    document: DocumentMetadata | None = None
