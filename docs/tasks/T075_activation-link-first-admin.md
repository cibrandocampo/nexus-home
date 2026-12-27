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
