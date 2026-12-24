# Changelog

## Unreleased

### User-delegated wallet balance (Stage 7)

- Implement Keycloak OAuth 2.0 Standard Token Exchange from `agent-gateway-api` to audience `wallet-resource-api` for scope `wallet:balance:read`, with strict delegated-token checks for signature, issuer, expiry, type, audience, `azp`, subject, wallet scopes and scope subset of the user token.
- Add deterministic simulated wallets in `backend/app/wallets.py` and `wallet-resource/app/wallets.py`: `wallet-<sha256(sub)[:12]>-main` and `-savings`, with balances derived from subject and wallet ID. No real funds are involved.
- Add backend endpoints `GET /api/wallets` and `POST /api/agent/wallet-balance` requiring `wallet-reader`, `wallet:balance:read` and ownership before exchange, then creating a single-use task and dispatching it through the agent.
- Add independent FastAPI `wallet-resource/` service with `POST /internal/tasks` (delegated token only) and `POST /api/wallet/balance` (machine token plus `X-Delegated-Authorization`). The thread-safe in-memory task store keeps only a SHA-256 token hash, binds user/wallet/operation/scope/agent/clients, caps expiry at the delegated token expiry and consumes tasks atomically once.
- Extend the Python agent service into a FastAPI dispatcher on internal port 8001: add `POST /tasks/execute` protected by `X-Dispatch-Key`, validate task bindings, forward only task metadata plus the delegated token separately from its Client Credentials token, and add `probe-wallet` for the machine-only denial check.
- Add React **Agent Playground**: wallet policy readiness, refresh, allowed simulated balance result with task evidence, and unowned-wallet `403` probe; no tokens, secrets or hashes are displayed.
- Update Compose to run `agent` and `wallet-resource` by default without published host ports or the optional `agent` profile; add `.env.example` placeholders for `BACKEND_CLIENT_ID`, `BACKEND_CLIENT_SECRET` and `AGENT_DISPATCH_API_KEY`; add `scripts\verify-delegation.cmd` and update `scripts\verify-agent.cmd`.
- Add [delegated authorization documentation](docs/delegated-authorization.md) covering Keycloak setup including the requester audience mapper and agent wallet audience, configuration, endpoints, security properties, troubleshooting and verification.
- Automated tests passed locally: backend 94 passed, agent 33 passed, wallet-resource 67 passed, frontend production build passed, Compose configuration valid. Live Docker images built and all five services are healthy; `verify.cmd` 6/6 and `verify-backend.cmd` 2/2 passed, while `verify-agent.cmd` (1/3) and `verify-delegation.cmd` (5/6) are blocked by a local `AGENT_CLIENT_SECRET` mismatch, missing exchange/dispatch secrets, and the pending `wallet-resource-api-audience` mapping. Full allowed/denied browser verification remains pending those local setup steps.

### AI agent machine identity (Stage 6)

- Add confidential agent service under `agent/` using OAuth 2.0 Client Credentials with in-memory token caching and reacquisition; no refresh token is assumed. Retries once with a fresh token after `401`.
- Add `GET /api/agent/identity` requiring `azp=assistant-agent`, audience `agent-gateway-api`, and least-privilege realm role `ai-agent`; returns agent identity with `delegated_user: null`.
- Keep human endpoints restricted to `azp=agent-gateway-ui`; parameterize expected `azp` per caller class in token verification.
- Extend backend tests with machine-token acceptance, missing role (`403`), wrong/missing audience, expired/wrong-type tokens, human-token denial on agent endpoint, and agent-token denial on human endpoints.
- Add Stage 6 Keycloak setup guide, optional `agent` Compose profile, `AGENT_CLIENT_SECRET` local `.env` placeholder, `scripts\verify-agent.cmd`, and frontend human-token probe button.
- Automated tests passed locally (backend 32 passed; agent 8 passed); live agent verification pending after Keycloak client setup.

### API audience enforcement (Stage 5)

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
