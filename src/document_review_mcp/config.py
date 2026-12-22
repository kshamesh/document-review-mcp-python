"""Validated configuration; importing the package never reads credentials."""

from ipaddress import ip_address
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def validate_origin(value: str) -> str:
    parsed = urlsplit(value)
    if (
        not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise ValueError("Use an origin without credentials, path, query or fragment")
    local = parsed.hostname.lower() == "localhost"
    try:
        local = local or ip_address(parsed.hostname).is_loopback
    except ValueError:
        pass
    if parsed.scheme != "https" and not (parsed.scheme == "http" and local):
        raise ValueError("HTTPS is required except for loopback HTTP development")
    _ = parsed.port  # Validate the port even when it is not used directly.
    return value.rstrip("/")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="DOCUMENT_REVIEW_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    tenant_id: UUID
    mcp_client_id: UUID
    mcp_client_secret: SecretStr
    api_client_id: UUID
    api_base_url: str
    public_base_url: str
    port: int = Field(default=8080, ge=1, le=65535)
    request_timeout_seconds: float = Field(default=15.0, gt=0, le=60)

    @field_validator("api_base_url", "public_base_url")
    @classmethod
    def valid_origin(cls, value: str) -> str:
        return validate_origin(value)

    @field_validator("mcp_client_secret")
    @classmethod
    def nonempty_secret(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().strip():
            raise ValueError("The MCP application's OBO client secret is required")
        return value

    @model_validator(mode="after")
    def different_audiences(self) -> "Settings":
        if self.mcp_client_id == self.api_client_id:
            raise ValueError("The MCP gateway and downstream API need separate app registrations")
        return self

    @property
    def resource_url(self) -> str:
        return f"{self.public_base_url}/mcp"

    @property
    def mcp_scope(self) -> str:
        return f"{self.resource_url}/access_as_user"

    @property
    def api_scope(self) -> str:
        return f"api://{self.api_client_id}/access_as_user"

    @property
    def authorization_server(self) -> str:
        # Entra's MCP OAuth profile advertises S256 support. Token issuer remains /v2.0.
        return f"https://login.microsoftonline.com/{self.tenant_id}/oauth21/2026-08"
