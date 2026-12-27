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
