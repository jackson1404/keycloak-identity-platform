# Protected backend API (FastAPI)

Small FastAPI service that validates Keycloak access tokens, enforces realm roles and scopes, and coordinates the delegated wallet-balance flow. It separates human-user endpoints from the machine agent endpoint. It uses deterministic simulated wallets only; it does not trade, move funds, or expose real banking data.

## What it does

- Fetches signing keys from Keycloak's JWKS endpoint and verifies access token signatures (RS256).
- Verifies issuer, expiration, audience (`aud` contains `agent-gateway-api`), token type (`Bearer`), authorized party (`azp`), and required claims.
- Human endpoints require `azp` = `agent-gateway-ui`; agent endpoints require `azp` = `assistant-agent`.
- Reads realm roles from `realm_access.roles` and scopes from `scope` in the validated access token.
- Returns `401` when the token is missing/invalid or from the wrong caller class, `403` when an authenticated caller lacks the required role, scope or wallet ownership, and `503` when delegated flow configuration is missing.
- For `POST /api/agent/wallet-balance`: enforces `wallet-reader` and `wallet:balance:read` before contact with Keycloak, exchanges the user token with Standard Token Exchange, validates the exchanged token and scope subset, creates a single-use task at `wallet-resource`, dispatches it to `agent`, and validates the returned policy evidence.
- Maps exchange, task-creation, dispatch and result-validation failures to sanitized `502` responses.
- Never logs or returns raw tokens, client secrets, dispatch keys or token hashes.

| Method | Path | Access |
| --- | --- | --- |
| `GET` | `/health` | Public health check |
| `GET` | `/api/me` | Valid user access token from the configured realm, issued to `agent-gateway-ui` and intended for this API |
| `GET` | `/api/manager/summary` | Valid user token with `manager` or `app-admin` realm role |
| `GET` | `/api/agent/identity` | Valid machine token issued to confidential client `assistant-agent` with realm role `ai-agent`; returns agent identity only (`delegated_user: null`) |
| `GET` | `/api/wallets` | Valid user token; returns deterministic simulated wallet metadata without balances plus role/scope/configuration readiness |
| `POST` | `/api/agent/wallet-balance` | Valid user token with `wallet-reader`, `wallet:balance:read` and a wallet ID owned by the caller; returns a simulated balance with policy evidence |

## Configuration

The service verifies tokens locally with public keys, but the delegated flow also acts as confidential client `agent-gateway-api` for token exchange and uses a shared dispatch key to call the agent. Without `BACKEND_CLIENT_SECRET` or `AGENT_DISPATCH_API_KEY`, human endpoints still work, but delegated balance requests fail closed with `503`. Secrets must be real local values, never committed.

| Variable | Default | Purpose |
| --- | --- | --- |
| `KEYCLOAK_ISSUER` | `http://localhost:8080/realms/agent-auth-platform` | Expected `iss` claim and reachable realm base URL on the host |
| `KEYCLOAK_JWKS_URL` | `$KEYCLOAK_ISSUER/protocol/openid-connect/certs` | Keycloak JWKS endpoint; overridden in Compose to use the internal service name |
| `KEYCLOAK_TOKEN_URL` | `$KEYCLOAK_ISSUER/protocol/openid-connect/token` | Token endpoint for Standard Token Exchange; internal Keycloak URL in Compose |
| `KEYCLOAK_CLIENT_ID` | `agent-gateway-ui` | Expected `azp` claim on human endpoints |
| `KEYCLOAK_AUDIENCE` | `agent-gateway-api` | Required API recipient in the human `aud` claim (string or list) |
| `KEYCLOAK_AGENT_CLIENT_ID` | `assistant-agent` | Expected `azp` claim on agent endpoints and expected task agent |
| `KEYCLOAK_AGENT_ROLE` | `ai-agent` | Required realm role on the agent identity endpoint |
| `BACKEND_CLIENT_ID` | `agent-gateway-api` | Confidential token-exchange requester client; expected `azp` on exchanged delegated tokens |
| `BACKEND_CLIENT_SECRET` | empty | Basic-auth secret for token exchange; never logged or returned |
| `WALLET_AUDIENCE` | `wallet-resource-api` | Target audience for exchange and delegated-token verification |
| `WALLET_SCOPE` | `wallet:balance:read` | Required scope on human and exchanged tokens for wallet access |
| `WALLET_ROLE` | `wallet-reader` | Required realm role on the human token before exchange |
| `AGENT_SERVICE_URL` | `http://localhost:8001` | Agent task endpoint base URL; `http://agent:8001` in Compose |
| `WALLET_RESOURCE_URL` | `http://localhost:8002` | Wallet task endpoint base URL; `http://wallet-resource:8002` in Compose |
| `AGENT_DISPATCH_API_KEY` | empty | Shared backend-to-agent key sent as `X-Dispatch-Key`; missing returns `503` |
| `DELEGATION_TIMEOUT_SECONDS` | `10` | Timeout for token exchange, task creation and dispatch calls |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated browser origins allowed to call the API; CORS allows `GET` and `POST` |

