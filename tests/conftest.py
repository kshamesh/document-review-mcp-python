import time

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from document_review_mcp.auth import EntraVerifier
from document_review_mcp.config import Settings

TENANT = "11111111-1111-1111-1111-111111111111"
MCP_APP = "22222222-2222-2222-2222-222222222222"
API_APP = "33333333-3333-3333-3333-333333333333"
USER = "44444444-4444-4444-4444-444444444444"


@pytest.fixture
def settings():
    return Settings(
        _env_file=None,
        tenant_id=TENANT,
        mcp_client_id=MCP_APP,
        api_client_id=API_APP,
        mcp_client_secret="test-only-secret",
        api_base_url="https://api.example.test",
        public_base_url="https://mcp.example.test",
    )


@pytest.fixture(scope="session")
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def verifier(settings, signing_key):
    verifier = EntraVerifier(settings)
    # Exercise the real library verifier without outbound JWKS requests in tests.
    verifier.public_key = (
        signing_key.public_key()
        .public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
        .decode()
    )
    return verifier


@pytest.fixture
def token_factory(signing_key):
    def make(overrides=None, remove=()):
        now = int(time.time())
        claims = {
            "iss": f"https://login.microsoftonline.com/{TENANT}/v2.0",
            "aud": MCP_APP,
            "tid": TENANT,
            "oid": USER,
            "sub": "test-user",
            "azp": "55555555-5555-5555-5555-555555555555",
            "scp": "access_as_user",
            "ver": "2.0",
            "iat": now,
            "nbf": now - 5,
            "exp": now + 300,
        }
        claims.update(overrides or {})
        for key in remove:
            claims.pop(key, None)
        return jwt.encode(claims, signing_key, algorithm="RS256")

    return make
