targetScope = 'resourceGroup'

@description('Existing Container Apps environment in the deployment resource group.')
param environmentName string = 'cae-document-review-lab'

@description('Existing AcrPull user-assigned managed identity in the same resource group.')
param pullIdentityName string = 'id-document-review-pull'

param appName string = 'ca-document-review-mcp-python'
param location string = resourceGroup().location
param acrLoginServer string
param imageTag string
param tenantId string

@description('Client ID of the separate Python MCP API registration, NOT the ChatGPT client.')
param mcpClientId string

@secure()
@description('OBO credential owned by the Python MCP API registration.')
param mcpClientSecret string

param apiClientId string
param apiBaseUrl string

resource environment 'Microsoft.App/managedEnvironments@2025-01-01' existing = {
  name: environmentName
}

resource pullIdentity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' existing = {
  name: pullIdentityName
}

var publicHost = '${appName}.${environment.properties.defaultDomain}'
var publicBaseUrl = 'https://${publicHost}'

resource app 'Microsoft.App/containerApps@2025-01-01' = {
  name: appName
  location: location
  tags: {
    project: 'document-review'
    environment: 'learning'
    component: 'python-mcp'
  }
  identity: {
    type: 'UserAssigned'
    userAssignedIdentities: {
      '${pullIdentity.id}': {}
    }
  }
  properties: {
    managedEnvironmentId: environment.id
    workloadProfileName: 'Consumption'
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: {
        external: true
        targetPort: 8080
        transport: 'auto'
        allowInsecure: false
      }
      registries: [
        {
          server: acrLoginServer
          identity: pullIdentity.id
        }
      ]
      secrets: [
        {
          name: 'entra-obo-client-secret'
          value: mcpClientSecret
        }
      ]
    }
    template: {
      containers: [
        {
          name: 'mcp'
          image: '${acrLoginServer}/document-review-mcp-python:${imageTag}'
          resources: {
            cpu: json('0.25')
            memory: '0.5Gi'
          }
          env: [
            {
              name: 'DOCUMENT_REVIEW_TENANT_ID'
              value: tenantId
            }
            {
              name: 'DOCUMENT_REVIEW_MCP_CLIENT_ID'
              value: mcpClientId
            }
            {
              name: 'DOCUMENT_REVIEW_MCP_CLIENT_SECRET'
              secretRef: 'entra-obo-client-secret'
            }
            {
              name: 'DOCUMENT_REVIEW_API_CLIENT_ID'
              value: apiClientId
            }
            {
              name: 'DOCUMENT_REVIEW_API_BASE_URL'
              value: apiBaseUrl
            }
            {
              name: 'DOCUMENT_REVIEW_PUBLIC_BASE_URL'
              value: publicBaseUrl
            }
            {
              name: 'DOCUMENT_REVIEW_PORT'
              value: '8080'
            }
          ]
          probes: [
            {
              type: 'Startup'
              httpGet: {
                path: '/health/live'
                port: 8080
                scheme: 'HTTP'
              }
              periodSeconds: 5
              failureThreshold: 30
              timeoutSeconds: 2
            }
            {
              type: 'Liveness'
              httpGet: {
                path: '/health/live'
                port: 8080
                scheme: 'HTTP'
              }
              periodSeconds: 30
              failureThreshold: 3
              timeoutSeconds: 2
            }
            {
              type: 'Readiness'
              httpGet: {
                path: '/health/ready'
                port: 8080
                scheme: 'HTTP'
              }
              periodSeconds: 10
              failureThreshold: 3
              timeoutSeconds: 2
            }
          ]
        }
      ]
      scale: {
        minReplicas: 0
        maxReplicas: 1
      }
    }
  }
}

output resourceId string = app.id
output publicBaseUrl string = publicBaseUrl
output mcpUrl string = '${publicBaseUrl}/mcp'
output mcpScope string = '${publicBaseUrl}/mcp/access_as_user'
output metadataUrl string = '${publicBaseUrl}/.well-known/oauth-protected-resource/mcp'
