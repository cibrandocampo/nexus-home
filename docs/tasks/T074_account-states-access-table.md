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

## Execution evidence
**Date**: 2026-12-27
**Files**: as listed above, plus `app/auth/pin.py` (its role check could not fail any more), `tests/test_production.py` (one more malformed key) and
`tests/conftest.py` (`allow` fixture: sets levels).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend coverage-backend` | `docs/tasks/evidence/T074/backend.txt` | 1265 passed. `users/service.py:81-83` depended on who won a race: a test that fixes the order was added and the whole suite run again (1266), 100 % |
| 1b | Suite in parallel shards, three rounds | the same command per shard (`evidence/T074/shards.sh`) | green three times, 100 % |
| 2 | `alembic` up, down, up, check | `docs/tasks/evidence/T074/migration.txt` | both ways, no differences |

### Decisions
- `change-password` checks the method, and the PIN of a code account still needs its emailed code: nothing else about the PIN changed.
- `sso` is `off` by default until T081 adds the connection (nudge does the same without its settings).
- Migration, a departure from Step 2: only a **code** account without permissions that never confirmed its email becomes unfinished. One with a password
  becomes waiting: "unfinished" means that a password account has no password yet, and this one has it. As unfinished it would answer `not_activated`,
  and only a new link would let it in; waiting, an administrator approves it and its password works. 1.5.0 makes one only when an administrator uses `set-password` on an unconfirmed sign-up.
- The documentation of `ALLOW_SELF_SIGNUP` (`.env.example`, `configuration.md`, the skills) goes with T076 and T079, as planned.

## QA — RETURNED (round 1)

**Date**: 2026-12-27

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend` | `docs/tasks/evidence/T074/qa/lint.txt` | PASS |
| 2 | Whole backend suite, 5 shards: 1266 passed, coverage 100 % | `docs/tasks/evidence/T074/qa/suite.txt` | PASS |
| 3 | New and concurrency tests, three times in a row | `docs/tasks/evidence/T074/qa/targeted-x3.txt` | PASS |
| 4 | Web tests and lint, simulator, garage host tests | `docs/tasks/evidence/T074/qa/{frontend,lint-frontend,simulator,firmware}.txt` | PASS |
| 5 | Production image builds | `docs/tasks/evidence/T074/qa/image.txt` | PASS |
| 6 | Alembic up, down, up, check, on an empty scratch database | `docs/tasks/evidence/T074/qa/alembic.txt` | PASS |
| 7 | `config` and an unknown email on the running service | `docs/tasks/evidence/T074/qa/live.txt` | PASS |
| 8 | Behaviour in all 48 method × level × state cells (QA's own probe) | `docs/tasks/evidence/T074/qa/matrix-probe.txt` | PASS |
| 9 | DoD 2: the delivered tests cover method × level × state | `docs/tasks/evidence/T074/qa/matrix-collected.txt` | FAIL (B1) |
| 10 | Step 2: seven kinds of account migrated both ways | `docs/tasks/evidence/T074/qa/migration-data.txt` | FAIL (B2) |

### Blockers
- **B1**: `platform/backend/tests/test_accounts.py`, `START` and `VERIFY` — DoD 2 asks for method × level × state, 24 cells each (4 code levels + 2
  password levels, × 4 states). Found 19 and 16. The code answers the missing ones correctly (check 8); only the tests are missing.
  - `START`: otp active `signup_access`; otp waiting `signup`, `signup_access`; otp deactivated `off`, `signup_access`.
  - `VERIFY`: otp active `signup_access`; otp waiting `off`, `signup`; otp deactivated `off`, `signup`, `signup_access`; password waiting `off`;
    password deactivated `off`.
- **B2**: `platform/backend/alembic/versions/20261227_c3f8a15e2d94_account_states.py:49-56` — Step 2 (and the plan) say `none`, active, never confirmed →
  `signup_pending`, whatever the method. The added `AND auth_method = 'otp'` sends password accounts to waiting instead (`none-pwd-unverified` in check 10),
  and `test_accounts_migration.py` asserts that (`with-password`). It is not in the Decisions. Waiting may well be the better result, since the account
  already has a password: either follow the text, or keep it and record the decision and its reason here and in the plan's Migration section.

### Observations
- The shards are equivalent to `make coverage-backend`: every `tests/test_*.py` is dealt once, each shard has its own database, and coverage is combined. The
  script's exit code ignores the coverage threshold, so the report has to be read.
- Until T076, `PATCH /api/users/{id}` with `is_active` true leaves `approval_requested_at` and `signup_pending` set, so deactivating that account later
  shows it as waiting or unfinished. T076 already covers it; it must not be released before.
- `users/schemas.py` is in Files as changed and needed no change.
- Two of the new tests wait 0.2 s for a request to reach a lock. If it were late they would still pass, without testing the race.
- The end-to-end suite was not run: the web still speaks the old model by design, until T077 and T079.

## QA — APPROVED (round 2)

**Date**: 2026-12-27

Since round 1 only `tests/test_accounts.py`, the plan and this file changed (file times), so the round 1 checks of the code, the migration in both
directions, the image and the other stacks still stand.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1: 24 `start` and 24 `verify` cells collected; the answers match those QA derived from the task in round 1 | `docs/tasks/evidence/T074/qa/round2/collected.txt` | PASS |
| 2 | B2: the departure and its reason are in the Decisions and in the plan's Migration section, and match what the migration does | `docs/tasks/evidence/T074/qa/migration-data.txt` | PASS |
| 3 | `make lint-backend` | `docs/tasks/evidence/T074/qa/round2/lint.txt` | PASS |
| 4 | Whole backend suite, 5 shards: 1279 passed (1266 + the 13 new cells), coverage 100 % | `docs/tasks/evidence/T074/qa/round2/suite.txt` | PASS |
| 5 | `alembic check` | `docs/tasks/evidence/T074/qa/round2/alembic.txt` | PASS |

### Observations
- The B2 decision says 1.5.0 "can hardly have made" such an account. There is one more way: an administrator using `set-password` on a sign-up that never
  confirmed. The migration handles it the same way, so nothing changes.
- The round 1 observations still apply; none blocks.
