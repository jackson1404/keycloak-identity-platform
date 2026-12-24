# Protected backend API (FastAPI)

Small FastAPI service that validates Keycloak access tokens and enforces realm roles. It separates human-user endpoints from the machine agent endpoint. It is a local demonstration; it does not trade, move funds, or call agent runtimes.

## What it does

- Fetches signing keys from Keycloak's JWKS endpoint and verifies the access token signature (RS256).
- Verifies issuer, expiration, audience (`aud` contains `agent-gateway-api`), token type (`Bearer`), authorized party (`azp`), and required claims.
- Human endpoints require `azp` = `agent-gateway-ui`; agent endpoints require `azp` = `assistant-agent`.
- Reads realm roles from `realm_access.roles` in the validated access token.
- Returns `401` when the token is missing/invalid or from the wrong caller class and `403` when an authenticated caller lacks the required role.
- Never logs or returns raw tokens.

| Method | Path | Access |
| --- | --- | --- |
| `GET` | `/health` | Public health check |
| `GET` | `/api/me` | Valid user access token from the configured realm, issued to `agent-gateway-ui` and intended for this API |
| `GET` | `/api/manager/summary` | Valid user token with `manager` or `app-admin` realm role |
| `GET` | `/api/agent/identity` | Valid machine token issued to confidential client `assistant-agent` with realm role `ai-agent`; returns agent identity only (`delegated_user: null`) |

## Configuration

No secrets are required. The service does not need a client secret because it only verifies tokens signed by Keycloak.

| Variable | Default | Purpose |
| --- | --- | --- |
| `KEYCLOAK_ISSUER` | `http://localhost:8080/realms/agent-auth-platform` | Expected `iss` claim and reachable realm base URL on the host |
| `KEYCLOAK_JWKS_URL` | `$KEYCLOAK_ISSUER/protocol/openid-connect/certs` | Keycloak JWKS endpoint; overridden in Compose to use the internal service name |
| `KEYCLOAK_CLIENT_ID` | `agent-gateway-ui` | Expected `azp` claim on human endpoints |
| `KEYCLOAK_AUDIENCE` | `agent-gateway-api` | Required API recipient in the `aud` claim (string or list) |
| `KEYCLOAK_AGENT_CLIENT_ID` | `assistant-agent` | Expected `azp` claim on agent endpoints |
| `KEYCLOAK_AGENT_ROLE` | `ai-agent` | Required realm role on agent endpoints |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated browser origins allowed to call the API |

In Docker Compose the issuer stays `http://localhost:8080/...` because that is the `iss` value inside tokens, while JWKS fetching uses `http://keycloak:8080/...` over the internal Compose network.

## Required Keycloak configuration

Before running the updated backend, create the API client and audience mapper, and assign the scope to the frontend as described in [API audience setup](../docs/api-audience.md). For Stage 6, create the confidential `assistant-agent` client as described in [agent identity](../docs/agent-identity.md). The existing realm import is a roles/groups baseline; it does not create these clients. Log out and sign in again after mapping changes to obtain a fresh access token.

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

Keep this terminal open while using the frontend. API docs are available at http://localhost:8000/docs while the service runs.

## Run tests

```cmd
cd backend
.venv\Scripts\python -m pytest -q
```

Tests generate an in-memory RSA key, sign test tokens, and check signature, issuer, expiry, token type, `azp`, matching/wrong/missing `aud`, missing/invalid tokens, and role enforcement (`401` vs `403`). Stage 6 tests also verify the `assistant-agent` caller class, the `ai-agent` permission, and that human and machine tokens cannot cross endpoints. They do not need a running Keycloak.

## Simple verification flow

1. Start Keycloak and the backend: `docker compose up -d --build`.
2. Run `scripts\verify-backend.cmd`. It checks that `/health` responds and that `/api/me` without a token returns `401`.
3. Start the frontend (`cd frontend` then `npm run dev`) and sign in at http://localhost:5173/ with an application-realm user.
4. Click **Call /api/me**. You should see your username, subject, and roles in the JSON response.
5. If your user has the `manager` realm role (for example `jackson-manager`), **Call /api/manager/summary** returns `200`. An employee-only user receives `403`, proving the backend, not just React, enforces roles.
6. Confirm the Network tab shows an `Authorization: Bearer ...` request header. Do not copy tokens into notes, screenshots, or Git.

## Limits and next steps

- Tokens are validated on every request; there is no token introspection or proof-of-possession yet.
- Roles come from the realm access token. If `roles` is empty, check group membership and the `realm_access.roles` mapper in the frontend client.
- This is a development demo over HTTP. Production needs HTTPS, a non-localhost issuer, exact redirect URIs, secret management, rate limiting, and audit logging.
- Machine identity is implemented as the `assistant-agent` Client Credentials caller (Stage 6). It proves agent identity only and carries no user context (`delegated_user: null`); do not use it for user-authorized business actions.
- Future work adds delegated user authorization, protected MCP tools, ID-JAG, finer-grained permissions and integration with ChainPilot business endpoints.
