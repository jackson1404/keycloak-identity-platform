# Infrastructure verification — v0.1.0

Evidence reviewed from local development screenshots dated 2026-12-17. Runtime checks were performed by the developer; screenshots were reviewed remotely. Screenshots were reviewed; publishing them is optional.

| ID | Check | Result | Verification reference |
|---|---|---|---|
| INFRA-001 | Keycloak 26.8.3 and PostgreSQL 16 containers running | Passed | 01-docker-containers.png |
| INFRA-002 | PostgreSQL health check | Passed | Developer-reported CMD verification and Compose status |
| INFRA-003 | Bootstrap administrator console access | Passed | 02-admin-console.png |
| INFRA-004 | Permanent administrator login | Passed | Admin console screenshot reviewed |
| INFRA-008 | Temporary administrator removal | Passed (developer-reported) | Developer confirmed temporary administrator removal |
| INFRA-005 | Master realm OIDC discovery metadata | Passed | 03-oidc-discovery.png |
| INFRA-006 | Bootstrap user visible in master realm | Passed | 04-bootstrap-user.png |
| INFRA-007 | Database persistence after container recreation | Passed (developer-reported) | Developer reported successful persistence and verification rerun |

Screenshots may be retained locally. Automated verification is available via `scripts/verify.ps1`; CMD execution passed all six checks as reported by the developer. The bootstrap user screenshot alone does not prove persistence. No token exchange or application authentication has been verified. Do not publish credentials or tokens. Infrastructure milestone verification complete; version tag pending.

## Verification workflow

Run `scripts\verify.cmd` in CMD (or `powershell -NoProfile -File .\scripts\verify.ps1` in PowerShell) from the repository root after startup. Record actual results here. A mounted volume alone does not prove data persistence; verify a permanent administrator after container recreation. The developer reported all six CMD checks passed on 2026-12-17 after commit `d901123`. This is developer-reported local execution, not independent CI verification.

| Automated check | Result |
|---|---|
| Docker Engine | Passed |
| Compose configuration | Passed |
| PostgreSQL health | Passed |
| Keycloak container state | Passed |
| OIDC metadata smoke check | Passed |
| PostgreSQL named volume mount | Passed |

Permanent administrator login was verified from the supplied screenshot. The developer subsequently reported successful persistence and verification rerun. The developer also confirmed temporary administrator removal. Absence after recreation was not separately reported.

## Protected backend verification (2026-12-23)

| Check | Result | Evidence |
|---|---|---|
| Backend token verification tests | Passed (11 passed) | `python -m pytest -q` in `backend` |
| Backend container running and healthy | Passed | `docker compose ps` |
| `/health` reachable | Passed | `scripts\verify-backend.cmd` |
| Unauthenticated `/api/me` returns `401` | Passed | `scripts\verify-backend.cmd` |
| Backend fetches JWKS from Keycloak over Compose network | Passed (1 key loaded) | `docker compose exec backend` check |
| CORS preflight from `http://localhost:5173` | Passed (`200`, origin allowed) | `OPTIONS /api/me` |
| Frontend production build | Passed | `npm run build` |
| Existing infrastructure verification | Passed (6/6) | `scripts\verify.cmd` |
| Live browser login and `200`/`403` checks | Passed (developer-reported, before audience enforcement) | Sign in at http://localhost:5173/ and call both endpoints |

Unit tests use an in-memory RSA key and do not require Keycloak. The developer reports completing browser login, valid-token `/api/me`, and manager vs employee role behavior (`200` vs `403`) before the audience change. Raw tokens were not printed or stored during verification.

## Stage 5 — API audience

- Developer reports completing the Keycloak audience preview verification and the previous live frontend/backend role checks.
- Backend audience enforcement and updated automated cases are implemented. Their execution and live integration after the audience change are pending.
- See [stage 5 acceptance checks](api-audience.md) for expected results. The existing smoke script does not prove wrong-audience rejection; the signed-token tests cover that case.
