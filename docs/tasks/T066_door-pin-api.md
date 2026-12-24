# T066 — Door PIN: storage, API and the check before opening

**Plan**: docs/plans/door-open-pin.md · **Depends on**: T054 (merged with this branch)

## Context
Opening the door from the platform will ask for the user's own PIN, a speed bump against slips. This task is the whole backend.

## Objective
The platform refuses `open` and `toggle` on a `cover` without the caller's right PIN, and a user can create and change their own.

## Step 1 — Storage
Migration after `e5a91c3d7b20`: `users.pin_hash` (String 100, null) and `users.pin_failures` (integer, default 0, not null). `User.pin`
is a property: `none`, `set` or `blocked` (`pin_failures` ≥ 5).

## Step 2 — One schema for the session's user
`OwnUserOut(UserOut)` with `pin`, in `SessionOut`, `GET` and `PATCH /api/auth/me` and `PUT /api/auth/pin`. `/api/users` keeps `UserOut`.

## Step 3 — Create and change
- Under `_lock_self`, taken before deciding whether a proof is needed. A proof sent with a first PIN is ignored.
- `PUT /api/auth/pin` `{pin, password?, code?}`: exactly four ASCII digits (422 otherwise). First PIN: no proof. Otherwise 403
  `proof_required` when neither proof comes. Accounts with a password prove it with `password` under the sign-in lockout
  (`_check_password`), code accounts with `code` (`otp.verify_code`); the other one answers `method_mismatch`. Both at once: 400
  `invalid_request`. A right proof, the new hash and `pin_failures = 0` are one commit.
- `POST /api/auth/pin/code` (204): code accounts only (`method_mismatch` otherwise). Email template `pin_code` in three languages (nine
  files), saying not to share it. Its own limit, 3 an hour per user, counted after checking that email is configured.
- Both need the role `user`, like the door itself.

## Step 4 — Check before opening
In `commands.send`: `pin` leaves the parameters first; order: entity and command, parameters, online, PIN, board. The answers are the plan's
table. The user's row is locked (`sessions.lock_user`) and read again: gone or disabled → 401 as elsewhere. Failure count and audit
row in one commit; a right PIN with no failures behind it writes nothing. Commit before the board is called
(a rollback would expire `device`); roll back only where it raises.
`DeviceOut.entities` carries `pin_commands` on covers, on a copy, replacing whatever the board sent.

## DoD
1. Ruff clean; full backend suite green; changed files 100 % covered.
2. Tests for: every row of the command table; the board never called on a refusal; the PIN in no audit row, log or answer; parallel wrong
   guesses never above five; an offline board costs no attempt; `close`, `stop` and the light need none; `toggle` does; create,
   change with each proof, each wrong proof, `proof_required`, `method_mismatch`, both at once; a malformed PIN does not spend the code;
   the limit apart from the sign-in one and not used up without email; an account changed or deleted meanwhile; a board's own
   `pin_commands` replaced; the state present in every session answer and absent from `/api/users`.
3. Migration up, down and up; `alembic check` clean.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and tests | ruff, pytest | `docs/tasks/evidence/T066/backend.txt` | all green |
| 2 | Migration | alembic | `docs/tasks/evidence/T066/migration.txt` | both ways |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/{users,auth,devices,core,emails/templates/pin_code}` | Change, add |
| `platform/backend/alembic/versions/` | New migration |
| `platform/backend/tests/test_door_pin.py` | New |
| `platform/backend/tests/{test_devices_commands,test_emails}.py` | A PIN where the door opens; the new template |
| `.claude/skills/platform-api/SKILL.md` | The new codes |

## Execution evidence
**Date**: 2026-12-24
**Files**: `app/auth/pin.py`, `tests/test_door_pin.py`, the `pin_code` template and migration `d2b7f04e9c61` — new; the rest as listed.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Ruff; 1119 backend tests, Mailpit included | `docs/tasks/evidence/T066/backend.txt` | pass |
| 2 | Migration to 1.3.1 and back; `alembic check` | `docs/tasks/evidence/T066/migration.txt` | pass |

### Decisions
- Refusals are recorded in the audit trail with the failure they count, in one commit.
- The code to change the PIN is an ordinary sign-in code: the email says not to share it.

## QA — round 1: RETURNED (2026-12-24)
- **B1** a board whose entity had `commands` that is not a list made the device list answer 500 for everybody → `commands_of` takes
  anything else as none, also when sending a command, with tests.
- Observations: tests for the lock's release and for the stored entities; the plan says what a malformed PIN gets.

## QA — round 2: APPROVED (2026-12-24)
1126 tests, changed files 100 % covered; 17 odd boards through the API without a 500.
