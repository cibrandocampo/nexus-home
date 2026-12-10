# T033 — Backend: one conditional write of a board's state

**Plan**: docs/plans/navigation-and-push.md (phase B, "Shared apply path") · **Depends on**: T023 (phase
A, merged)

## Context
Four paths store a board's `/state`: the poller, the refresh endpoint (T023), commands
(`app/devices/commands.py`, which loads the device, waits for the board, then calls `apply_state`), and
from T034 the push endpoint. `apply_state` (`app/devices/poller.py`) today: sets `last_seen_at` and
`uptime_s` first, rejects an older `rev` unless `force` (restart), otherwise stores the state. With 2 s
polling, a stale write (a slow command commit landing after a newer state) healed within 2 s; with
pushes and a 60 s heartbeat it would not. The plan's refutation (O7, N3–N5, N8, P2, Q1, Q2, R1, R2) fixed
these rules.

## Objective
Every path stores a state through one conditional write that never overwrites a newer state, keeps
storing same-`rev` answers, handles restarts (including after an offline period), publishes events only
when it really changed something, and records when the state was read (`state_at`, exposed as
`state_age_s`).

## Step 1 — Columns
`Device.state_at` (timestamptz, null). Migration: add it and fill it from `last_seen_at` for existing
rows.

## Step 2 — `store_state(db, device_pk, state, read_at, *, restart=False) -> Stored`
In `app/devices/service.py` (or a new `app/devices/state.py`), called **after** the board answered (never
holding a lock while waiting for a board):
1. Load the row with `select(Device).where(…).with_for_update().execution_options(populate_existing=
   True)` (or `db.refresh(device, with_for_update=True)`), so the command path's in-session copy is
   refreshed.
2. `last_seen_at = read_at` always.
3. Accept when `restart` is false and (`device.rev is None or new_rev >= device.rev`); or when `restart`
   is true and (`state_at IS NULL or state_at < boot + REBOOT_SLACK_S`), with `boot = read_at −
   uptime_s`.
4. When accepted: `state`, `rev`, `uptime_s` (validated as today), `state_at = read_at` together.
   When rejected: nothing else is written (`uptime_s` in particular is not, so a command answer from a
   rebooted board cannot hide the restart from `restarted()`).
5. Returns `Stored(accepted, changed_rev, restarted)`: `changed_rev` = accepted and the previous `rev`
   (read under the lock) differs; `restarted` = accepted with `restart`.
The callers publish `StateChanged` only when `changed_rev`, `Rebooted` only when `restarted`. A
duplicate `Rebooted` from two writers detecting the same restart within `REBOOT_SLACK_S` is accepted
(plan, R2).

## Step 3 — Use it everywhere
Poller (`_answered`), refresh (T023's shared read), commands (`commands.send` after the board answer):
replace direct `apply_state` mutations. `restarted()` keeps its two cases. Keep `apply_state` only if
something else still needs it; otherwise remove it and its tests move to the new function.

## Step 4 — `state_age_s`
`DeviceOut.state_age_s: float | None` computed server-side (`now − state_at`); the command answer
(`CommandOut`) gets `state_age_s: 0`. Frontend: `useCommand` (`devices/devicesApi.js`) writes
`state_age_s: 0` with the state in both caches; nothing else in the UI changes here (T036 uses it).

## Step 5 — Tests (`tests/test_devices_state_store.py` + updates)
- older `rev` rejected; same `rev` stored (counters move); newer stored;
- a push committed (simulate: a second session writes a newer `rev`) while a command waits for its board
  → the command's later write does not overwrite it, and its `uptime_s` is not written;
- restart with lower uptime stored; restart while offline longer than the previous uptime stored; the
  first restart after the migration (`state_at` filled from `last_seen_at`, and null) stored; a restart
  read right after a state read (1–2 s before the boot) stored; a second writer for the same restart
  outside the slack rejected;
- events published only for `changed_rev` / `restarted`;
- `state_age_s` in `DeviceOut` and `0` in `CommandOut`; the migration fills `state_at`.

## DoD
1. From `platform/`: `make lint-backend coverage-backend` pass; `make lint-frontend test-frontend` pass.
2. `make db-migrate` on the dev database, then the dev stack keeps both simulators updating (the
   dashboard counters move, a command shows at once).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Backend | `make lint-backend coverage-backend` | `docs/tasks/evidence/T033/backend.txt` | pass |
| 2 | Frontend | `make lint-frontend test-frontend` | `docs/tasks/evidence/T033/frontend.txt` | pass |
| 3 | Dev stack | migration + manual check | `docs/tasks/evidence/T033/dev.txt` | as DoD 2 |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/devices/{poller.py,commands.py,service.py,models.py,schemas.py}` (+ `state.py`) | Modify / create |
| `platform/backend/alembic/versions/<date>_device_state_at.py` | Create |
| `platform/backend/tests/test_devices_state_store.py`, poller/commands/refresh tests | Create / modify |
| `platform/frontend/src/devices/devicesApi.js` (+ test) | Modify |
