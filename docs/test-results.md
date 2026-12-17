# Infrastructure verification — v0.1.0

Evidence reviewed from local development screenshots dated 2026-12-17. Runtime checks were performed by the developer; screenshots were reviewed remotely. Image upload is pending.

| ID | Check | Result | Planned evidence filename |
|---|---|---|---|
| INFRA-001 | Keycloak 26.8.3 and PostgreSQL 16 containers running | Passed | 01-docker-containers.png |
| INFRA-002 | PostgreSQL health check | Pending | Terminal output of docker compose ps |
| INFRA-003 | Bootstrap administrator console access | Passed | 02-admin-console.png |
| INFRA-004 | Permanent administrator login and temporary account removal | Pending | New admin console screenshot |
| INFRA-005 | Master realm OIDC discovery metadata | Passed | 03-oidc-discovery.png |
| INFRA-006 | Bootstrap user visible in master realm | Passed | 04-bootstrap-user.png |
| INFRA-007 | Database persistence after container recreation | Pending | Before/after user and volume evidence |

Planned image directory: `docs/evidence/v0.1.0/`. The bootstrap user screenshot alone does not prove persistence. No token exchange or application authentication has been verified. Do not publish credentials or tokens. Release remains pending until remaining checks pass.
