# Keycloak Identity Platform

Reusable self-hosted identity and access management infrastructure for applications and AI agents.

## Local development

Requires Docker Desktop (Linux containers) and Docker Compose v2.

1. Copy `.env.example` to `.env` and replace all password placeholders with unique strong passwords.
2. Run `docker compose config --quiet` and `docker compose up -d`.
3. Check `docker compose ps` and `docker compose logs keycloak`.
4. Open http://localhost:8080/admin/ and sign in using the bootstrap administrator credentials.
5. Verify http://localhost:8080/realms/master/.well-known/openid-configuration returns JSON.

Keycloak connects to PostgreSQL over the internal Compose network. Database data persists in a named volume. `docker compose down` preserves data; `docker compose down -v` deletes it.

## Scope

This repository includes Keycloak infrastructure, an application realm baseline, a branded login theme, a React + Vite frontend under `frontend/`, a FastAPI protected API under `backend/`, and a confidential Python agent service under `agent/`. The backend validates Keycloak access tokens, requires the API audience, and separates human callers (`agent-gateway-ui`) from the machine agent (`assistant-agent`). Agent identities use OAuth 2.0 Client Credentials for their own identity only; user-delegated access and ID-JAG are later milestones.

## Security

Development mode is not production-ready. Never commit `.env`, credentials, tokens or sensitive realm exports. Use HTTPS, managed secrets, backups and hardened administrator access before production deployment.

## References

- https://www.keycloak.org/getting-started/getting-started-docker
- https://www.keycloak.org/server/configuration-production

## Automated verification (Windows CMD or PowerShell)

After starting the services, run from the repository root in CMD:

```cmd
scripts\verify.cmd
```

Alternatively, use PowerShell:

```powershell
powershell -NoProfile -File .\scripts\verify.ps1
```

The script checks Docker availability, Compose validity, PostgreSQL health, Keycloak container state, OIDC metadata and the mounted named volume. A failed check returns a nonzero exit code. Wait for Keycloak startup before running it. Permanent administrator login and persistence after container recreation remain manual tests. See [test results](docs/test-results.md). Screenshots are optional; report actual test outcomes instead.

## React + Vite frontend

See [frontend setup](frontend/README.md). With Keycloak running, use Windows CMD:

```cmd
cd frontend
copy .env.example .env
npm ci
npm run dev
```

Open http://localhost:5173/ and sign in using an application-realm user. Use the existing `agent-gateway-ui` client with Standard Flow and PKCE S256. Public client configuration contains no secret. Frontend production build passed during implementation; the developer reported successful login and backend role checks before audience enforcement. Repeat those checks after configuring the audience.

## Protected backend API (FastAPI)

See [backend setup](backend/README.md) and complete [API audience configuration](docs/api-audience.md) in Keycloak first. With Keycloak running, start the backend from the repository root in Windows CMD:

```cmd
docker compose up -d --build
scripts\verify-backend.cmd
```

The service listens only on `127.0.0.1:8000`. It verifies access tokens with the realm's JWKS and issuer, checks `aud` (`agent-gateway-api`), `azp` (`agent-gateway-ui`) and token type, and enforces realm roles on protected endpoints:

- `GET /health` — public health check.
- `GET /api/me` — requires a valid access token.
- `GET /api/manager/summary` — requires the `manager` or `app-admin` realm role.

In the React app, use **Call /api/me** and **Call /api/manager/summary** after signing in. The frontend sends the access token as a Bearer header; the backend returns `401` for missing/invalid tokens and `403` for insufficient roles. Optional local Python run and test instructions are in `backend/README.md`.

## AI agent machine identity (Stage 6)

Complete the Keycloak setup in [agent identity](docs/agent-identity.md) first: create realm role `ai-agent`, confidential client `assistant-agent` with Service accounts roles enabled, assign client scope `agent-gateway-api-scope` as Default, grant only `ai-agent`, and put the client secret in your local `.env` as `AGENT_CLIENT_SECRET`. The agent Compose service is behind the optional `agent` profile, so normal startup does not require the secret.

With Keycloak and the backend running from the repository root in Windows CMD:

```cmd
docker compose --profile agent build agent
scripts\verify-agent.cmd
```

Manual agent call:

```cmd
docker compose --profile agent run --rm --no-deps agent python -m agent_service get /api/agent/identity
```

The agent obtains a short-lived Client Credentials token and receives the machine identity (`delegated_user: null`) from `GET /api/agent/identity`. The same token is rejected by human endpoints (`401`). The frontend's **Probe /api/agent/identity** button demonstrates that a human token is rejected on the agent endpoint (`401`). A machine identity is not user-delegated authority; delegated tasks are Stage 7. See [Stage 6 documentation](docs/agent-identity.md) for setup, configuration and acceptance checks.

## Architecture

```mermaid
flowchart TD
    Browser[Local browser] -->|OIDC login and admin console| KC[Keycloak]
    Browser -->|Bearer user access token| API[FastAPI backend]
    Agent[Agent service<br/>confidential client assistant-agent] -->|client credentials| KC
    Agent -->|Bearer machine token| API
    API -->|JWKS public keys| KC
    subgraph Docker Compose
        KC -->|JDBC| P[(PostgreSQL 16)]
        P --> V[(postgres_data volume)]
    end
```

## Verification scripts

| Command (repository root) | Purpose |
| --- | --- |
| `scripts\verify.cmd` | Infrastructure: Docker, Compose, PostgreSQL, Keycloak, OIDC metadata, volume |
| `scripts\verify-backend.cmd` | Backend: `/health` reachable and unauthenticated `/api/me` returns `401` |
| `scripts\verify-agent.cmd` | Agent identity: no-token `401`, machine token accepted on agent endpoint, machine token rejected on `/api/me` |