In Docker Compose the issuer stays `http://localhost:8080/...` because that is the `iss` value inside tokens, while JWKS and token requests use `http://keycloak:8080/...` over the internal Compose network.

## Required Keycloak configuration

Before running the backend, complete:

1. [API audience setup](../docs/api-audience.md): API client, audience mapper and frontend scope.
2. [Agent identity](../docs/agent-identity.md): `assistant-agent` client, `ai-agent` role and service account role.
3. [Delegated wallet balance](../docs/delegated-authorization.md): `wallet-resource-api` client, `wallet-reader` role, `wallet:balance:read` scope, Standard Token Exchange on `agent-gateway-api`, its Optional wallet scope, the `wallet-resource-api-audience` scope mapped to both `agent-gateway-api` and `assistant-agent`, and local secrets.

The existing realm import is a roles/groups baseline; it does not create these clients. Log out and sign in again after mapping changes to obtain a fresh access token.

## Run with Docker Compose (recommended)

From the repository root in Windows CMD:

```cmd
docker compose up -d --build
docker compose ps
scripts\verify-backend.cmd
```

Keycloak and PostgreSQL keep their existing settings. The backend is published only on `127.0.0.1:8000`.

## Run locally with Python (optional)

From the repository root in Windows CMD:

```cmd
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Keep this terminal open while using the frontend. To exercise the delegated flow locally without Compose, also run `agent` and `wallet-resource` individually with their local environment variables. API docs are available at http://localhost:8000/docs while the service runs. The test suite needs no Keycloak or Docker.

## Run tests

```cmd
cd backend
.venv\Scripts\python -m pytest -q
```

Tests generate an in-memory RSA key, sign test tokens and mock HTTP transports. They cover signature, issuer, expiry, token type, `azp`, matching/wrong/missing `aud`, missing/invalid tokens, role enforcement (`401` vs `403`), human/machine cross-endpoint rejection, and the Stage 7 flow: role/scope/ownership rejection before exchange, exchange request shape, delegated token subject/audience/`azp`/expiry/scope and subset validation, task grant validation, dispatch headers/body separation, task/result authorization evidence, replay/conflict handling, config fail-closed `503`, and sanitized upstream failures.

## Simple verification flow

1. Start the stack: `docker compose up -d --build`.
2. Run `scripts\verify-backend.cmd`. It checks that `/health` responds and that `/api/me` without a token returns `401`.
3. Start the frontend (`cd frontend` then `npm run dev`) and sign in at http://localhost:5173/ with an application-realm user.
4. Click **Call /api/me**. You should see your username, subject, roles and scopes in the JSON response.
5. If your user has the `manager` realm role (for example `jackson-manager`), **Call /api/manager/summary** returns `200`. An employee-only user receives `403`, proving the backend, not just React, enforces roles.
6. Open **Agent Playground**. As a user with `wallet-reader` and `wallet:balance:read`, request a selected wallet balance; the card shows the simulated balance and task evidence. Use **Probe unowned wallet** to confirm `403` and no wallet data.
7. Run `scripts\verify-delegation.cmd` for health and unauthenticated/machine-only `401` checks; see [delegated authorization](../docs/delegated-authorization.md) for the full allowed/denied browser flow.
8. Confirm the Network tab shows an `Authorization: Bearer ...` request header. Do not copy tokens into notes, screenshots, or Git.

## Limits and next steps

- Tokens are validated on every request; there is no token introspection or proof-of-possession yet.
- Roles and scopes come from the access token. If they are empty, check group membership, scope assignment and the `realm_access.roles` mapper; log out and sign in again after changes.
- This is a development demo over HTTP. Production needs HTTPS, a non-localhost issuer, exact redirect URIs, secret management/rotation, rate limiting, durable task/audit storage and audit logging.
- Machine identity is implemented as the `assistant-agent` Client Credentials caller (Stage 6). It proves agent identity only; it is never accepted as user-delegated authority for wallet data.
- Delegated wallet access uses Keycloak Standard Token Exchange and a single-use, in-memory wallet task (Stage 7). Balances are deterministic simulations; task storage is not durable or shared across replicas.
- Future work includes protected MCP tools, ID-JAG evaluation across compatible authorization domains, finer-grained permissions and integration with ChainPilot business endpoints.
