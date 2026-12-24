# Architecture

```mermaid
flowchart TD
    Browser[Local browser] -->|OIDC login and admin console| KC[Keycloak container]
    Browser -->|Bearer user token azp=agent-gateway-ui| API[FastAPI backend container]
    API -->|JWKS public keys| KC
    API -->|Standard Token Exchange<br/>requester agent-gateway-api| KC
    API -->|delegated token only<br/>POST /internal/tasks| WR[Wallet resource container]
    API -->|dispatch key + delegated token<br/>POST /tasks/execute| Agent[Agent service container<br/>confidential client assistant-agent]
    Agent -->|Client Credentials grant| KC
    Agent -->|machine token + delegated token<br/>POST /api/wallet/balance| WR
    WR -->|JWKS public keys| KC
    KC -->|Internal JDBC connection| PG[PostgreSQL container]
    PG --> Volume[(Persistent volume)]
```

Only Keycloak port 8080 and backend port 8000 are published, bound to loopback. PostgreSQL has no published host port. The agent service (8001) and wallet resource (8002) are default Compose services with no host ports. The identity platform owns identity configuration and token issuance; consuming services own token validation and business authorization.

The backend validates access tokens with Keycloak's JWKS and issuer, validates the intended API audience (`agent-gateway-api`), then separates caller classes by authorized party (`azp`): human endpoints require `azp=agent-gateway-ui`, while `GET /api/agent/identity` requires `azp=assistant-agent` and the least-privilege role `ai-agent`. Roles, permission scopes and wallet ownership are enforced independently of `azp`.

For delegated wallet balance, the backend additionally requires realm role `wallet-reader` and scope `wallet:balance:read`, then exchanges the user's token at Keycloak for a token issued to `agent-gateway-api` with audience `wallet-resource-api`. It validates the exchanged token (signature, issuer, expiry, type, audience, `azp`, subject, wallet scope and scope-subset rule), creates a single-use task at the wallet resource, and dispatches the task to the agent. The agent's Client Credentials token proves only its machine identity; the delegated user token is carried separately as `X-Delegated-Authorization` and has authority for only one bound task. The wallet resource independently verifies both tokens, user ownership, task binding, expiry and atomic single use. Wallet balances are deterministic simulations with no real funds.

The wallet task store is in memory in a single wallet-resource instance. Tasks are lost on restart and are not shared across replicas; production hardening requires durable task/audit storage, HTTPS, secret rotation, rate limiting and sender-constrained tokens where appropriate. No direct application access to Keycloak database tables is intended. ID-JAG remains future work and requires verified compatible issuer and receiver implementations; separate repositories alone do not establish separate authorization domains.
