# Stage 5 — API audience validation

The application realm is `agent-auth-platform`. The frontend client `agent-gateway-ui` obtains a user access token; `agent-gateway-api` identifies the protected FastAPI resource. The access token must carry that resource in its audience, and the backend still requires the authorized frontend client and validates the user role independently.

## Keycloak setup

Use Admin Console → agent-auth-platform.

1. Create an OpenID Connect client `agent-gateway-api` (resource server). Client authentication On, Authorization Off, all authentication/token grant flows Off, no redirect URLs. The API verifies tokens locally with public signing keys and does not use this client's secret.
2. Use the realm-level Client scopes screen to create `agent-gateway-api-scope`: Type None, OpenID Connect, include in token scope On, display on consent screen Off.
3. In the scope's Mappers, add an Audience mapper named `api-audience`: included client audience `agent-gateway-api`, custom audience empty, add to access token On, add to ID token Off. Leave lightweight access token Off for this demo.
4. Open Clients → agent-gateway-ui → Client scopes → Setup → Add client scope. Assign `agent-gateway-api-scope` as Default for this client only.
5. Open Evaluate and select a local application user. Leave Target audience empty; inspect Generated access token. Confirm `azp` is `agent-gateway-ui` and `aud` includes `agent-gateway-api`. Other valid audiences such as `account` may also appear.

The existing optional realm-import JSON is only a sanitized roles/groups baseline. It does not replace this manual client and mapper setup. No client secrets or live token exports are required.

## Backend enforcement

| Claim/check | Expected value |
| --- | --- |
| Signature | RS256 using the configured realm JWKS |
| iss | http://localhost:8080/realms/agent-auth-platform |
| aud | agent-gateway-api (either alone or in an audience list) |
| azp | agent-gateway-ui |
| exp, iat, sub | Required; standard JWT validation applies |
| typ | Bearer |
| Roles | manager or app-admin for /api/manager/summary |

The audience is configurable with `KEYCLOAK_AUDIENCE` (default `agent-gateway-api`). Missing or incorrect audience claims fail JWT validation with HTTP 401, before any role check. A valid token with insufficient roles returns HTTP 403. Audience validation does not by itself grant a business permission.

## Update an existing local installation (Windows CMD)

From the repository root after completing the Keycloak setup:

```cmd
git pull --ff-only origin master
docker compose up -d --build backend
docker compose ps
scripts\verify-backend.cmd
```

Open the existing React app at http://localhost:5173/ (run `npm run dev` inside frontend if needed). Log out and sign in again to get a newly issued token with the audience. The frontend needs no JavaScript change.

## Acceptance checks

| Check | Expected |
| --- | --- |
| Health and missing bearer token checks | Verification script 2 passed |
| Employee: Call /api/me | 200 |
| Employee: Call /api/manager/summary | 403 |
| Manager: Call /api/me | 200 |
| Manager: Call /api/manager/summary | 200 |
| Correctly signed access token lacking required audience | 401 |
| Correctly signed access token with another API audience | 401 |
| Correctly signed token with expected audience alongside account | Accepted if all remaining checks pass |

Run the backend test suite from a Windows CMD virtual environment (see backend README for setup):

```cmd
cd backend
.venv\Scripts\python -m pytest -q
```

The suite uses locally signed test tokens for positive and negative audience cases; it does not require the live Keycloak server. Do not paste real access tokens into public JWT decoders, screenshots, or Git.

If the live app returns 401 after upgrading, check the mapper is a Default scope on the frontend client and sign in again; make sure the API audience matches the Compose configuration. If it returns 403, inspect the user's realm role assignments.

## Next milestone: machine identity

Create a separate confidential agent client with the service account grant enabled and a narrowly scoped agent permission. Request a client credentials token for a protected agent endpoint, and verify its audience and caller identity independently of human-user authorization. Keep secrets on the server. Then introduce delegated user access, with a separate policy for user intent and task permissions, before evaluating ID-JAG across compatible authorization domains.

References: [Keycloak audience setup](https://www.keycloak.org/docs/latest/server_admin/index.html#_audience), [PyJWT audience validation](https://pyjwt.readthedocs.io/en/stable/usage.html#audience-claim-aud).
