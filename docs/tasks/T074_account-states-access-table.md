# T074 — Account states, access table and migration

**Plan**: docs/plans/sign-in-and-accounts.md · **Depends on**: none

## Context
First task of the port of nudge's accounts model (`/home/cibran/workspace/nudge` at `ea4d78c`, `backend/apps/users/accounts.py`, `models.py`,
`views.py`: read them first). It puts the data and the rules under today's sign-in. The web and the users API still speak the old model until
T076–T078; the branch is released only after T079.

## Objective
An account has a state, each method has a level in the database, `/api/auth/login/*` obeys both, and role `none` no longer exists.

## Step 1 — Model (`app/users/models.py`)
- `Role`: `user`, `admin`. `User` loses `email_verified_at`; it gains `signup_pending` and `setup_pending` (bool, not null, false) and
  `approval_requested_at` (timestamptz, null). `role` defaults to `user`.
- `AccountState` and `User.state`, as nudge: active → `active`; else `approval_requested_at` → `waiting`; else `signup_pending` → `unfinished`; else `deactivated`.
- `SignInMethod` (`sign_in_methods`): `method` (primary key), `level` (`off`, `login`, `signup`, `signup_access`), and a check that `password` has
  neither registration level. Its method constraint accepts `sso` already; `AuthMethod` does not until T081.

## Step 2 — Migration (one, by hand, after the current head)
- Constraints: `ck_users_role` without `none`; the new table with its own.
- `none`, active, `email_verified_at` set → inactive, `approval_requested_at = created_at`. `none`, active, not set → inactive, `signup_pending`.
  `none`, inactive → stays inactive. All three get role `user`, and every refresh token of theirs is revoked.
- `downgrade`: waiting and unfinished → role `none`, active; `email_verified_at` comes back with `created_at` for everybody except unfinished code
  accounts (1.5.0's clean-up deletes the rest otherwise); the table and the three columns go.

## Step 3 — Rules (`app/users/accounts.py`)
- `sign_in_levels(db)`: the rows over the defaults (`otp` and `password` on `login`). `is_on`, `takes_new_people`.
- `register_by_code`, `unproven`, `release_email` (locks, then deletes the unfinished code account of that email), `new_account_state`,
  `finish_registration` (re-reads the level with the account locked).

## Step 4 — Sign-in (`app/auth/router.py`, `otp.py`)
- `POST /login/start`, in nudge's order: no account, or an unfinished code one → registers only if codes take new people, else 404 `user_not_found`;
  deactivated → 404 `user_not_found`; waiting → 403 `approval_pending`; method off → 403 `method_off`; unfinished password account → 403
  `not_activated`. `account_disabled` disappears. `email_not_configured` is still checked before anything is saved or counted.
- `POST /login/verify`: waiting or deactivated → `invalid_credentials`; wrong kind of proof → `method_mismatch`; method off → `method_off`. A right
  code of an unfinished account finishes it: `signup` commits it as waiting and answers 403 `approval_pending`; `signup_access` signs in; if registration was
  closed meanwhile, `invalid_credentials`. The `welcome_signup` email goes to unfinished accounts.
- A right code spends every other live code of the account.
- `GET /config`: `email_form`, `allow_self_signup` (from the levels), `sso_name` (null until T081).
- `change-password`: 400 `method_mismatch` for accounts that do not use a password.
- `allow_self_signup` leaves `config.py`, `conftest.py` and both compose files.

## Step 5 — The rest that reads the old model
- `scheduler.cleanup`: `signup_pending`, method `otp`, older than `UNVERIFIED_SIGNUP_DAYS`.
- `users/service.py`, `schemas.py`, `bootstrap.py`: only what is needed to run without `none` and `email_verified_at`. Tests that used `Role.none` to check
  permissions use an anonymous client or a `user` on an admin route.

## DoD
1. `make lint-backend` clean; `make coverage-backend` green; the changed files at 100 %.
2. Tests: method × level × state for `start` and `verify`; registration with each level; two sign-ups at once for one email; older codes refused after
   a right one; clean-up deletes only unfinished code accounts.
3. A migration test on its own database (or on the test one, back at head at the end): one account of each kind up and down, checking state, role,
   dates and tokens; and 1.5.0's clean-up condition, run as SQL after the downgrade, matches only the unfinished code account.
4. `alembic upgrade head`, `downgrade -1`, `upgrade head`, `alembic check` clean.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and tests | `make lint-backend coverage-backend` | `docs/tasks/evidence/T074/backend.txt` | all green |
| 2 | Migration | alembic in the backend container | `docs/tasks/evidence/T074/migration.txt` | both ways, check clean |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/users/accounts.py` | New |
| `platform/backend/app/users/{models,service,schemas,bootstrap}.py`, `app/auth/{router,otp,schemas}.py`, `app/core/{config,scheduler}.py` | Change |
| `platform/backend/alembic/versions/` | New migration |
| `platform/backend/tests/` | New `test_accounts.py`, `test_accounts_migration.py`; the ones that use the old model |
| `platform/{dev,e2e}/docker-compose.yml` | `ALLOW_SELF_SIGNUP` goes |
