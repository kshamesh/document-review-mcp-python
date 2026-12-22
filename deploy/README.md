# Deploy the separate Python MCP service

This creates `ca-document-review-mcp-python` beside the existing .NET API in the
learning-lab resource group. It reuses the Container Apps environment, ACR and its
pull identity. It does not replace the API or its working MCP endpoint.

## 1. Register the Python MCP resource in Entra

Create a **new app registration** called `DocumentReview.PythonMcp` in the existing
tenant, using accounts in this organizational directory only. Record the tenant ID
and the new application's client ID as `MCP_CLIENT_ID`.

On this new registration:

1. In the manifest, set `api.requestedAccessTokenVersion` to `2`.
2. Under **Expose an API**, initially use `api://<MCP_CLIENT_ID>` and add a delegated
   scope named `access_as_user`. Use clear consent text such as “Read document metadata
   through Document Review Python MCP.”
3. Under **API permissions → My APIs**, add **delegated** `access_as_user` from the
   existing `DocumentReview.Api` application. Record that existing API's client ID.
   Grant tenant admin consent for that downstream permission. OBO cannot display
   an interactive consent window during a tool call.
4. Create a client secret for this **Python MCP resource application**. Keep its value
   locally; it is the OBO credential. Note its expiry for later rotation.

The Python app ID must differ from the existing .NET API app ID. No redirect URI
is needed on the Python resource registration: ChatGPT's OAuth client is a different
registration, configured in step 4.

| Identity | Purpose | Secret used by |
| --- | --- | --- |
| Existing `DocumentReview.Api` | Owns REST API scopes and document authorization | Existing API setup |
| New `DocumentReview.PythonMcp` | Receives MCP tokens; exchanges them for API tokens | Python server, for OBO |
| New `DocumentReview.ChatGPT.Python` client | Performs ChatGPT's user sign-in | ChatGPT, for OAuth code redemption |

## 2. Check Azure prerequisites

Run from an interactive PowerShell terminal with Azure CLI and its `containerapp`
extension available. Sign in and select the intended subscription before deployment.
The script prints the selected subscription so you can check where it is deploying.

These defaults follow the learning-lab naming convention; override them if names differ.
Your registry name, tenant ID and API ID/URL are required inputs, supplied locally.

| Resource | Default |
| --- | --- |
| Resource group | `rg-document-review-lab` |
| Container Apps environment | `cae-document-review-lab` |
| Registry | Required `RegistryName` parameter; your existing ACR name |
| AcrPull identity | `id-document-review-pull` |
| New Container App | `ca-document-review-mcp-python` |

The existing identity must have `AcrPull` on this registry. Your signed-in identity
needs permissions to build an image in ACR, deploy the Container App and assign
the existing managed identity to it. The ACR admin account remains disabled.

```powershell
az account show --query "{Name:name,State:state}" --output table
az bicep install
```

`az bicep install` installs the local template compiler. It does not create Azure
resources. The deployment script resolves the existing environment's location.

## 3. Build and deploy

From the repository root:

```powershell
$deployment = @{
    McpClientId = '<NEW_MCP_CLIENT_ID>'
    TenantId = (az account show --query tenantId --output tsv)
    ApiClientId = '<EXISTING_DOTNET_API_CLIENT_ID>'
    ApiBaseUrl = 'https://<existing-api-host>'
    RegistryName = '<existing-acr-name>'
    ImageTag = 'python-v1'
}
.\deploy\deploy.ps1 @deployment
```

The script builds and pushes `document-review-mcp-python:python-v1` using **ACR Tasks**,
then deploys `main.bicep`. Use a new image tag for each release. Docker Desktop is not
required for this deployment path.

When Azure CLI asks for `mcpClientSecret`, enter the **Python MCP app's OBO secret**
from step 1. Azure CLI masks secure-string parameter input. The script deliberately
does not accept a plain-text secret argument or write a parameter file. Run it in
an interactive terminal so this prompt can work. Do not pass the secret via command
history or commit it to this repository.

Bicep stores the credential as a Container Apps secret reference. The container runs
as a non-root user, exposes HTTPS ingress on port 8080, and uses 0.25 vCPU / 0.5 GiB.
It scales from zero to one replica, so the first request after inactivity can be slow.
Readiness checks confirm that the service has initialized; they do not call the API.

The deployment outputs `publicBaseUrl`, `mcpUrl`, `mcpScope` and `metadataUrl`.
The MCP URL follows this pattern:

```text
https://ca-document-review-mcp-python.<environment-domain>/mcp
```

**Use the actual output**, especially if an environment or app name changes.
The template affects only the new Container App; it references the existing environment
and identity. It does not create a database or alter the existing API's settings.

## 4. Finish the resource URI and ChatGPT OAuth client

In the **Python MCP resource registration**, add the exact output `mcpUrl` as an
`identifierUris` entry, retaining `api://<MCP_CLIENT_ID>` if already present. The URI
has `/mcp` and **no trailing slash**. Its `access_as_user` scope must then be available
as the output `mcpScope`, for example:

```text
https://<new-python-host>/mcp/access_as_user
```

