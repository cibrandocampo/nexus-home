# T076 — Users and access API for administrators

**Plan**: docs/plans/sign-in-and-accounts.md · **Depends on**: T075

## Context
Nudge's `administration.py` and the second half of `accounts.py`, over today's `/api/users` (its paging, search and locks stay).

## Objective
Administrators approve, reject, create and change accounts and decide what each method allows, and no change leaves the platform without an administrator able to sign in.

## Step 1 — Protections (`app/users/accounts.py`, `service.py`)
- One lock for everything that can remove an administrator: every row with role `admin`, by id, then the target's; it still checks that who acts is an active administrator.
- Able to sign in: active administrator, method on, and a password hash if it uses a password. If there was one before the change and there is none after: 409 `last_admin`, nothing saved.
- Used by: role, active, method, deletion and the access table. `cannot_delete_self` stays.

## Step 2 — `/api/settings/access` (admins)
- `GET` → `{levels: {sso, otp, password}, accounts: {sso, otp, password}, sso_configured}`: `accounts` counts the ones of each method, deactivated left out; `sso` is `off` and `sso_configured` false until T081.
- `PATCH` with one or more methods. 422 for a level the method cannot have and, until T081, for `sso`. Open sessions go on when a method is turned off.

## Step 3 — `/api/users`
- Out: adds `state` and `requested_at`. List: a repeatable `state` filter replaces `active`; with only `waiting`, the oldest request first. `total` counts what the filter gives.
- `POST`: no `password` field. Code account: active. Password account: unfinished, `require_can_send` before saving, then the link; the answer carries `link_sent`
  (null when none was due). 409 `method_off` for a method that is off. An unfinished code account with that email is replaced.
- `PATCH`: adds `email` (409 `email_taken`; pending codes deleted; replaces an unfinished code account). Method: 409 `method_off`; erases the password, ends the sessions.
  An active or unfinished account that moves to password becomes unfinished and gets the link; a waiting or deactivated one keeps its state and gets none.
  `is_active` true lets in a waiting or deactivated account: active, or unfinished with the link if it uses a password and has none (nudge's `_let_in`). `is_active` false also clears
  `signup_pending` and `approval_requested_at`, so that the state is `deactivated`. A link that is due is checked before saving. All the changes or none.
- `POST /{id}/approve`: only a waiting account (404 otherwise), let in as above. If it ends active, email `account_approved` (three languages, nudge's wording), best effort; if it ends unfinished, the link.
- `POST /{id}/reject`: deletes a waiting account; 404 if it does not wait any more. Not a plain `DELETE`: another administrator may have just approved it.
- `POST /{id}/send-link`: 204; 409 `no_link` for an account that cannot use one, `method_off`; 503 `email_not_configured`, or `email_failed` when the server fails.
- `POST /{id}/set-password` goes away.
- Deactivating and demoting end the sessions, as today.

## DoD
1. `make lint-backend` clean; `make coverage-backend` green; changed files at 100 %.
2. Tests: the last administrator protected in the five operations; two administrators removing each other at once, by each pair of role, method and table; 401 and 403
   on every new route; approve against reject at once; an email change voids a code already sent; a waiting password account without a password when approved, a deactivated one whose method changes, and one deactivated while waiting or unfinished; a failing mail server never undoes an approval or a creation;
   without a mail server nothing is saved.
3. `platform-api` and `platform-security` skills describe the endpoints, codes and rules.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and tests | `make lint-backend coverage-backend` | `docs/tasks/evidence/T076/backend.txt` | all green |
| 2 | Concurrency tests, five times | `pytest -k` in the backend container | `docs/tasks/evidence/T076/repeat.txt` | all green |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/users/access_router.py`, `app/emails/templates/account_approved/` | New |
| `platform/backend/app/users/{accounts,service,router,schemas}.py`, `app/main.py` | Change |
| `platform/backend/tests/` | New `test_access_api.py`; `test_users_admin.py` |
| `.claude/skills/{platform-api,platform-security}/SKILL.md` | Endpoints, codes, rules |
