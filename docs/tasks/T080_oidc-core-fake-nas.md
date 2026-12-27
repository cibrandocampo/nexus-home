# T080 — OpenID Connect core and fake NAS

**Plan**: docs/plans/sign-in-and-accounts.md · **Depends on**: T079 (branch `feat/sign-in-and-accounts-sso`, from `main` once phase 1 is merged)

## Context
Nudge's `backend/oidc_core/` speaks the protocol and knows no framework; `dev/oidc_provider/server.py` behaves like Synology SSO Server. Both come from
`/home/cibran/workspace/nudge` at `ea4d78c`. MIT, same author.

## Objective
The platform has the protocol, its settings and a provider to test against. Nothing uses them yet.

## Steps
1. `backend/app/oidc_core/` (`__init__`, `client`, `errors`): same logic, this project's line length and lint; no import of `app` or a framework (a test checks it). Every check stays: issuer, `https`,
   no redirects, asymmetric signatures, `aud`/`azp`, nonce, `email_verified` false → no email, and the PKCE verifier without a zero byte in its hash. Any `noqa` says why.
2. `backend/tests/test_oidc_core.py`: nudge's tests with the patched paths changed; none dropped.
3. `requests` in `requirements.in`, `make lock`.
4. Settings: `oidc_discovery_url`, `oidc_client_id`, `oidc_client_secret`, `oidc_provider_name` (`Synology`), `oidc_allow_http` (false); `oidc_enabled` when the first three are set, spaces
   trimmed. `production_problems`: with OIDC on, discovery not `https` (unless `oidc_allow_http`) or `site_url` at its default. The secret is never printed. `conftest.py` blanks them.
5. Fake NAS in `platform/dev/oidc_provider/server.py` with its own small image, no dependency on the backend's: service `oidc` in the dev compose (`127.0.0.1:${DEV_OIDC_PORT:-19000}`) and in the e2e one (no port).
   Redirect URIs without a final slash. Its directory goes in
   `.github/dependabot.yml` (Docker, and pip if it has a requirements file). The dev backend always uses it, whatever `.env` says. The e2e server sets `OIDC_ALLOW_HTTP=true`.

## DoD
1. `make lint-backend` clean; `make coverage-backend` green; `app/oidc_core` at 100 %.
2. The number of tests in `test_oidc_core.py` is at least nudge's `oidc_core/tests.py`.
3. `make dev-up` healthy with the fake NAS; from the backend container a script does `begin()` → authorize → `complete()` and prints the identity.
4. The production image does not contain the fake NAS.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and tests | `make lint-backend coverage-backend` | `docs/tasks/evidence/T080/backend.txt` | all green |
| 2 | A whole trip | script in the backend container | `docs/tasks/evidence/T080/trip.txt` | the identity |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/oidc_core/`, `platform/backend/tests/test_oidc_core.py`, `platform/dev/oidc_provider/` | New |
| `platform/backend/requirements*`, `app/core/config.py`, `app/preflight.py`, `tests/{conftest,test_production}.py`, `platform/{dev,e2e}/docker-compose.yml`, `platform/.env.example`, `.github/dependabot.yml` | Change |
