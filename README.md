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

Initial milestone: local infrastructure only. Realm provisioning, application clients, service identities, token exchange, hardening and experimental ID-JAG compatibility are future milestones. Application integration belongs in the separate AgentAuth Gateway repository.

## Security

Development mode is not production-ready. Never commit `.env`, credentials, tokens or sensitive realm exports. Use HTTPS, managed secrets, backups and hardened administrator access before production deployment.

## References

- https://www.keycloak.org/getting-started/getting-started-docker
- https://www.keycloak.org/server/configuration-production

## Architecture

```mermaid
flowchart TD
    A[Administrator browser] -->|Local port 8080| K[Keycloak]
    subgraph Docker Compose
        K -->|JDBC| P[(PostgreSQL 16)]
        P --> V[(postgres_data volume)]
    end
```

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
