# Stage 6 — AI agent machine identity (OAuth 2.0 Client Credentials)

The agent authenticates as **itself** to the existing FastAPI backend using a confidential Keycloak client and the Client Credentials grant. This stage proves independent machine identity only. The machine token contains no human user, no consent, and no delegated authority. Stage 7 adds user-delegated wallet balance through Standard Token Exchange and a separate single-use task; see [delegated wallet balance](delegated-authorization.md).

## Architecture

```mermaid
sequenceDiagram
    participant A as Python agent service
    participant KC as Keycloak (realm agent-auth-platform)
    participant B as FastAPI backend
    A->>KC: POST /protocol/openid-connect/token<br/>grant_type=client_credentials + client_id + secret
    KC-->>A: access token (azp=assistant-agent, aud=agent-gateway-api, role ai-agent)
    A->>B: GET /api/agent/identity<br/>Authorization: Bearer <machine token>
    B->>KC: Fetch JWKS
    B->>B: Verify signature, iss, aud, exp, typ, azp=assistant-agent, role ai-agent
    B-->>A: 200 machine identity (delegated_user: null)
    A->>B: GET /api/me (negative check)
    B-->>A: 401 (azp is not agent-gateway-ui)
```

```mermaid
flowchart LR
    Browser[Human browser] -->|user token azp=agent-gateway-ui| API[FastAPI backend]
    Agent[agent container<br/>confidential client] -->|client credentials, secret server-side| KC[Keycloak]
    KC -->|machine token azp=assistant-agent| Agent
    Agent -->|Bearer machine token| API
    API -->|JWKS| KC
```

## Why Client Credentials here

| Decision | Purpose |
| --- | --- |
| Confidential client `assistant-agent` | Only the server-side agent service knows the client secret; no browser holds it. |
| Client Credentials grant only | The agent authenticates itself. No user login, no redirect URI, no browser SSO, no password grant. |
| Realm role `ai-agent` | Least-privilege service permission. The service account is not granted `employee`, `manager`, or `app-admin`. |
| Audience `agent-gateway-api` | The backend remains the resource server; its existing API audience scope is reused. The caller class is separated by `azp`, endpoint, and role. |
| Short access token | Reduces exposure if a token leaks. Client Credentials issues **no refresh token**; the agent reacquires by repeating the grant. |
| No user claims | The token identifies the service account only. `delegated_user` is explicitly `null`; Stage 7 carries delegated user authority separately as a second token. |

## Keycloak configuration

Use Admin Console at http://localhost:8080/admin/ in realm **`agent-auth-platform`** (not `master`).

### 1. Create the least-privilege realm role

1. **Realm roles** → **Create role**.
2. Role name: `ai-agent`. Description: `Least-privilege permission for confidential AI agent service accounts`.
3. Save.

### 2. Create the confidential client

1. **Clients** → **Create client**.
2. General: Client ID `assistant-agent`; Client type `OpenID Connect`; Next.
3. Capability config:
   - Client authentication: **On** (confidential)
   - Authorization: **Off**
   - Standard flow: **Off**
   - Direct access grants: **Off**
   - Implicit flow: **Off**
   - Service accounts roles: **On**
   - Device/CIBA and other grants: **Off**
4. Login settings: leave Root URL, Home URL, Valid redirect URIs and Web origins empty. This client never acts in a browser.
5. Save.

### 3. Assign scopes (resource audience and realm roles)

