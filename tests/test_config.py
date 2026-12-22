import pytest
from pydantic import ValidationError

from document_review_mcp.config import Settings, validate_origin


@pytest.mark.parametrize(
    "url",
    [
        "https://api.example.test",
        "http://localhost:8000",
        "http://127.0.0.1:5050",
        "http://[::1]:8080/",
    ],
)
def test_allowed_origins(url):
    assert validate_origin(url) == url.rstrip("/")


@pytest.mark.parametrize(
    "url",
    [
        "http://api.example.test",
        "ftp://localhost",
        "https://user:pass@example.test",
        "https://example.test/documents",
        "https://example.test?key=value",
        "https://example.test#fragment",
        "https://example.test:invalid",
        "//example.test",
    ],
)
def test_rejects_unsafe_or_ambiguous_origins(url):
    with pytest.raises(ValueError):
        validate_origin(url)


def test_configuration_identifies_two_distinct_resources(settings):
    assert settings.resource_url == "https://mcp.example.test/mcp"
    assert settings.mcp_scope == "https://mcp.example.test/mcp/access_as_user"
    assert str(settings.api_client_id) in settings.api_scope
    assert settings.authorization_server.endswith("/oauth21/2026-08")
    assert "test-only-secret" not in repr(settings)


def test_rejects_reusing_api_audience_for_mcp(settings):
    data = settings.model_dump()
    data["mcp_client_id"] = settings.api_client_id
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **data)


def test_missing_configuration_fails_closed(monkeypatch):
    for name in list(__import__("os").environ):
        if name.startswith("DOCUMENT_REVIEW_"):
            monkeypatch.delenv(name)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
