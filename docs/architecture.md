# Architecture

```mermaid
flowchart TD
    Browser[Local browser] -->|OIDC login and admin console| KC[Keycloak container]
    Browser -->|Bearer user access token azp=agent-gateway-ui| API[FastAPI backend container]
    Agent[Agent service container<br/>confidential client assistant-agent] -->|Client Credentials grant| KC
    Agent -->|Bearer machine token azp=assistant-agent| API
    API -->|JWKS public keys| KC
    KC -->|Internal JDBC connection| PG[PostgreSQL container]
    PG --> Volume[(Persistent volume)]
```

Only Keycloak port 8080 and backend port 8000 are published, bound to loopback. PostgreSQL has no published host port. The agent service is behind the optional Compose `agent` profile and has no published port. The identity platform owns identity configuration and token issuance; consuming applications own token validation and business authorization.

The backend validates access tokens with Keycloak's JWKS and issuer, validates the intended API audience (`agent-gateway-api`), then separates caller classes by authorized party (`azp`) and endpoint: human endpoints require `azp=agent-gateway-ui` and enforce realm roles; the agent endpoint requires `azp=assistant-agent` and the least-privilege role `ai-agent`. A machine token proves the agent's own identity only and is never treated as user-delegated authority. No direct application access to Keycloak database tables is intended.

Future ID-JAG work requires verified compatible issuer and receiver implementations; separate repositories alone do not establish separate authorization domains.
