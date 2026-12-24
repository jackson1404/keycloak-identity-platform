# ChainPilot identity frontend

React + Vite application connected to the existing Keycloak realm. Login uses Authorization Code Flow with PKCE S256. The authenticated screen shows profile information and realm roles. Logout returns to the app. The adapter keeps tokens in memory; the UI does not print tokens or write them to persistent storage.

When signed in, the app can call the FastAPI backend: **Call /api/me** sends the access token as an `Authorization: Bearer` header, **Call /api/manager/summary** demonstrates backend role enforcement, and **Probe /api/agent/identity** demonstrates that a human user token is rejected by the machine-agent endpoint with `401`.

The **Agent Playground** loads simulated wallet metadata from `GET /api/wallets` and displays backend policy readiness. **Get wallet balance with agent** posts the selected wallet to `POST /api/agent/wallet-balance`; success shows the simulated balance, task status, granted scope, delegated client/audience, agent and user subject. **Probe unowned wallet** demonstrates a backend `403` with no wallet data. The frontend never decides access to protected data, renders no tokens or secrets, and only displays sanitized backend responses.

## Windows CMD setup

Use Node.js 22.12+ (or a compatible current Node LTS). Start Keycloak and the backend from the repository root:

```cmd
docker compose up -d --build
cd frontend
copy .env.example .env
npm ci
npm run dev
```

Do not overwrite an existing frontend `.env`. Existing `.env` files without `VITE_API_BASE_URL` default to `http://localhost:8000`. Open http://localhost:5173/ using localhost consistently, not 127.0.0.1. Vite exits if port 5173 is occupied so it cannot silently choose a different callback port.

## Keycloak configuration

Select realm `agent-auth-platform` and client `agent-gateway-ui`:

| Setting | Value |
| --- | --- |
| Client authentication | Off |
| Standard flow | On |
| Require PKCE | On, S256 |
| Root URL | http://localhost:5173 |
| Home URL | http://localhost:5173/ |
| Valid redirect URIs | http://localhost:5173/ |
| Valid post logout redirect URIs | http://localhost:5173/ |
| Web origins | http://localhost:5173 |

The earlier development wildcard `http://localhost:5173/*` also covers this app; it can now be narrowed to the exact root callback above. Other grants remain disabled for this public client. Assign `agent-gateway-api-scope` as a Default client scope following the [audience setup guide](../docs/api-audience.md), and assign the wallet permission scope `wallet:balance:read` as Default for this client following [delegated wallet balance](../docs/delegated-authorization.md). The backend also requires realm role `wallet-reader` and a configured delegation flow; the playground reports missing role, scope or configuration without exposing why upstream failures occurred. Log out and sign in again after mapping changes. No client secret belongs in a VITE variable: all VITE variables are public browser configuration.

Click Continue with project identity, authenticate with an application-realm user, then confirm username and roles. `platform-admin` belongs to master and should not be used for application login. A valid existing SSO session may sign you in automatically. Reload should restore your session through Keycloak. Logout should return to the anonymous screen.

If initialization fails, confirm Keycloak is running and the realm/client/URLs above exist. If the login form rejects credentials, check the user in the application realm. Check group membership and role mappers if roles are absent.

## Build and limits

```cmd
npm run build
npm run preview
```

The session iframe is disabled for local development; remote logout is detected on a later failed refresh rather than instantly. Token refresh runs periodically and on expiry. Role display in React is informational; protected APIs independently validate tokens and enforce roles, scopes and wallet ownership on the backend. The Agent Playground calls the live backend and requires the delegated Keycloak and service configuration; ID-JAG and MCP are later milestones.

## Acceptance checks

- App loads on port 5173 and redirects to the intended realm for login.
- Valid application user returns to the app with profile and roles.
- Invalid credentials stay on Keycloak with an error.
- Reload restores an active session; logout returns to the app.
- An ended session clears profile information after refresh failure.
- No tokens appear in the UI or localStorage.
- With the backend running, `Call /api/me` returns the user's identity with `200`.
- `Call /api/manager/summary` returns `200` for a manager and `403` for an employee-only user.
- `Probe /api/agent/identity` returns `401` for a signed-in human user because the agent endpoint requires the `assistant-agent` machine caller class.
- Agent Playground policy cards show required role and scope status and delegation configuration readiness.
- With an allowed user (`wallet-reader` role and `wallet:balance:read` scope), selecting a wallet and clicking **Get wallet balance with agent** returns a simulated balance card with no tokens, secrets or hashes displayed.
- Clicking **Probe unowned wallet** returns `403` and no wallet data; a user missing the role or scope is denied before any token exchange.
- Refreshing or switching users reloads wallet metadata and policy flags; no token or secret appears in the UI or localStorage.

Reference: https://www.keycloak.org/securing-apps/javascript-adapter
