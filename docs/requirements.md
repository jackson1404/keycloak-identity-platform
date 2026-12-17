# Requirements

## v0.1.0

- Run official Keycloak and PostgreSQL images using Compose.
- Persist identity data across container restarts.
- Keep credentials outside Git and expose Keycloak only on localhost.
- Wait for database readiness before starting Keycloak.
- Verify administrator login and OIDC discovery locally.

## Out of scope

Custom authentication server, application UI, AI agents, production deployment and ID-JAG implementation.
