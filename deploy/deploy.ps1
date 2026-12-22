[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][guid]$McpClientId,
    [Parameter(Mandatory = $true)][ValidatePattern('^[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}$')][string]$ImageTag,
    [Parameter(Mandatory = $true)][guid]$TenantId,
    [Parameter(Mandatory = $true)][guid]$ApiClientId,
    [Parameter(Mandatory = $true)][string]$ApiBaseUrl,
    [Parameter(Mandatory = $true)][string]$RegistryName,
    [string]$ResourceGroup = 'rg-document-review-lab',
    [string]$EnvironmentName = 'cae-document-review-lab',
    [string]$PullIdentityName = 'id-document-review-pull',
    [string]$AppName = 'ca-document-review-mcp-python',
    [switch]$SkipBuild
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
Get-Command az -ErrorAction Stop | Out-Null

function Invoke-Az {
    param([string[]]$AzArguments)
    & az @AzArguments
    if ($LASTEXITCODE -ne 0) { throw 'Azure CLI command failed. See the preceding error.' }
}

Invoke-Az -AzArguments @('account', 'show', '--query', '{Name:name,State:state}', '--output', 'table')
$environmentLocation = Invoke-Az -AzArguments @(
    'containerapp', 'env', 'show', '--name', $EnvironmentName,
    '--resource-group', $ResourceGroup, '--query', 'location', '--output', 'tsv'
)
if (-not $environmentLocation) { throw 'The existing Container Apps environment could not be resolved.' }

if ($SkipBuild) {
    # Verify the selected existing image before deploying, including rollback releases.
    Invoke-Az -AzArguments @(
        'acr', 'repository', 'show', '--name', $RegistryName,
        '--image', "document-review-mcp-python:$ImageTag", '--query', 'digest', '--output', 'tsv'
    )
} else {
    # Builds in ACR: Docker Desktop is not required on the deployment machine.
    Invoke-Az -AzArguments @(
        'acr', 'build', '--registry', $RegistryName,
        '--image', "document-review-mcp-python:$ImageTag",
        '--file', (Join-Path $projectRoot 'Dockerfile'), $projectRoot
    )
}

# mcpClientSecret is deliberately omitted. Azure CLI prompts for this secure template
# parameter; it is not placed in command history, a parameters file, or Git.
$deploymentName = "python-mcp-$(Get-Date -Format 'yyyyMMddHHmmss')"
Invoke-Az -AzArguments @(
    'deployment', 'group', 'create', '--resource-group', $ResourceGroup,
    '--name', $deploymentName, '--template-file', (Join-Path $PSScriptRoot 'main.bicep'),
    '--parameters', "mcpClientId=$McpClientId", "imageTag=$ImageTag",
    "tenantId=$TenantId", "apiClientId=$ApiClientId", "apiBaseUrl=$ApiBaseUrl",
    "environmentName=$EnvironmentName", "pullIdentityName=$PullIdentityName",
    "appName=$AppName", "acrLoginServer=$RegistryName.azurecr.io", "location=$environmentLocation",
    '--query', 'properties.outputs', '--output', 'json'
)

Write-Host 'Deployment completed. Register the output mcpUrl on the MCP API app before connecting ChatGPT.'
