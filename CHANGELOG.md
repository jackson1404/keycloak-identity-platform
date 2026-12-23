# Changelog

## Unreleased — API audience enforcement

- Require `agent-gateway-api` as the access token audience, retaining issuer, signature, expiry, token type, `azp`, and role checks.
- Add `KEYCLOAK_AUDIENCE` to backend settings and Compose.
- Extend existing token tests with single and multiple audiences and signed wrong/missing-audience tokens.
- Document Keycloak audience scope configuration and the migration to newly issued access tokens.

## Previous milestone — Protected backend integration

- FastAPI service that validates Keycloak access tokens using issuer, JWKS signature, expiry, token type and `azp`.
- `GET /api/me` and role-protected `GET /api/manager/summary` endpoints with `401`/`403` handling.
- React app calls the protected API with an Authorization Bearer header and displays responses without exposing tokens.
- Backend Docker Compose service, CMD verification script, tests and documentation.
- Backend unit tests passed locally (11 passed); live browser verification pending.

## v0.1.0 — Infrastructure Foundation (2026-12-17)

- Initial Docker Compose infrastructure for Keycloak and PostgreSQL.
- Environment template and secret exclusions.
- Architecture and local setup documentation.
- CMD and PowerShell verification scripts; six CMD checks passed in local development.
- Permanent administrator setup, temporary administrator removal and persistence verified as reported by the developer.

Local development milestone; not production-ready. Git tag pending publication.
