# T079 — Accounts: end to end, upgrade rehearsal and docs

**Plan**: docs/plans/sign-in-and-accounts.md · **Depends on**: T078

## Objective
Phase 1 is proven on the production image, from a real 1.5.0 database and back, and documented. It closes the first PR.

## Steps
1. **Helpers**: `ADMIN.password` is the one chosen in the setup, different from `ADMIN_PASSWORD`; `global-setup.js` completes the setup form; `activate(page, email, password)` opens the link
   from Mailpit; `createUser` with a password account uses it; `signUp` ends in "Waiting for approval"; `approve(page, email)`; the access table through the API.
2. **Specs**: `signup` (waits, approved, gets the email, enters; and with register-and-enter); new `accounts` (activation, a used link, a rejected request, a method turned off seen on the sign-in
   screen, sessions closed by a new password); adapted: `password`, `door-pin`, `devices`, `navigation`, `profile`, `admin` (a deactivated account is "not found"). A spec that changes the table puts it back, and one that leaves
   somebody waiting rejects them at the end (`devices` too): the mark changes the name of the Settings tab, which `navigation` looks for.
3. **Upgrade rehearsal** on throwaway containers with the published 1.5.0 image: one account of each kind (admin, user with each method, `none` confirmed, never confirmed, disabled, with live sessions) → this
   image → check states, that everybody keeps their password and that old sessions of `none` accounts are refused, also after approving → `alembic downgrade` → 1.5.0 starts, its clean-up runs, nobody waiting is
   deleted → up again.
4. **Docs**: `docs/configuration.md` (`ALLOW_SELF_SIGNUP` goes; what `ADMIN_PASSWORD` is for; what needs email; `restore_access`), `docs/deployment.md` (first start; step 7), `.env.example`, `README.md`,
   `CHANGELOG.md` Unreleased with "Upgrading" (registration closed until turned on; accounts without permissions show up as waiting, people whose access was withdrawn too, and rejecting
   deletes) and "Going back to 1.5.0"; `platform-*` skills.

## DoD
1. `make lint-e2e` clean and `make e2e` green; the new and rewritten specs twice.
2. Step 3 with its output in the evidence.
3. `git grep -n ALLOW_SELF_SIGNUP -- platform .claude` finds only the changelog.
4. NEEDS USER: the users and access screens on a phone.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | End to end | `make e2e` | `docs/tasks/evidence/T079/e2e.txt` | all green |
| 2 | Upgrade and back | docker | `docs/tasks/evidence/T079/upgrade.txt` | as step 3 |

## Files
| File | Action |
|------|--------|
| `platform/e2e/{global-setup.js,tests/}` | Helpers, new `accounts.spec.js`, seven changed |
| `platform/{CHANGELOG,README}.md`, `platform/docs/`, `platform/.env.example`, `.claude/skills/` | Docs |

## Execution evidence
**Date**: 2026-12-27
**Files**: as in the table above, plus `e2e/docker-compose.yml`, the `dev-workflow` skill and one test more in `WaitingUsers.test.jsx` (left by the QA of T078). The other `platform-*`
skills changed with their tasks.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-e2e` clean; `make e2e`: 72 passed | `docs/tasks/evidence/T079/e2e.txt` | PASS |
| 2 | The whole suite two times more, on copies of the tree (before the last changes of T078) | `docs/tasks/evidence/T079/e2e_run{1,2}.txt` | PASS |
| 3 | Upgrade from the published 1.5.0, back and up again; `restore_access` as documented | `docs/tasks/evidence/T079/upgrade.txt` | PASS |
| 4 | `ALLOW_SELF_SIGNUP` only in the changelog | `git grep` of DoD 3 | PASS |

### Decisions
- `E2E_NET` moves the end-to-end network, whose fixed addresses are taken on some machines (this one). The default does not change, so neither does CI.
- `setAccess` signs in from a context of its own: `page.request` shares its cookies with the page, and left the administrator signed in on the visitor's.
- The suite found two faults of T077 and T078, fixed there: the page remembered after a log out, and the name of the Settings tab.

### NEEDS USER
- The users and access screens on a phone.

## QA — APPROVED (round 1)

**Date**: 2026-12-27

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Linters: backend, frontend, simulator, `make lint-e2e` | `docs/tasks/evidence/T079/qa/lint.txt` | PASS |
| 2 | `make e2e` on the production image: 72 passed | `docs/tasks/evidence/T079/qa/e2e.txt` | PASS |
| 3 | Second run of `accounts`, `signup`, `admin`, `navigation`, `devices`: 26 passed | `docs/tasks/evidence/T079/qa/e2e_second.txt` | PASS |
| 4 | Upgrade rehearsal from the published 1.5.0, back and up again, on the image of check 2 | `docs/tasks/evidence/T079/qa/upgrade.txt` | PASS |
| 5 | The documented commands through the real `docker-compose.yml`: upgrade, going back, `restore_access`; first setup; registration closed by default | `docs/tasks/evidence/T079/qa/docs-commands.txt` | PASS |
| 6 | Backend: 1434 passed, coverage 100% | `docs/tasks/evidence/T079/qa/backend.txt` | PASS |
| 7 | Frontend: 632 passed, statements 99.86%, lines 100% | `docs/tasks/evidence/T079/qa/frontend.txt` | PASS |
| 8 | Simulator tests (99%) and firmware host tests | `docs/tasks/evidence/T079/qa/simulator.txt`, `firmware.txt` | PASS |
| 9 | `ALLOW_SELF_SIGNUP` only in the changelog | `docs/tasks/evidence/T079/qa/grep.txt` | PASS |
| 10 | Docs and changelog read against the code: defaults, what needs email, link validity, last administrator, clean-up | Review of the diff | PASS |
| 11 | The users and access screens on a phone | — | NEEDS USER |

The firmware was not compiled: nothing under `devices/` changes in this branch.

### Observations        (non-blocking)
- **O1**: `platform/docs/deployment.md`, step 4 — the first sign-in now comes before HTTPS (step 5). Over plain HTTP the chosen password travels in the clear, and with
  `COOKIE_SECURE=true` a browser does not keep the session cookie, so a reload signs the administrator out. The paragraph fits better at the end of step 5. From reading, not tried in a browser.
- **O2**: `platform/docs/configuration.md`, "What needs the mail server" — moving an existing account to a password needs it too (`_link_due` in `users/service.py`), and `restore_access` also
  reactivates a deactivated administrator (`let_in`). Neither is said.
- **O3**: the rehearsal has no account created in the new version with its password still unset when going back. By the migration it becomes one without permissions and without a password in 1.5.0,
  whatever its role was; the changelog only speaks of the people waiting.

## After the QA
The three observations are in the docs: the first administrator signs in once HTTPS is up; what else needs the mail server and what `restore_access` gives back;
and who comes back to 1.5.0 without permissions.
