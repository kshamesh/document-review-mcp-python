"""Entra resource-server validation and delegated downstream token exchange."""

from collections.abc import Callable
from uuid import UUID

import anyio
from azure.core.exceptions import AzureError
from azure.identity.aio import OnBehalfOfCredential
from fastmcp.exceptions import ToolError
from fastmcp.server.auth import AccessToken
from fastmcp.server.auth.providers.azure import AzureJWTVerifier

from .config import Settings


class EntraVerifier(AzureJWTVerifier):
    def __init__(self, settings: Settings):
        self._settings = settings
        super().__init__(
            tenant_id=str(settings.tenant_id),
            client_id=str(settings.mcp_client_id),
            identifier_uri=settings.resource_url,
            required_scopes=["access_as_user"],
        )

    async def load_access_token(self, token: str) -> AccessToken | None:
        # Signature, issuer, lifetime and scope checks stay in the established verifier.
        verified = await super().load_access_token(token)
        if verified is None:
            return None
        claims = verified.claims
        if (
            claims.get("tid") != str(self._settings.tenant_id)
            or claims.get("aud") != str(self._settings.mcp_client_id)
            or claims.get("ver") != "2.0"
            or not isinstance(claims.get("scp"), str)
            or verified.expires_at is None
        ):
            return None
        try:
            UUID(claims["oid"])
        except (ValueError, TypeError, KeyError, AttributeError):
            return None
        return verified


class OboTokenExchange:
    def __init__(self, settings: Settings, credential_factory: Callable = OnBehalfOfCredential):
        self._settings = settings
        self._credential_factory = credential_factory

    async def exchange(self, incoming_token: str) -> str:
        try:
            # Per-request credentials avoid sharing assertion-bound state between users.
            # No incoming MCP token is sent to the document API.
            with anyio.fail_after(self._settings.request_timeout_seconds):
                async with self._credential_factory(
                    tenant_id=str(self._settings.tenant_id),
                    client_id=str(self._settings.mcp_client_id),
                    client_secret=self._settings.mcp_client_secret.get_secret_value(),
                    user_assertion=incoming_token,
                ) as credential:
                    downstream = await credential.get_token(self._settings.api_scope)
            if not downstream.token or downstream.token == incoming_token:
                raise ToolError(
                    "The API token exchange did not return a distinct downstream token."
                )
            return downstream.token
        except TimeoutError:
            raise ToolError("The API token exchange timed out. Try again later.") from None
        except AzureError:
            # Provider error descriptions may contain claims or authentication context.
            raise ToolError(
                "The API token exchange failed. Check delegated consent and reconnect the app."
            ) from None
