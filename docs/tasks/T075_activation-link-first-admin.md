# T075 — Activation link, first administrator and way back in

**Plan**: docs/plans/sign-in-and-accounts.md · **Depends on**: T074

## Context
Nobody but its owner should know a password. Nudge does it with a signed link (`backend/apps/users/password_link.py`, `views.py: setup, password_link`,
`accounts.py: complete_setup, restore_administrator`). Sessions end here where nudge keeps them: today's platform protection.

## Objective
A person sets their password with a link, the `.env` password only opens the setup of the first administrator, and a command lets an administrator back in.

## Step 1 — Signed values (`app/core/security.py`)
`sign(purpose, claims, seconds)` and `read_signed(purpose, token)`: HS256 with `SECRET_KEY`, `type` = purpose, expiry checked; None for anything altered,
expired or of another purpose. `decode_access_token` keeps refusing them (test it). T081 uses them for its cookies.

## Step 2 — The link (`app/users/password_link.py`)
- `link_for(user)`: `<SITE_URL>/activate#<token>`, 3 days, with the account id and a fingerprint of password hash, email and `last_login_at`: void when any changes.
- `require_can_send(db)`: 409 `no_site_url` when `ENV=production` and `SITE_URL` is its default; 503 `email_not_configured` (`EMAIL_BACKEND=memory` always can).
- `send_link(db, user) -> bool`: False when the server fails (logged by type). Email `set_password`, text and HTML, in the three languages, with nudge's wording.
- `set_password(db, token, password)`: under the account's lock; only active or unfinished password accounts; 400 `invalid_link`, `weak_password`.
  Finishes the account (`signup_pending` and `setup_pending` off, active), clears its failed logins and ends its other sessions.

## Step 3 — Endpoints (`app/auth/`)
- `POST /api/auth/password-link` `{token, password}` → session. 403 `method_off`. New limit `PASSWORD_LINK_IP`, 10/min.
- `POST /login/verify`: a right password of a `setup_pending` account → 403 `setup_required`, no session; the failed-login lockout counts as always.
- `POST /api/auth/setup` `{email, password, new_email, new_password, first_name, last_name}` → session. Works once. 400 `invalid_credentials`,
  `same_password`, `weak_password`; 409 `email_taken`; 403 `method_off`; same limit and lockout as `verify`. Language from `Accept-Language`.
- `bootstrap.ensure_admin` creates the account with `setup_pending`. Administrators that exist are not touched.

## Step 4 — `python -m app.users.restore_access <email>`
Only an administrator's email (exit 1 with a message otherwise). Puts `password` on `login` if it was off, makes the account a password one (erasing nothing if it
already was), ends its sessions and lets it in: active with a password hash, unfinished without one. It prints only the path (`/activate#…`) and says to open it on the app's address
within 3 days, as nudge: the last resort does not depend on `SITE_URL`. Same shape as `app/emails/settings.py`'s command. It does not need email.

## DoD
1. `make lint-backend` clean; `make coverage-backend` green; changed files at 100 %.
2. Tests: link used twice, expired, altered, after an email change, after a sign-in, of a waiting, deactivated or code account; the old refresh token is refused after
   setting the password; setup used twice, at once, with the same password, with a taken email; the `.env` password opens nothing after it, also after a restart;
   an administrator with `setup_pending` false signs in as before; the command in each case (with and without a password, `SITE_URL` at its default); emails in the three languages.
3. No token in the log: a test captures it.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and tests | `make lint-backend coverage-backend` | `docs/tasks/evidence/T075/backend.txt` | all green |
| 2 | The command and the setup on the dev stack | `docker compose exec`, `curl` | `docs/tasks/evidence/T075/live.txt` | as steps 3 and 4 |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/users/{password_link,restore_access}.py`, `app/emails/templates/set_password/` | New |
| `platform/backend/app/core/{security,ratelimit}.py`, `app/auth/{router,schemas}.py`, `app/users/{accounts,bootstrap}.py` | Change |
| `platform/backend/tests/` | New `test_password_link.py`, `test_setup.py`, `test_restore_access.py`; `test_bootstrap.py`, `test_security.py`, `test_emails.py` |

## Execution evidence
**Date**: 2026-12-27
**Files**: as listed above, plus `app/emails/settings.py` (`require_ready`, moved from the auth router to share it), `app/emails/templates/_button.html`.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend`; the whole suite in 5 parallel shards, coverage combined | `docs/tasks/evidence/T075/backend.txt` | clean; 1341 passed, 100 % |
| 2 | Setup, restart, command and link on a running server with a scratch database | `docs/tasks/evidence/T075/live.txt` | as steps 3 and 4; no token or password in the log |

### Decisions
- The right password of a `setup_pending` account clears its failed logins, as in nudge, although it opens no session.
- The setup names the new details `new_email` and `new_password`; the last name is optional, as in the profile.
- The password link checks that passwords are on before looking at the link, as nudge.
- An existing link stops working when the account's state stops allowing it, whatever the fingerprint says.

## QA — APPROVED (round 1)

**Date**: 2026-12-27

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend` | `docs/tasks/evidence/T075/qa/lint.txt` | PASS |
| 2 | Whole backend suite in 5 shards: 1341 passed, the number `--collect-only` finds; 100 % lines and branches | `docs/tasks/evidence/T075/qa/backend-suite.txt` | PASS |
| 3 | The task's tests, three times: 112 passed each | `docs/tasks/evidence/T075/qa/targeted-x3.txt` | PASS |
| 4 | Frontend (561 tests, lint) | `docs/tasks/evidence/T075/qa/frontend.txt` | PASS |
| 5 | Simulator (tests, lint) | `docs/tasks/evidence/T075/qa/simulator.txt` | PASS |
| 6 | Garage host tests | `docs/tasks/evidence/T075/qa/firmware.txt` | PASS |
| 7 | Production image builds | `docs/tasks/evidence/T075/qa/image-build.txt` | PASS |
| 8 | On that image, scratch database: setup (three at once, after a restart), `restore_access` (deactivated, passwords off, code account, `SITE_URL` at its default), old refresh token refused, link altered, weak, used, used again and as a session, email through Mailpit, limit | `docs/tasks/evidence/T075/qa/live.txt` | PASS |
| 9 | No token, password or email in the log: the test, and the last server's log, which served one link sent by email | `docs/tasks/evidence/T075/qa/live.txt` | PASS |

The garage firmware was not compiled: nothing under `devices/` changed.

### Observations
- `tests/test_password_link.py`, `test_no_token_reaches_the_log`: the filter on `aiosqlite` does nothing here (the project uses asyncpg) and can go.
- The tests of `sign` and `read_signed` are in `test_password_link.py`, not in `test_security.py` as the file table says; T081 uses both functions too.
- `docs/configuration.md` still says to change `ADMIN_PASSWORD` after the first login; T079 already covers it. The new codes and limit are not in the `platform-api` and `platform-security` skills yet: T076 lists those files.