1. Open client `assistant-agent` → **Client scopes**.
2. **Add client scope** → select `agent-gateway-api-scope` → Add → choose **Default**. This adds `agent-gateway-api` to `aud` through the existing `api-audience` mapper.
3. Confirm the `roles` scope is assigned as **Default** (it normally comes from realm default client scopes). Without it, `realm_access.roles` may be absent from the machine token.
4. **Stage 7 extension:** create/reuse the `wallet-resource-api-audience` client scope containing an Audience mapper for `wallet-resource-api` and assign it as **Default** to `assistant-agent` (keeping `agent-gateway-api-scope` Default) so the machine token can call the wallet resource. Full steps are in [delegated wallet balance](delegated-authorization.md#keycloak-configuration).

### 4. Assign the service-account role

1. Open client `assistant-agent` → **Service accounts roles**.
2. **Assign role** → filter by **Realm roles** → select only `ai-agent` → **Assign**.
3. Do not assign `employee`, `manager`, or `app-admin`.

### 5. Store the client secret outside Git

1. Open client `assistant-agent` → **Credentials** → copy **Client secret**.
2. In the repository root, add the real value to your local `.env` (already ignored by Git):

```text
AGENT_CLIENT_SECRET=<the assistant-agent client secret>
```

`AGENT_CLIENT_ID` already defaults to `assistant-agent`. Never paste the secret into source files, Compose YAML, documentation, chat, or screenshots.

### Expected machine token claims

| Claim | Expected |
| --- | --- |
| `iss` | `http://localhost:8080/realms/agent-auth-platform` |
| `azp` | `assistant-agent` |
| `sub` | Service-account user ID for `assistant-agent` |
| `aud` | Contains `agent-gateway-api` |
| `typ` | `Bearer` |
| `realm_access.roles` | Includes `ai-agent` (and no human business roles) |
| `exp` / `iat` | Short-lived access token |

Inspect tokens only through Keycloak's admin tooling or the local backend; do not paste real tokens into public decoders or Git.

## Backend enforcement

`GET /api/agent/identity` is the protected agent endpoint. Existing `/api/me` and `/api/manager/summary` remain human-only.

| Check | Human endpoints | Agent endpoint |
| --- | --- | --- |
| Signature (RS256 via JWKS), issuer, expiry, `typ=Bearer` | Required | Required |
| `aud` contains `agent-gateway-api` | Required | Required |
| `azp` | `agent-gateway-ui` | `assistant-agent` |
| Role | `manager`/`app-admin` where required | `ai-agent` |
| Failure before authorization | 401 | 401 |
| Valid identity without required role | 403 | 403 |

Successful response:

```json
{
  "message": "Agent machine identity verified",
  "actor_type": "agent",
  "client_id": "assistant-agent",
  "subject": "<service-account-user-id>",
  "roles": ["ai-agent"],
  "delegated_user": null,
  "simulated_capabilities": ["identity_check"]
}
```

The response never includes the access token. `delegated_user` is intentionally `null`: the agent proves its own identity, not a user's.

### Backend configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `KEYCLOAK_AGENT_CLIENT_ID` | `assistant-agent` | Expected `azp` on agent endpoints |
| `KEYCLOAK_AGENT_ROLE` | `ai-agent` | Required realm role on agent endpoints |

## Python agent service (`agent/`)

The small service under `agent/` uses OAuth 2.0 Client Credentials against Keycloak:

- Requests `grant_type=client_credentials` with its client ID and secret over the server-side HTTP client.
- Caches the access token in memory and reacquires it before expiry (buffer of up to 30 seconds). There is no refresh token in this grant.
- Retries once with a freshly acquired token when a protected endpoint returns `401`.
- Never prints, logs, or sends the token anywhere except the backend `Authorization` header.
- Calls the backend and prints only the HTTP status and JSON response.

### Agent configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `AGENT_CLIENT_SECRET` | none (required) | Confidential client secret; supplied from local `.env`/environment |
| `AGENT_CLIENT_ID` | `assistant-agent` | Confidential client ID |
| `KEYCLOAK_TOKEN_URL` | `http://localhost:8080/realms/agent-auth-platform/protocol/openid-connect/token` | Token endpoint; Compose uses the internal `keycloak:8080` URL |
| `AGENT_API_URL` | `http://localhost:8000` | Protected backend base URL; Compose uses `http://backend:8000` |
| `AGENT_TIMEOUT_SECONDS` | `10` | HTTP timeout |

Stage 7 adds `WALLET_RESOURCE_URL` (Compose `http://wallet-resource:8002`) and optional `AGENT_DISPATCH_API_KEY` for `POST /tasks/execute`. The agent service is a default Compose service built by `docker compose up -d --build`; its health endpoint works without configuration, while identity and task endpoints fail closed when required settings are absent.

## Run and verify (Windows CMD)

From the repository root:

```cmd
docker compose up -d --build
scripts\verify-backend.cmd
scripts\verify-agent.cmd
```

Note: the optional `agent` Compose profile from the original Stage 6 implementation has been removed; `agent` now starts by default.

`verify-agent.cmd` checks:
1. Unauthenticated `/api/agent/identity` returns `401`.
2. The agent obtains a Client Credentials token and `/api/agent/identity` returns `200`.
3. The same machine token is rejected by the human endpoint `/api/me` with `401` (expected; the agent has no user identity).

Manual commands (no tokens are printed):

```cmd
docker compose run --rm --no-deps agent python -m agent_service get /api/agent/identity
docker compose run --rm --no-deps agent python -m agent_service get /api/me --expect-status 401
```

In the React app at http://localhost:5173/, sign in as a normal user and click **Probe /api/agent/identity**. The human token is rejected with `401`; the UI shows `Agent probe failed (401)` and no protected agent data.

## Tests

```cmd
cd backend
.venv\Scripts\python -m pytest -q
cd ..\agent
..\backend\.venv\Scripts\python -m pytest -q
```

Backend tests sign local test tokens and cover both caller classes, missing/wrong audience, expired/wrong-type tokens, role failures, and cross-endpoint rejection without a running Keycloak. Agent tests use mocked HTTP to cover token acquisition caching, time-based reacquisition, forced refresh/retry after `401`, error handling without secret leakage, and configuration validation.

## Acceptance checks

| Check | Expected | Status |
| --- | --- | --- |
| Backend automated tests | All pass | Passed — Stage 6 baseline 32; expanded to 94 in Stage 7 |
| Agent automated tests | All pass | Passed — Stage 6 baseline 8; expanded to 33 in Stage 7 |
| Frontend production build | Builds | Passed — `npm run build` on 2026-12-24; repeated for Stage 7 |
| Compose configuration | Valid | Passed — `docker compose config --quiet` on 2026-12-24; optional profile removed in Stage 7 |
| Unauthenticated `/api/agent/identity` | 401 | Passed — live `401` on 2026-12-24 |
| Agent machine token → `/api/agent/identity` | 200 with agent identity, `delegated_user: null` | Pending live run; blocked in local `.env` (`AGENT_CLIENT_SECRET` does not match current Keycloak secret, Keycloak returns `unauthorized_client`) |
| Agent token → `/api/me` and `/api/manager/summary` | 401 | Pending live run, same credential blocker (pytest passes) |
| Human token with manager/app-admin roles → `/api/agent/identity` | 401 | Pending live run (pytest passes) |
| Agent token without `ai-agent` role | 403 | Covered by pytest; live optional |
| Agent token wrong/missing audience | 401 | Covered by pytest |

Do not record a live check as passed until you run it.

## Limits and next milestone

- Client Credentials proves machine identity only. It is **not** user-delegated authorization; never let a machine token perform user-authorized business actions.
- Stage 7 implements the delegated wallet flow with Standard Token Exchange, single-use task authorization, backend-to-agent dispatch and an independent wallet resource; see [delegated wallet balance](delegated-authorization.md).
- Production hardening needs HTTPS, managed secrets/rotation, token lifetimes tuned to risk, rate limiting, and audit logging. Keep the client secret server-side only.
