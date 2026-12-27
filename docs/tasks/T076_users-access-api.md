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

## Execution evidence
**Date**: 2026-12-27
**Files**:
- `app/users/access_router.py` — `/api/settings/access`.
- `app/users/accounts.py` — the lock that keeps an administrator able to sign in, levels, change of email.
- `app/users/{service,router,schemas}.py` — states, approve, reject, send the link; `set-password` is gone.
- `app/core/ratelimit.py`, `app/main.py`, `app/auth/router.py`, `app/emails/templates/account_approved/`.
- `tests/test_access_api.py`, `test_users_admin.py`, `test_emails.py`, `test_accounts.py`, `test_auth_concurrency.py`, `conftest.py`, `helpers.py`.
- `.claude/skills/platform-{api,architecture,backend,security}/SKILL.md`.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Lint, and the whole suite in five parallel parts with the coverage combined: 1420 passed, 100 % | `docs/tasks/evidence/T076/backend.txt` | PASS |
| 2 | The 51 concurrency tests, five runs | `docs/tasks/evidence/T076/repeat.txt` | PASS |

### Decisions
- `send-link` has a limit, 20 an hour for each administrator: the security checklist asks for one on whatever sends email.
- The skills `platform-architecture` and `platform-backend` also spoke of role `none` and of the order of the locks: brought up to date here.
- The web still speaks the old model until T077 and T078; the branch is not released before T079.

## QA — RETURNED (round 1)

**Date**: 2026-12-27

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Backend lint and format | `docs/tasks/evidence/T076/qa/lint.txt` | PASS |
| 2 | Whole backend suite: 1420 passed, coverage 100 % | `docs/tasks/evidence/T076/qa/backend.txt` | PASS |
| 3 | Concurrency tests, five runs of 51 | `docs/tasks/evidence/T076/qa/repeat.txt` | PASS |
| 4 | Frontend (561) and simulator (186), lint included | `docs/tasks/evidence/T076/qa/frontend.txt`, `simulator.txt` | PASS |
| 5 | Garage firmware host tests; platform image builds | `docs/tasks/evidence/T076/qa/firmware.txt`, `image.txt` | PASS |
| 6 | Own probes: combined changes, no mail server, a refused change restores everything | `docs/tasks/evidence/T076/qa/probes.txt` | PASS |
| 7 | Lock removed in a copy: role, active, method and deletion races fail as they should | `docs/tasks/evidence/T076/qa/mutation_no_lock.txt` | PASS |
| 8 | Lock removed in a copy: the table races should fail too | `docs/tasks/evidence/T076/qa/mutation_no_lock_table.txt` | FAIL |
| 9 | Own table races, each change legal alone: 28 pass with the lock, 10 fail without it | `docs/tasks/evidence/T076/qa/table_race_with_lock.txt`, `table_race_no_lock.txt` | PASS |

### Blockers
- **B1**: `platform/backend/tests/test_access_api.py`, `test_two_administrators_at_once_leave_one_able` — DoD 2 asks for the race by each pair of
  role, method and table; the 7 pairs with `table` cannot fail. Both administrators use codes, so `{"otp": "off"}` is a `last_admin` by itself, with or
  without a race: with the lock removed they passed 42 of 42 times (check 8). Expected: administrators with different methods, so that each change is
  legal alone and only both together leave nobody. For example A with a code and B with a password: B turns `otp` off while A demotes, deactivates or
  moves B to a code, or turns `password` off. Check that they fail without `.with_for_update()` in `keeping_an_administrator` (some need several tries).
  The code itself is right (check 9): only the tests change.

### Observations
- Approving, activating or changing the email of a password account while `password` is off sends a link and answers `link_sent: true`, though the person
  cannot sign in yet; `send-link` answers 409 `method_off` in the same case. The task does not say which is wanted.
- `is_active: true` also makes an unfinished code account active (the task names only waiting and deactivated). Harmless: signing in still needs the code.
- `platform/README.md` still describes role `none`: left to T079, which has the docs.

## Round 2 — after the QA
- **B1 fixed**: the pairs with the table have a test of their own, `test_a_method_turned_off_while_the_other_changes_leaves_one_able`: one administrator with a
  code and one with a password, so each change is legal alone (`test_each_of_those_changes_alone_is_accepted`) and only both leave nobody.
  With the lock removed in a copy, each of the 16 pairs fails at least once in 8 runs (`docs/tasks/evidence/T076/mutation.txt`); with it, 8 runs of 19 tests pass
  (`with_lock.txt`). Whole suite again: `backend.txt`.
- **Observations**: both behaviours stay. An approval or a change stands on its own, and its link works as soon as passwords are turned on again; `send-link`
  has nothing else to do, so it says why it cannot help.

## QA — APPROVED (round 2)

**Date**: 2026-12-27

Only `platform/backend/tests/test_access_api.py` changed since round 1; the frontend, simulator, firmware and image checks of that round still stand.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Backend lint and format | `docs/tasks/evidence/T076/qa/lint_r2.txt` | PASS |
| 2 | Whole backend suite: 1434 passed, coverage 100 % | `docs/tasks/evidence/T076/qa/backend_r2.txt` | PASS |
| 3 | B1: with the lock removed in a copy, each of the 16 pairs, the 7 with the table included, fails at least twice in ten runs | `docs/tasks/evidence/T076/qa/mutation_r2.txt` | PASS |
| 4 | B1: with the lock, ten runs of the same 30 tests, each change alone included | `docs/tasks/evidence/T076/qa/with_lock_r2.txt` | PASS |

### Observations
- A single run of one pair does not always catch a missing lock; the 16 together did in each of the ten runs (6 to 12 failures).
- The behaviours noted in round 1 stay as they are, with the reason in "Round 2".
