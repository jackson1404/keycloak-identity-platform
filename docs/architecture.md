# Architecture

```mermaid
flowchart TD
    Browser[Local browser] -->|OIDC and admin console| KC[Keycloak container]
    KC -->|Internal JDBC connection| PG[PostgreSQL container]
    PG --> Volume[(Persistent volume)]
```

Only Keycloak port 8080 is published, bound to loopback. PostgreSQL has no published host port. The identity platform owns identity configuration and token issuance; consuming applications own token validation and business authorization. No direct application access to Keycloak database tables is intended.

Future ID-JAG work requires verified compatible issuer and receiver implementations; separate repositories alone do not establish separate authorization domains.
