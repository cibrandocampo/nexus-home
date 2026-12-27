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
