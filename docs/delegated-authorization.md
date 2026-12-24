# Stage 7 — User-delegated wallet balance (Standard Token Exchange)

The signed-in user authorizes the assistant agent to read **one simulated wallet balance**. The backend validates the user's access token, exchanges it at Keycloak for a narrower delegated token, creates a server-managed single-use task at an independent wallet resource service, and dispatches the task through the agent. The agent's own machine token proves its identity but never substitutes for the user's delegated authorization.

This stage uses Keycloak 26 **Standard Token Exchange (V2, RFC 8693)**. It does not implement ID-JAG or MCP. Wallet balances are deterministic simulations; nothing moves real funds.

## Flow

```mermaid
sequenceDiagram
    participant B as Browser (agent-gateway-ui)
    participant API as Backend (agent-gateway-api)
    participant KC as Keycloak
    participant AG as Agent (assistant-agent)
    participant WR as Wallet Resource (wallet-resource-api)

    B->>API: GET /api/wallets (user token)
    API-->>B: wallet metadata + authorization status (no balance)
    B->>API: POST /api/agent/wallet-balance (user token, wallet_id)
    API->>API: verify JWT, role wallet-reader, scope wallet:balance:read, wallet ownership
    API->>KC: Standard Token Exchange (Basic auth agent-gateway-api secret)
    KC-->>API: delegated user token (azp=agent-gateway-api, aud=wallet-resource-api)
    API->>API: verify exchanged token, subject, audience, scopes
    API->>WR: POST /internal/tasks (delegated token)
    WR-->>API: 201 task grant bound to token hash, user, wallet, scope and agent
    API->>AG: POST /tasks/execute (dispatch key + delegated token in separate header)
    AG->>KC: Client Credentials (assistant-agent)
    KC-->>AG: machine token (role ai-agent, aud includes wallet-resource-api)
    AG->>WR: POST /api/wallet/balance (machine token + delegated token)
    WR->>WR: verify both tokens, ownership, task binding, expiry; consume once
    WR-->>AG: simulated wallet balance + policy evidence
    AG-->>API: wallet result
    API->>API: validate result binding and evidence
    API-->>B: sanitized balance result (no tokens)
```

## Keycloak configuration

Use the existing realm `agent-auth-platform`. Keep the Stage 5 audience setup and Stage 6 agent setup intact.

### Clients and scopes to have in place

