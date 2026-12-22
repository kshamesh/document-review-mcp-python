# Document Review MCP (Python)

A separate, authenticated **FastMCP service** that exposes the existing Document Review
.NET REST API to AI clients. It has its own Python package, Docker image and Azure
Container App. It does not require changes to the React app or the existing API.

The first version supports the two read-only tools used by the existing .NET MCP server:

| Tool | Arguments | Result |
| --- | --- | --- |
| `list_documents` | `page=1`, `pageSize=20` (maximum 100) | `{page, pageSize, documents}` |
| `get_document` | Positive integer `id` | `{found, document}`; `found=false` for a missing ID |

Document metadata contains `id`, `name`, `description`, `status` and `version`.
Reviewer identities, file contents, uploads, approvals and extraction actions are not
exposed. Listing returns **one page**, not a total count. To count all documents,
continue until a page contains fewer than `pageSize` records; concurrent changes can
affect the result.

## How it connects

Think of this service as a new reception desk for the same document office. ChatGPT
signs in to the Python service; the service exchanges that user's token for a token
addressed to the existing document API. The documents remain in the API's database.

1. ChatGPT obtains a delegated Entra token for the **new Python MCP app registration**.
2. FastMCP validates its signature, issuer, audience, lifetime, tenant and scope.
3. Entra's on-behalf-of (OBO) flow issues a separate token for **DocumentReview.Api**.
4. The adapter calls `GET /documents` or `GET /documents/{id}` using that API token.

Incoming MCP tokens are never forwarded to the document API. The Python service has
no document database or shared user token. See [the Azure guide](deploy/README.md)
for the app registrations and deployment steps.

## Run locally

Use Python 3.12 and [uv](https://docs.astral.sh/uv/getting-started/installation/).
The lockfile records the tested dependency set, including FastMCP 4.2.11.

In PowerShell:

```powershell
uv sync --locked
Copy-Item .env.example .env
# Edit .env locally with your tenant ID, API ID/URL, NEW MCP ID and its OBO secret.
uv run document-review-mcp
```

The `.env` and `.env.*` files are ignored by Git and excluded from Docker builds.
Do not paste secrets or access tokens into chat, commit them, or enable HTTP debug
logging when using real credentials. Configuration is required; there is no anonymous
development mode. The server accepts loopback HTTP for local work and requires HTTPS
for other origins.

```powershell
curl.exe -i http://localhost:8080/health/live
curl.exe -i http://localhost:8080/.well-known/oauth-protected-resource/mcp
```

Both return `200`. An unauthenticated MCP **POST** returns `401` and an OAuth discovery
challenge. A valid sign-in for the *new MCP resource* is required to call tools.
Health checks report process/startup state; they do not prove that Entra consent or
the downstream API is working. Use MCP Inspector with a separately registered local
OAuth client for authenticated local testing. ChatGPT needs the public HTTPS deployment.

## Build a container

```powershell
docker build -t document-review-mcp-python:local .
docker run --rm --name document-review-mcp-python-local --env-file .env -p 127.0.0.1:8080:8080 document-review-mcp-python:local
```

The image installs the package without development dependencies and runs as UID
10001. Configuration is supplied at runtime. Azure deployment can build this image
in ACR, so Docker Desktop is optional on the deployment machine.

## Verify changes

```powershell
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run pytest --cov=document_review_mcp --cov-report=term-missing
uv build
```

Tests exercise the actual authenticated HTTP transport, both tools, JWT validation,
OBO boundaries, pagination, response filtering and upstream failures. Tests use local
signing keys and mocked Entra/API responses; they do not sign into Azure or modify
live documents. GitHub CI also builds the container, compiles Bicep and parses the
PowerShell deployment script. CI does not deploy anything or require Azure secrets.

## Project map

| Path | Responsibility |
| --- | --- |
| `src/document_review_mcp/config.py` | Required environment configuration and resource URLs |
| `src/document_review_mcp/auth.py` | Entra validation and delegated OBO exchange |
| `src/document_review_mcp/api.py` | Bounded, GET-only REST adapter |
| `src/document_review_mcp/server.py` | Tools, HTTP transport, lifecycle and health checks |
| `tests/` | Offline unit and HTTP integration tests |
| `deploy/` | Azure Bicep, PowerShell deployment script and setup guide |

## Current boundaries

This is an initial learning-lab service. It deliberately relies on the API's current
storage and authorization. The upstream database may be ephemeral, and no Cosmos DB
or Blob Storage migration is included. The downstream permission is the API's existing
`access_as_user`; the MCP adapter itself exposes only GET operations.

HTTP sessions are stateless. OBO credentials are scoped to each call, with no persistent
cross-request token cache. This favors a clear user boundary over token-exchange
throughput; reconsider caching and managed credential storage before larger-scale use.
The adapter limits response bodies to 2 MiB, uses timeouts, refuses redirects and
returns sanitized errors. These checks complement the API's own permissions.

A working deployment still requires the new Entra registration, delegated consent,
an OBO credential and a new AI-client connection. Automated tests do not establish
that those tenant-specific settings are correct.

Primary references: [FastMCP Azure integration](https://gofastmcp.com/docs/integrations/azure),
[remote OAuth](https://gofastmcp.com/docs/servers/auth/remote-oauth),
[Microsoft MCP authentication](https://learn.microsoft.com/en-us/entra/agent-id/secure-mcp-server-with-entra-id)
and [Entra OBO](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-on-behalf-of-flow).
