# T081 — SSO: trip, registration, linking and door PIN

**Plan**: docs/plans/sign-in-and-accounts.md · **Depends on**: T080

## Context
Nudge's `backend/apps/users/oidc.py`, and `accounts.py: can_move_to_sso, move_to_sso`. Same outcomes, over FastAPI and the platform's locks.

## Objective
The API signs people in with the NAS, registers them, links existing accounts, and lets an SSO account change its door PIN.

## Step 1 — Data (one migration)
- `AuthMethod.sso`, in `ck_users_authmethod`. `ExternalIdentity` (`external_identities`): `user_id` (unique, cascade), `issuer`, `subject` (255), `username` (255, informative), `created_at`; unique (issuer, subject).
- `downgrade`: SSO accounts → `otp`; identities and the `sso` row of `sign_in_methods` deleted; the constraint narrowed.

## Step 2 — Rules
- Default level of `sso`: `signup`; `off` while `oidc_enabled` is false. `/auth/config` gives `sso_name`; `/api/settings/access` gives `sso_configured` and takes `sso` (422 without connection data).
- An SSO administrator is able to sign in only with an identity and the method on.
- `/api/users`: 409 `method_fixed` to create an SSO account or to change to or from it; out adds `external_username`. `restore_access` also takes an SSO administrator and removes the identity.
- `login/start` answers `method: "sso"` for an SSO account, and sends nothing. `verify`, `change-password` and `send-link` refuse it.

## Step 3 — Trip (`app/auth/oidc.py`)
- `GET /api/auth/oidc/start` and `/callback`: redirects with `Cache-Control: no-store`, 404 without OIDC. The callback always ends on `/login?sso=<result>`, with the twelve results of the plan, as in nudge's `_admit`,
  `_register` and `_email_taken`. Limit `OIDC_IP`, 30/min; over it, `limited`, never JSON.
- Cookie `nexus_oidc`: `sign()` of T075, purposes `oidc_flow` and `oidc_link`, HttpOnly, SameSite=Lax, path `/api/auth/oidc`, 600 s, `Secure` as `COOKIE_SECURE`; spent on every return.
- `allow_http` is `oidc_allow_http` or `ENV=development` (nudge: `DEBUG`): the fake NAS of the dev stack is http. `redirect_uri` from `SITE_URL`. The client runs in a thread and is reused. No database transaction is open while the NAS is asked.
- An email that `EmailStr` refuses or longer than 254 → `no_email`. Disposable domains are not checked. A new account takes its language from `Accept-Language`.
- Two callbacks at once for a new person end in one account.

## Step 4 — Linking
- `POST /api/auth/oidc/link/start` → `{email, method}`, and the code on its way for a code account (limits of `login/start`). `POST /api/auth/oidc/link` `{code}` or `{password}` → session (limits and lockout of `verify`).
  400 `expired` without a valid cookie or if the account can no longer be linked; 403 `method_off`. The identity comes from the cookie only.
- `move_to_sso`: under the account's lock, the level read after it; not for a `setup_pending` account; erases the password, deletes its codes and ends its other sessions.

## Step 5 — Door PIN
`POST /auth/pin/code` and `PUT /auth/pin` treat an SSO account as a code one.

## DoD
1. `make lint-backend` clean; `make coverage-backend` green; changed files at 100 %.
2. Tests: every result; state, nonce or cookie altered, of the other purpose, expired, used twice; an identity with another email, or of a deactivated account; an unfinished registration does not block; linking
   with a code, a password, a wrong one until the lockout, an account changed meanwhile; turning SSO off while an administrator links; the door PIN.
