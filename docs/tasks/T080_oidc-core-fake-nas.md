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

## Execution evidence
**Date**: 2026-12-27
**Files**: as listed, plus `platform/Makefile` (`lock` and the simulator's lint cover the fake NAS) and the `dev-workflow` and `platform-ci` skills.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Backend suite and coverage (five shards, one database each) | `backend.txt` | all green, 100 % |
| 1 | Lint, backend and fake NAS | `lint.txt` | clean |
| 2 | A whole trip, a code used twice, cancelled, NAS down | `trip.txt` | the identity; each refusal its own |
| 3 | 38 tests in `test_oidc_core.py`, 38 in nudge's | `grep -c "def test_"` | same |
| 4 | The fake NAS is not in the production image | `image.txt` | only `app/oidc_core` |

### Decisions
- `SITE_URL` of the dev stack follows `DEV_FRONTEND_PORT`: with another port the NAS would send people back to the wrong place.
- The start-up check only advises about the keys when a key is the problem.
- The Makefile defined `HOST_UID` after using it, so the simulator's targets ran as root and left files of root behind. Fixed.
- The import test also refuses `from ..core import`, which nudge's let through.

## QA — APPROVED (round 1)

**Date**: 2026-12-27

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Lint and format: backend, simulator and fake NAS (as the host user, not root) | `docs/tasks/evidence/T080/qa/lint.txt` | PASS |
| 2 | Targeted tests; `app/oidc_core`, `config.py`, `preflight.py` at 100 % | `docs/tasks/evidence/T080/qa/oidc-cov.txt` | PASS |
| 3 | Whole backend suite in five shards (not the serial `make coverage-backend`): 1485 passed, 100 % | `docs/tasks/evidence/T080/qa/backend.txt` | PASS |
| 4 | Simulator (186), frontend (632, and its lint), firmware host tests | `docs/tasks/evidence/T080/qa/{simulator,frontend,frontend-lint,firmware}.txt` | PASS |
| 5 | Same logic as nudge at `ea4d78c`: the diff is format, imports and docstrings; 38 tests in both, none dropped | `git show` against the files | PASS |
| 6 | Protections removed one at a time in a throwaway copy: the tests notice 15 of 16 (see observations) | `docs/tasks/evidence/T080/qa/mutations.txt`, `mutations2.txt` | PASS |
| 7 | `make dev-up` healthy, fake NAS on 127.0.0.1 only; whole trip from the backend container | `docs/tasks/evidence/T080/qa/{dev-up,trip}.txt` | PASS |
| 8 | e2e compose valid, `oidc` and the production `server` healthy; a trip from the production container; final slash, wrong secret and wrong verifier refused | `docs/tasks/evidence/T080/qa/e2e.txt` | PASS |
| 9 | The production container refuses to start with http discovery or the default `SITE_URL`, without printing the secret | `docs/tasks/evidence/T080/qa/e2e.txt` | PASS |
| 10 | The production image has `app/oidc_core` and not the fake NAS | `docs/tasks/evidence/T080/qa/e2e.txt` | PASS |

### Observations        (non-blocking)
- Adding `HS256` to `SIGNING_ALGORITHMS` breaks no test: PyJWT refuses the RSA key for HMAC by itself, so the forged tokens are still refused. The behaviour is tested, our own list is not.
- Until T083 the start-up check points to `docs/configuration.md`, which does not describe the `OIDC_*` settings yet; nor does `.env.example`. T083 lists both.
- `make lock` compiles with Python 3.14 and the images run 3.15. From before this task; the hashed install works.

After the QA: a test of our own list of signatures, the one change that no test noticed.