| Object | Required setup |
| --- | --- |
| `agent-gateway-ui` (public) | Default scopes include `agent-gateway-api-scope` and the permission scope `wallet:balance:read`, so signed-in users' tokens contain the API audience and wallet scope. |
| `agent-gateway-api` (confidential) | **Standard token exchange** enabled. Add `wallet:balance:read` as an **Optional** client scope so token exchange can request it. Add a client scope named `wallet-resource-api-audience` containing an Audience mapper that includes `wallet-resource-api`, and assign it as **Default** to this client; the exchange `audience` parameter only filters audiences available through used client scopes, it does not add new ones. Put its client secret in local `.env` as `BACKEND_CLIENT_SECRET`. |
| `wallet-resource-api` (resource server client) | OIDC client used as token audience. Client authentication On (the wallet service verifies JWTs locally with JWKS and never needs this client's secret). Standard flow, direct access grants, service accounts and other grants Off; no redirect URLs. |
| `assistant-agent` (confidential) | Keep `agent-gateway-api-scope` as Default for `/api/agent/identity`. Assign the same `wallet-resource-api-audience` scope as **Default** to this client. Keep service account role `ai-agent`. Put its client secret in local `.env` as `AGENT_CLIENT_SECRET`. |
| Realm role `wallet-reader` | Assign to users who should be allowed to request delegated balance reads. The backend checks this realm role in the human access token before any token exchange. |
| Permission scope `wallet:balance:read` | Create a realm-level client scope of type None (OpenID Connect, Include in token scope On, no mapper needed). Assign it as **Default** to `agent-gateway-ui` and as **Optional** to `agent-gateway-api`. The backend checks the scope on both the user token and the exchanged token. |

Suggested creation sequence in the realm Admin Console:

1. **Realm roles** → create `wallet-reader`; assign it to the allowed test user in **Users → Role mapping**.
2. **Client scopes** → create `wallet:balance:read` (Type None, OpenID Connect, Include in token scope On, consent Off, no mappers).
3. Open `agent-gateway-ui` → **Client scopes** → add `wallet:balance:read` as **Default**.
4. Open `agent-gateway-api` → **Capability config** → enable **Standard token exchange**; **Client scopes** → add `wallet:balance:read` as **Optional**.
5. **Client scopes** → create `wallet-resource-api-audience` (Type None, OpenID Connect, **Include in token scope Off** so only the audience is added, no scope permission). In its **Mappers** add an **Audience** mapper with Included client audience `wallet-resource-api`, Add to access token On.
6. Assign `wallet-resource-api-audience` as **Default** to both `agent-gateway-api` and `assistant-agent` (not to `agent-gateway-ui`). For `assistant-agent`, keep `agent-gateway-api-scope` Default as well. If your realm already has an equivalent audience mapping for this client, reuse it instead.
7. Create/update `wallet-resource-api` as a resource-server client (Client authentication On, all flows Off, no redirect URLs).

The user must be allowed to obtain the `wallet:balance:read` scope and the `agent-gateway-api` audience. If your Keycloak version ties the scope to the role through scope mappings, verify with **Client scopes → Evaluate** that an authorized user's generated access token contains `wallet:balance:read`, `agent-gateway-api` in `aud`, and `wallet-reader` in `realm_access.roles`.

### Expected token claims

| Token | Expected claims |
| --- | --- |
| Human access token | `azp=agent-gateway-ui`, `aud` contains `agent-gateway-api`, `sub=<user id>`, `realm_access.roles` contains `wallet-reader`, `scope` contains `wallet:balance:read`, `typ=Bearer` |
| Exchanged delegated token | `azp=agent-gateway-api`, `aud` contains `wallet-resource-api`, same `sub` as the user, `scope` contains `wallet:balance:read` and no other `wallet:*` scope. All returned scopes must be a subset of the user's token scopes. `exp` is capped by the subject token. |
| Agent machine token | `azp=assistant-agent`, `aud` contains `wallet-resource-api`, `realm_access.roles` contains `ai-agent`, `typ=Bearer` |

### Test users

- **Allowed user:** has realm role `wallet-reader` and receives scope `wallet:balance:read` in the user access token.
- **Denied user:** lacks the role or scope. They can sign in and load the Agent Playground, but the backend returns `403` before exchanging any token.

## Local configuration

Add these values to the local ignored `.env` (see `.env.example`; never commit real secrets):

```text
BACKEND_CLIENT_ID=agent-gateway-api
BACKEND_CLIENT_SECRET=<agent-gateway-api client secret>
AGENT_DISPATCH_API_KEY=<long random backend-to-agent key>
```

Generate a dispatch key in PowerShell and paste only the output into your local `.env`:

```powershell
$bytes = [Security.Cryptography.RandomNumberGenerator]::GetBytes(32)
-join ($bytes | ForEach-Object { $_.ToString('x2') })
```

| Variable | Service | Default | Purpose |
| --- | --- | --- | --- |
| `KEYCLOAK_TOKEN_URL` | backend, agent | `$KEYCLOAK_ISSUER/protocol/openid-connect/token` | Token endpoint. Compose uses internal `http://keycloak:8080/...`. |
| `BACKEND_CLIENT_ID` | backend, wallet-resource | `agent-gateway-api` | Confidential requester client; also expected `azp` on exchanged delegated tokens. |
| `BACKEND_CLIENT_SECRET` | backend | none (required for flow) | Basic-auth secret for token exchange. Missing returns `503` for authorized requests. Never returned or logged. |
| `WALLET_AUDIENCE` | backend, wallet-resource | `wallet-resource-api` | Target audience for exchange and verification. |
| `WALLET_SCOPE` | backend, wallet-resource | `wallet:balance:read` | Required permission scope. |
| `WALLET_ROLE` | backend | `wallet-reader` | Realm role required on the user token before exchange. |
| `AGENT_SERVICE_URL` | backend | `http://agent:8001` in Compose | Internal agent task endpoint. |
| `WALLET_RESOURCE_URL` | backend, agent | `http://wallet-resource:8002` in Compose | Internal wallet resource base URL. |
| `AGENT_DISPATCH_API_KEY` | backend, agent | empty (required for task dispatch) | Shared backend-to-agent key sent in `X-Dispatch-Key`. Missing returns `503` at backend and `503` at agent. Never logged or returned. |
| `DELEGATION_TIMEOUT_SECONDS` | backend | `10` | Timeout for exchange, task creation and dispatch HTTP calls. |
| `KEYCLOAK_AGENT_CLIENT_ID` | wallet-resource | `assistant-agent` | Expected machine token `azp`. |
| `KEYCLOAK_AGENT_ROLE` | wallet-resource | `ai-agent` | Required machine realm role. |
| `WALLET_TASK_TTL_SECONDS` | wallet-resource | `60` | Maximum task lifetime; effective expiry is `min(now + TTL, delegated token exp)`. Must be positive and at most 300. |

Compose publishes only backend `127.0.0.1:8000` and Keycloak `127.0.0.1:8080`. `agent` (internal port 8001) and `wallet-resource` (internal port 8002) have no host ports. Agent and wallet containers are default services, not optional profiles.

## Endpoints

### Backend (public to the React app)

| Method | Path | Caller | Behavior |
| --- | --- | --- | --- |
| `GET` | `/api/wallets` | Human user token | Lists deterministic simulated wallet metadata (no balances) and authorization flags: required role/scope, whether present, `can_request_balance`, `delegation_configured`. |
| `POST` | `/api/agent/wallet-balance` | Human user token | Body `{"wallet_id": "<id>"}`. Enforces role, scope and ownership, performs exchange, creates a wallet task and dispatches it through the agent. Returns sanitized balance result. |

Success response shape:

```json
{
  "status": "completed",
  "task_id": "<random task id>",
  "operation": "get_wallet_balance",
  "wallet": {
    "id": "wallet-<sha256(sub)[:12]>-main",
    "label": "Main wallet",
    "balance": "1234.56",
    "currency": "USD",
    "simulated": true
  },
  "authorization": {
    "delegated_user_sub": "<user id>",
    "delegated_client_id": "agent-gateway-api",
    "delegated_audience": "wallet-resource-api",
    "scope": "wallet:balance:read",
    "task_status": "consumed",
    "agent_client_id": "assistant-agent",
    "agent_role_verified": true,
    "single_use": true,
    "user_role_verified": true,
    "user_scope_verified": true,
    "wallet_scope_validated": true,
    "task_bound": true
  }
}
```

Nobody returns raw tokens, client secrets, dispatch keys or token hashes in responses.

### Internal service endpoints

| Service | Method | Path | Required credentials |
| --- | --- | --- | --- |
| wallet-resource | `POST` | `/internal/tasks` | Delegated token only as `Authorization: Bearer` (`azp=agent-gateway-api`, `aud=wallet-resource-api`, wallet scope). Body: `wallet_id`, `operation`. Returns `201` task grant. |
| agent | `POST` | `/tasks/execute` | `X-Dispatch-Key` matching `AGENT_DISPATCH_API_KEY`, `X-Delegated-Authorization: Bearer <delegated token>`, body with task binding and operation. |
| wallet-resource | `POST` | `/api/wallet/balance` | Machine token as `Authorization: Bearer` **and** delegated token as `X-Delegated-Authorization: Bearer`. Body: `task_id`, `wallet_id`, `operation`. |

### Status behavior

| Status | Meaning in the delegated flow |
| --- | --- |
| `401` | Missing/invalid human or machine JWT, wrong signature/issuer/audience/`typ`/`azp`, expired token, malformed Bearer header, or missing delegated credential. A machine token without a delegated token is rejected `401`. |
| `403` | Valid identity but denied policy: missing `wallet-reader`, missing wallet scope, extra `wallet:*` scope, unowned wallet, disallowed operation, task not found/mismatched/expired/already consumed, or upstream policy denial. |
| `422` | Malformed request body (for example empty `wallet_id`). |
| `502` | Token exchange failure, exchanged-token validation failure, invalid upstream task grant or result, or agent/wallet request failure. Error details do not expose tokens or secrets. |
| `503` | Backend token exchange secret or dispatch key not configured, or agent configuration unavailable. |

The backend enforces role, scope and ownership **before** calling Keycloak. The wallet resource independently re-checks its own JWT rules, role, scope, wallet ownership and task state.

## Task authorization and simulated wallets

- Wallet IDs are deterministic: `wallet-{sha256(sub)[:12]}-main` and `wallet-{sha256(sub)[:12]}-savings`. Balances are derived deterministically from `sub` and wallet ID so the backend and wallet resource can validate ownership independently without a database.
- `wallet-resource` stores tasks in memory behind a lock. Task IDs are random URL-safe values. Records store only the **SHA-256 hash** of the delegated token, never the raw token.
- A task binds: `task_id`, `user_sub`, `wallet_id`, `operation="get_wallet_balance"`, `scope="wallet:balance:read"`, `agent_client_id="assistant-agent"`, `delegated_client_id="agent-gateway-api"`, token hash and expiry.
- Expiry is `min(created_at + 60s, delegated token exp)`. Consumption is atomic: the first valid request marks the task consumed; any replay, other token/wallet/user/agent, or expired task gets `403`.
- The agent receives only task metadata and the delegated token in a dedicated header. It obtains its own machine token from Keycloak and forwards both credentials separately to the wallet resource. The dispatch key is never forwarded to the wallet.
- Backend task creation client and backend dispatch are separate calls; a failed dispatch does not expose tokens. Tasks are in-memory, so they are lost on wallet-resource restart and are not shared across replicas. This is a single-instance demo boundary, not production storage.

## Security properties and limits

- User authority is checked before token exchange; a machine token alone never grants wallet access.
- Exchanged token scope is verified against the requested wallet scope and must not exceed the user's original scopes; unexpected `wallet:*` scopes are rejected.
- Wallet resource independently verifies both tokens and never trusts backend-only claims.
- The wallet task is single-use and bound to the exact delegated token hash, subject, wallet, scope and agent.
- Frontend displays only policy metadata, results and denial messages; no tokens, secrets or token hashes are rendered.
- Tokens are bearer credentials, not sender-constrained (no DPoP/mTLS yet). Keycloak Standard Token Exchange token lifetime is capped by the subject token. HTTPS, secret rotation, rate limiting, durable audit/task storage and multi-replica coordination remain production hardening work.
- Keycloak **Token Exchange Delegation** (`may_act`/`act`, preview feature) is not used; this stage uses supported Standard Token Exchange V2. ID-JAG remains a later, separate evaluation.

## Run and verify

From the repository root after completing Keycloak setup and updating local `.env`:

```cmd
docker compose config --quiet
docker compose up -d --build
scripts\verify.cmd
scripts\verify-backend.cmd
scripts\verify-agent.cmd
scripts\verify-delegation.cmd
```

`verify-delegation.cmd` checks internal agent/wallet health, backend health, unauthenticated `401` on `/api/wallets` and `/api/agent/wallet-balance`, and that a machine-only wallet call without a delegated token is rejected `401`.

Automated tests do not need Docker or Keycloak:

```cmd
cd backend
.venv\Scripts\python -m pytest -q
cd ..\agent
.venv\Scripts\python -m pytest -q
cd ..\wallet-resource
.venv\Scripts\python -m pytest -q
cd ..\frontend
npm.cmd run build
```

Manual browser checks after `docker compose up -d --build` and `npm run dev`:

1. Sign in as the **allowed** user; open **Agent Playground**. The policy cards show role and scope granted.
2. Select a wallet and click **Get wallet balance with agent**. Confirm the simulated balance card shows the task, scope, delegated client, audience and agent, with no tokens in the page.
3. Click **Probe unowned wallet**. Confirm `Request denied (403)` and no wallet data.
4. Sign out and sign in as the **denied** user. Confirm the policy card marks the missing role/scope and a balance request returns `403` before any exchange.
5. Reload and logout behavior should remain unchanged from earlier stages.

Live browser checks require the real Keycloak setup and local `.env` secrets; record only actual observed outcomes in [test results](test-results.md). Never paste tokens or secrets into notes, screenshots or Git.

## Troubleshooting

| Symptom | Likely cause | Check |
| --- | --- | --- |
| `403` naming `wallet-reader` | User lacks realm role | Assign `wallet-reader` to the application user and sign in again. |
| `403` naming `wallet:balance:read` | User token lacks scope | Verify the scope is granted to this user/client; log out and sign in again for fresh claims. |
| `403` unowned wallet | Wallet ID is not derived from the caller's `sub` | Use the IDs returned by `/api/wallets` for the signed-in user. |
| `503` token exchange not configured | `BACKEND_CLIENT_SECRET` empty or placeholder in `.env` | Set the real `agent-gateway-api` secret and restart backend. |
| `503` agent task dispatch not configured | `AGENT_DISPATCH_API_KEY` empty in `.env` | Set a long random shared key and recreate backend and agent. |
| `502` unable to obtain delegated authorization | Secret/client mismatch, Standard Token Exchange not enabled on `agent-gateway-api`, user token lacks `agent-gateway-api` audience, or requested scope/audience not resolvable | Check backend logs for the safe HTTP status/error code, Keycloak client settings, Optional wallet scope on backend, and the `wallet-resource-api-audience` mapper assigned default to `agent-gateway-api`. Sign in again. |
| `502` delegated token failed validation | Exchanged token `azp`/`aud`/subject/scope/expiry mismatch, or returned scopes exceed user token scopes | Inspect configuration through Keycloak Evaluate (not by pasting tokens); ensure backend default scopes are a subset of the UI token and wallet scope is requested. |
| `401` on machine wallet call | `assistant-agent` machine token lacks `wallet-resource-api` audience, role, or Keycloak is unreachable; or delegated header missing when full flow calls wallet | Assign `wallet-resource-api-audience` as Default to `assistant-agent`; check agent logs and `ai-agent` assignment. A machine-only probe is intentionally `401`; an `unauthorized_client` token error instead indicates the client secret/config, not the audience. |
| `403` task unavailable | Replay after success, task expired (60s or subject token expiry), or wallet-resource restarted | Submit a new balance request; retry the flow within token lifetime. |
| Browser shows wallet list error | Backend not running or user session expired | Start services, reload, or sign in again. |

Do not print real tokens, passwords or client secrets while diagnosing.