3. Migration up, down with an SSO account, an identity and an `sso` row, up; `alembic check` clean.
4. No code, token, email or secret in the log: a test captures it.
5. `platform-api` and `platform-security` skills updated.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and tests | `make lint-backend coverage-backend` | `docs/tasks/evidence/T081/backend.txt` | all green |
| 2 | Migration | alembic | `docs/tasks/evidence/T081/migration.txt` | both ways |
| 3 | A trip on the dev stack | `curl` with a cookie jar | `docs/tasks/evidence/T081/trip.txt` | `/login?sso=pending`, then `done` after approving |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/auth/oidc.py`, `platform/backend/alembic/versions/`, `platform/backend/tests/test_oidc.py` | New |
| `platform/backend/app/users/{models,accounts,service,schemas,restore_access,access_router}.py`, `app/auth/{router,schemas}.py`, `app/core/ratelimit.py`, `app/main.py` | Change |
| `.claude/skills/{platform-api,platform-security}/SKILL.md` | Endpoints, codes, cookie |

## Execution evidence
**Date**: 2026-12-27
**Files**: as listed, plus `app/auth/service.py` (what `router.py` and `oidc.py` share, moved out of the router), `app/users/router.py` and the `platform-architecture` skill.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Lint, whole backend suite and coverage (five shards, one database each) | `backend.txt` | green, 100 % |
| 2 | Migration down with SSO accounts, an identity and an `sso` row, and up; `alembic check` | `migration.txt`, `test_accounts_migration.py` | both ways, no drift |
| 3 | A trip through the dev stack and its fake NAS | `trip.txt` | `pending`, `done` once approved, a session; no address in the log |

Seven protections removed one at a time in a copy (email compared, no transaction open while the NAS is asked, level read under the lock, sessions ended when linking,
first administrator not linkable, identity needed to count as an administrator, identity forgotten by `restore_access`): a test failed each time.

**After round 1 of QA**: B1, a sign-in held after `_find` while an administrator deactivates the account; O1, both missing tests; O2, the username in the linking cookie is cut
to 100 characters (4 KiB with 255 emoji); O3, the tests of the locks release what they hold before they assert. The five protections (`_find`'s lock, `_to_link`'s lock, the method checked in `link`,
`oidc_allow_http`, the length) were removed one at a time: a test fails each time, and none hangs (`backend.txt`).

### Decisions
- `user_id` is the key of `external_identities`: an account has one identity at most, and no other id is needed.
- `method_mismatch` has one text now, "This account signs in another way": with three methods the old ones were wrong for SSO.
- `PATCH /settings/access` with `sso` and no connection data answers 422 `sso_not_configured`.
- The email the NAS states is written as the platform writes a typed one before it is compared or stored.
- `external_username` is only in the answers for administrators.

## QA — RETURNED (round 1)

**Date**: 2026-12-27

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Lint and format | `docs/tasks/evidence/T081/qa/lint.txt` | PASS |
| 2 | Tests of SSO, of `oidc_core` and of the migration: 165 | `docs/tasks/evidence/T081/qa/targeted.txt` | PASS |
| 3 | Whole backend suite, 1611 tests, 100 % lines and branches | `docs/tasks/evidence/T081/qa/suite.txt` | PASS |
| 4 | Frontend (632 tests), simulator (186), garage host tests and build, production image | `docs/tasks/evidence/T081/qa/{frontend,simulator,firmware,image}.txt` | PASS |
| 5 | Migration on a database of its own: down with an SSO administrator, an identity and an `sso` row, up, `alembic check` | `docs/tasks/evidence/T081/qa/migration.txt` | PASS |
| 6 | Trips on the dev stack: `pending`, replayed, another browser, cancelled, `link` with the emailed code, `done`; nothing private in the log | `docs/tasks/evidence/T081/qa/trip.txt` | PASS |
| 7 | Probes: four links at once, two accounts for one identity, a deactivation during a sign-in, an old password link after linking, odd emails and queries, signed cookies as access tokens | `docs/tasks/evidence/T081/qa/probes.txt` | PASS, but for O2 |
| 8 | 36 protections removed one at a time in a copy: 33 noticed | `docs/tasks/evidence/T081/qa/{mutations,link-lock}.txt` | FAIL (B1; O1 for the other two) |
| 9 | Rules and results against nudge at `ea4d78c`; skills | reading | PASS |

### Blockers
- **B1**: `platform/backend/app/auth/oidc.py`, `_find`: `.with_for_update(of=User, key_share=True)` has no test. Its docstring promises that an account an administrator deletes or
  deactivates meanwhile is seen, but without that line the 124 tests of `test_oidc.py` pass (`mutations.txt`, `find-no-lock`). The code is right today; losing the lock would be silent and matters:
  a deactivation between `_find` and the session no longer waits, a live refresh token is left behind, and it works again (200, not 401) when the account is reactivated (`find-lock.txt`).
  Expected: a test that holds the callback after `_find` (for example in `open_session`), deactivates the account meanwhile, and checks that no live session is left; it must fail without the lock.

### Observations
- **O1**: two more changes that no test notices. `allow_http` without `settings.oidc_allow_http`: only `ENV=development` is tested (it fails closed, and T083 will use it). `link` without its check of the
  method: a password account that still has a code from before an administrator changed its method could be linked with that code.
- **O2**: the linking cookie passes 4096 bytes, the limit of browsers, with a username of 255 emoji (4378): `link` would then answer `expired`. Not realistic on a NAS; cutting the username shorter there avoids it.
- **O3**: without the lock of `_to_link`, `test_sso_turned_off_while_an_administrator_links[link]` fails and then hangs, because the held request is never released: a regression would show in CI as a timeout.

## QA — APPROVED (round 2)

**Date**: 2026-12-27

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Lint and format | `docs/tasks/evidence/T081/qa/round2/lint.txt` | PASS |
| 2 | Whole backend suite, 1615 tests, 100 % lines and branches | `docs/tasks/evidence/T081/qa/round2/suite.txt` | PASS |
| 3 | B1: without the lock of `_find`, in a copy, only `test_an_account_deactivated_while_it_signs_in_keeps_no_session` fails | `docs/tasks/evidence/T081/qa/round2/mutations.txt` | PASS |
| 4 | O1 and O2: the setting ignored, the method unchecked and the username uncut break one test each | `docs/tasks/evidence/T081/qa/round2/mutations.txt` | PASS |
| 5 | O3: without the lock of `_to_link` its two tests fail, and the run ends in 13 s instead of hanging | `docs/tasks/evidence/T081/qa/round2/mutations.txt` | PASS |
| 6 | `test_oidc.py` three times in a row, untouched: 128 passed each | `docs/tasks/evidence/T081/qa/round2/mutations.txt` (`control`) | PASS |

Not run again: the other stacks, the image, the migration and the trips of round 1. Since then only one line of `oidc.py` and its tests changed.

### Observations
None.