This mapping matters: ChatGPT sends the canonical MCP URL as the OAuth `resource`.
That resource and the scope must identify the **same Python registration**, otherwise
Entra returns `invalid_target`. Setting v2 tokens before adding the HTTPS identifier
is important; if tenant policy still rejects it, resolve that policy with the tenant
administrator instead of changing identifiers on the existing API.

Create a new **single-tenant OAuth client** registration called
`DocumentReview.ChatGPT.Python`. Add the new Python MCP delegated scope under
**API permissions** and grant consent. Create a client secret for this client;
this is a different credential from the server's OBO secret.

In ChatGPT, create a **new custom MCP app**, for example `Document Review Python`,
using the output `mcpUrl`. Copy the callback URL shown for this new connection and
add it to this OAuth client's **Web** redirect URIs exactly. Keep the existing
Document Review connector available during comparison.

Use these settings in the advanced OAuth form when those controls are shown:

| Setting | Value |
| --- | --- |
| Registration method | User-defined OAuth client |
| OAuth client ID | `DocumentReview.ChatGPT.Python` client ID |
| OAuth client secret | That ChatGPT client's secret value |
| Token endpoint authentication | `client_secret_post` |
| Default scopes | Output `mcpScope` |
| Base scopes | `offline_access` for refresh-token support |
| Resource | Output `mcpUrl` |
| PKCE | Enabled; `S256` |
| OIDC | Not required for this single-tenant lab; leave off initially |

Do not manually invent registration endpoints. This server uses pre-registered OAuth
clients and does not supply a DCR endpoint. Entra may advertise additional registration
approaches; user-defined credentials keep this lab explicit.

The server advertises this authorization-server identifier:

```text
https://login.microsoftonline.com/<TENANT_ID>/oauth21/2026-08
```

Clients discover the sign-in and token endpoints from its metadata, including PKCE
`S256` support. This profile changes OAuth discovery; v2 **access tokens** still have
issuer `https://login.microsoftonline.com/<TENANT_ID>/v2.0` and audience equal to the
Python MCP application's GUID. The downstream OBO token has the .NET API's audience.

## 5. Verify and compare

```powershell
$pythonOrigin = "https://<output-public-host>"
curl.exe -i "$pythonOrigin/health/live"
curl.exe -i "$pythonOrigin/.well-known/oauth-protected-resource/mcp"
curl.exe -i -X POST "$pythonOrigin/mcp" -H "Content-Type: application/json" -d '{}'
```

Expect `200`, `200` and an unauthenticated `401` with a discovery challenge.
The metadata's resource, scopes and host must match the deployment output.

Connect `Document Review Python` in a new ChatGPT conversation, sign in to Microsoft,
and try:

1. “List the document metadata using Document Review Python.”
2. “Get document `<an ID returned by the list>`.”
3. “Count all documents, reading successive pages if necessary.”

Compare IDs and status with the React app pointing at the **Azure API**. Both MCP
implementations should read the same API records. A frontend still using localhost
will read a different database. Reconnect after changing OAuth scopes or consent.

| Symptom | First check |
| --- | --- |
| `invalid_target` | Canonical `/mcp` identifier URI and fully qualified scope belong to the Python resource registration |
| `AADSTS65001` / OBO consent failure | Python MCP has admin-consented delegated permission to the existing REST API |
| `invalid_client` | Correct client ID/secret pair; OBO credential and ChatGPT OAuth credential are distinct |
| MCP `401` after sign-in | v2 access token, correct Python audience, tenant and `access_as_user` scope |
| Tool reports API access denied | Downstream API permissions and the signed-in user's authorization |
| Empty or different list | React/API base URL and the existing ephemeral API database |
| Slow first connection | Container App cold start; inspect the new app's startup logs |

Do not paste token contents or secrets into support messages. No full Azure OAuth/OBO
round trip is verified by the offline test suite; complete this check after deployment.

## Cost and rollback

The new app permits scale to zero, but image builds, registry storage, logs, networking
and active compute can incur charges. Configure a budget alert in the subscription;
this repository does not change your existing budgets or promise a zero-cost deployment.

Use the existing .NET connector to fall back immediately. To roll back a Python release,
deploy a previous known image tag **without rebuilding it**:

```powershell
$deployment.ImageTag = 'python-v1'
.\deploy\deploy.ps1 @deployment -SkipBuild
```

Keep release tags unique and do not overwrite them, so the previous image remains
available. To remove only this service:

```powershell
az containerapp delete --name ca-document-review-mcp-python --resource-group rg-document-review-lab --yes
```

This command does not delete the resource group, ACR, existing API or its documents.
Remove the separate Python Entra registrations and client secrets when you finish the
lab, and delete unused Python image tags according to your retention needs.

References: [Microsoft's MCP/Entra resource mapping](https://learn.microsoft.com/en-us/entra/agent-id/secure-mcp-server-with-entra-id),
[OAuth profile and discovery paths](https://learn.microsoft.com/en-us/entra/identity-platform/oauth-oidc-protocol-versions),
[OBO consent and audience rules](https://learn.microsoft.com/en-us/entra/identity-platform/v2-oauth2-on-behalf-of-flow).
