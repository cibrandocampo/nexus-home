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

## Execution evidence

**Date**: 2026-12-15

**Files**:
- `platform/backend/app/devices/state.py` — new: `store_state` (row locked with `FOR UPDATE` +
  `populate_existing`), `accepts`, `Stored`, `REBOOT_SLACK_S` (moved from the poller).
- `platform/backend/app/devices/poller.py` — `apply_state` removed; `_answered` is async and stores
  through `store_state`; `Answer.read_at` (the time the board answered); `restarted()` measures from
  `state_at`; a device removed during a failed poll ends quietly.
- `platform/backend/app/devices/commands.py` — stores the answer through `store_state` after the board
  answered; answers `state_age_s: 0`.
- `platform/backend/app/devices/{models.py,schemas.py}` — `Device.state_at`, `Device.state_age_s`;
  `DeviceOut.state_age_s`, `CommandOut.state_age_s`.
- `platform/backend/alembic/versions/20261215_5d2c8e41a7b3_device_state_at.py` — adds `state_at`, filled
  from `last_seen_at` where a state is stored.
- `platform/backend/tests/test_devices_state_store.py` — new (rev rules, restarts, a push during a
  command, events, `state_age_s`, the migration); poller, refresh and command tests updated.
- `platform/frontend/src/devices/devicesApi.js` — `useCommand` writes `state_age_s: 0` into both
  caches; `devicesApi.test.jsx` new; `test/devices.js` device has `state_age_s`.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend coverage-backend` | `docs/tasks/evidence/T033/backend.txt` | PASS: 769 passed, coverage 99 % |
| 2 | `make lint-frontend test-frontend` | `docs/tasks/evidence/T033/frontend.txt` | PASS: 293 passed |
| 3 | `make db-migrate` + dev stack | `docs/tasks/evidence/T033/dev.txt` | PASS: migration ran; every device's uptime moves over 6 s with `state_age_s` ≤ 2.2 s; a command answers `state_age_s: 0` and the detail shows it at once |

### Decisions

- **A restart is always a new state** (`changed_rev` true when `restart`): `rev` starts again at boot, so an
  equal `rev` after a restart says nothing (the existing poller test "after a restart the same rev is
  still a new state" keeps passing). The task's wording ("previous `rev` differs") would have dropped it.
- `last_seen_at` never goes backwards (a slow answer stored after a newer one keeps the later time).
- `restarted()` measures from `state_at` instead of `last_seen_at`: the stored `uptime_s` was read at
  `state_at`, and a rejected answer moves `last_seen_at` without `uptime_s`.
- The migration fills `state_at` only for rows with a stored state; a registered device that never answered
  keeps it null (first restart accepted, test covers both).
- The dev check's command went to the first listed device, which was the bench board `garage-33ad84`
  (allowed by CLAUDE.md): its light was switched on and back off.

## QA — APPROVED (round 1)

**Date**: 2026-12-15

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend` | `docs/tasks/evidence/T033/qa/lint-backend.txt` | PASS |
| 2 | `make lint-frontend` | `docs/tasks/evidence/T033/qa/lint-frontend.txt` | PASS |
| 3 | Targeted backend tests (state store, poller, refresh, commands) | `docs/tasks/evidence/T033/qa/targeted-backend.txt` | PASS: 109 passed |
| 4 | Same tests, 3 runs in a row | `docs/tasks/evidence/T033/qa/repeat-3x.txt` | PASS: 109 ×3 |
| 5 | Full backend suite with coverage | `docs/tasks/evidence/T033/qa/coverage-backend.txt` | PASS: 769 passed, 99 %, `state.py`/`poller.py`/`commands.py`/`models.py`/`schemas.py` fully covered (only `core/config.py` 121-122 missed, untouched) |
| 6 | `make test-frontend` | `docs/tasks/evidence/T033/qa/test-frontend.txt` | PASS: 293 passed, `devicesApi.js` 100 % |
| 7 | `make test-simulator` | `docs/tasks/evidence/T033/qa/test-simulator.txt` | PASS: 155 passed |
| 8 | Garage firmware host tests | `docs/tasks/evidence/T033/qa/firmware-host-tests.txt` | PASS |
| 9 | `make build-frontend` | `docs/tasks/evidence/T033/qa/build-frontend.txt` | PASS |
| 10 | `make db-migrate` on dev, `alembic current` | `docs/tasks/evidence/T033/qa/db-migrate.txt` | PASS: head `5d2c8e41a7b3` |
| 11 | Dev stack: every device's uptime moves over 6 s, `state_age_s` < 2 s; command to simulator `garage-5e1a0a` answers `state_age_s: 0`, detail shows it at once (light put back) | `docs/tasks/evidence/T033/qa/dev-stack.txt` | PASS |
| 12 | Review: scope, spec rules (lock + `populate_existing`, accept rules, nothing but `last_seen_at` on reject, events only on `changed_rev`/`restarted`), tests per Step 5, plan consistency | code review | PASS |

### Observations (non-blocking)
- `changed_rev` is true on any accepted restart (even an equal `rev`), a documented deviation from the
  task's wording that keeps the old `force` behaviour; it matches the plan's intent.
- Inherent to the spec's non-restart rule: a command (or refresh without restart detection) answer from
  a board that rebooted and whose new `rev` is already >= the stored one is accepted as a normal state,
  writing the low `uptime_s` and a fresh `state_at`, so `restarted()` will not report that restart. Rare
  (`rev` would have to climb past the old value before the first poll); worth keeping in mind for T034's
  push path, which must not store a restart state itself.
- When a command's answer is rejected (a newer push stored meanwhile), the response carries that newer
  state with `state_age_s: 0` although it was read slightly earlier; harmless for the ticking values.
- `test_events_only_for_what_really_changed` walks five cases in one test; they all check one rule
  (publish only on a real change), so acceptable.
