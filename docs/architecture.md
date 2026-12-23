# Architecture

```mermaid
flowchart TD
    Browser[Local browser] -->|OIDC login and admin console| KC[Keycloak container]
    Browser -->|Bearer access token| API[FastAPI backend container]
    API -->|JWKS public keys| KC
    KC -->|Internal JDBC connection| PG[PostgreSQL container]
    PG --> Volume[(Persistent volume)]
```

Only Keycloak port 8080 and backend port 8000 are published, bound to loopback. PostgreSQL has no published host port. The identity platform owns identity configuration and token issuance; consuming applications own token validation and business authorization. The backend validates access tokens with Keycloak's JWKS and issuer, validates the intended API audience and authorized frontend client, then enforces realm roles independently of the React interface. No direct application access to Keycloak database tables is intended.

Future ID-JAG work requires verified compatible issuer and receiver implementations; separate repositories alone do not establish separate authorization domains.
