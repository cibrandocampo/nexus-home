# T060 — Platform: state and restarts by boot_id, no clocks

**Plan**: docs/plans/board-time.md · **Depends on**: T056, T058

## Context
On 2026-12-23 the stored state froze for good: restarts were inferred from the board's slow uptime
(`poller.restarted`, `state.accepts`). Boards on 3.0.0 send a `boot_id` in every state. If PR #87 (which patches the old rule in
`state.py` and `poller.py`) is merged by now, its code and tests go away here.

## Objective
`store_state` decides with `boot_id`, `rev` and the order of arrival. No clock takes part, and nothing can freeze it.

## Step 1 — Order of arrival (`state.py`)
`received()` returns the next number of a process-wide counter; every reader calls it when the answer or push arrives. The
last stored number per device is kept in memory. The platform runs as one process (`entrypoint.sh`, one worker).

## Step 2 — `store_state(db, pk, state, read_at, number, *, new_boot=False)`, under the row lock
1. `number` below the last stored one: late, dropped. Nothing remembered (platform just started): this check is skipped,
   **the ones below are not**.
2. No valid `boot_id` (`^[0-9a-f]{8}$`): old firmware. Stored as it comes, `devices.boot_id` cleared.
3. Device without any stored state: stored; not a restart.
4. Same `boot_id` and `rev` not older: stored.
5. Another `boot_id` (also from none to one), or same with a lower `rev`: a new boot. Stored only with `new_boot=True`; otherwise
   nothing is stored and the result says `suspect`.
`last_seen_at` moves as today. Remove `accepts`, `REBOOT_SLACK_S`, `poller.restarted`.

## Step 3 — Callers
- Poller and refresh (`_ask`, `_answered`): another `boot_id` than the snapshot → read `/info` (identity, as today) and store with
  `new_boot=True`. Same `boot_id` with a lower `rev` → read `/state` once more; still lower → the same; otherwise a normal
  store. A `suspect` result (the row changed meanwhile) → read again at once. `Rebooted`, `apply_info` and provisioning as
  today; no `Rebooted` for the first state ever. Drop `uptime_s` from `Rebooted` if nothing uses it.
- Push: `suspect` → 202 and `poller.wake`. Command: `suspect` → `poller.wake`, the command's result unchanged.
- A push whose `time` is more than 10 s from the platform's clock: a warning, at most once an hour per device.

## Step 4 — Firmware updates (`firmware/updates.py`)
Read `/state` just before the POST and keep its `boot_id` (or none; a failed read ends the update as an unreachable board does
today). The board is back when a state brings a different one; none → one and one → none count. Remove `RESTART_SLACK_S` and
the uptime checks. An update between two versions older than 3.0.0 is no longer followed.

## Step 5 — Data
`devices.boot_id` (`String(8)`, null), migration with downgrade. `DeviceOut.firmware_outdated`: there is a state and no `boot_id`.

## Step 6 — Tests (`fakeboard` sends `boot_id`; a new one after each restart)
Same boot by `rev`; late answer dropped; new boot from the poller reads `/info` and publishes `Rebooted` once; the same from a
push, a command and a refresh; repeated `boot_id` with a lower `rev`; push `rev` 11 handled before poll `rev` 10 is not a restart;
two concurrent writers; platform restart with and without a board restart; first state; old firmware, old → new and new
→ old; **a night of 7 h without reads with a clock 0.11 % slow keeps storing** (the incident); updates 2.2.0 → 3.0.0,
3.0.0 → 3.0.x and 3.0.0 → 2.2.0.

## Constraints (from the refutation; they win over the steps above)
- If the `/state` read before the POST fails, the update ends at once with `failed:no_answer` and nothing is sent. (Today's lost POST answer
  keeps being watched, as now.)

## DoD
1. From `platform/`: `make lint test` and `make e2e` pass.
2. `grep -rnE "REBOOT_SLACK_S|RESTART_SLACK_S|def restarted" platform/backend/app` finds nothing.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and unit tests | `make lint test` | `docs/tasks/evidence/T060/qa.txt` | pass |
| 2 | End to end | `make e2e` | `docs/tasks/evidence/T060/e2e.txt` | pass |
| 3 | Old rules gone | as DoD 2 | `docs/tasks/evidence/T060/grep.txt` | empty |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/devices/{state,poller,push,commands,models,schemas,bus}.py`, `app/firmware/updates.py` | Modify |
| `platform/backend/alembic/versions/<date>_device_boot_id.py` | Create |
| `platform/backend/tests/` (`fakeboard`, state store, poller, push, commands, refresh, updates) | Modify |

## Execution evidence
**Date**: 2026-12-24
**Files**:
- `app/devices/state.py`: `received()`, `boot_id()`, the new `store_state`; `poller.py`, `push.py`, `commands.py`: its callers.
- `app/firmware/updates.py`: the board is back with another `boot_id`. `models.py`, `schemas.py`, `bus.py`, migration `b3d5f1a7c920`.
- Tests of all of them; `fakeboard` sends `boot_id`. `platform-backend` skill: the rule.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Lint and unit tests | `evidence/T060/qa.txt` | pass, 939 backend tests, 99 % |
| 2 | End to end | `evidence/T060/e2e.txt` | 51 passed |
| 3 | Old rules gone | `evidence/T060/grep.txt` | empty |

### Decisions
- Going from a `boot_id` to none (back to an old firmware) is another run too, so it needs `/info` like any other: stored
  "as it comes" (Step 2.2) from a push, the platform would keep showing the old version. Between two old states it is stored as it comes.
- The read before an update: no answer → `failed:no_answer`; an answer with an error keeps its own code, as the POST does (a refused
  token stays `failed:device_token_invalid`). Nothing is sent in either case.
- A refresh overtaken by another write reads again, at most three times.
- PR #87 is not merged: `main` still has the old rule. If it is merged first, its changes to `state.py` and `poller.py` go away here.

## QA — RETURNED (round 1)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint` | `docs/tasks/evidence/T060/qa/lint.txt` | PASS |
| 2 | Backend tests with coverage | `docs/tasks/evidence/T060/qa/backend.txt` | 939 passed, 99 %; new line and branch without a test: FAIL (B1) |
| 3 | Frontend tests, frontend build | `docs/tasks/evidence/T060/qa/frontend.txt`, `build-frontend.txt` | PASS |
| 4 | Simulator tests | `docs/tasks/evidence/T060/qa/simulator.txt` | PASS (186) |
| 5 | `make e2e` (builds the production image) | `docs/tasks/evidence/T060/qa/e2e.txt` | PASS (51) |
| 6 | Old rules gone (DoD 2) | `docs/tasks/evidence/T060/qa/grep.txt` | PASS (no match) |
| 7 | Migration down, up and no drift from the models; 7 mutations | `docs/tasks/evidence/T060/qa/mutations.txt` | Migration PASS; 5 mutations survive (B1, observations) |

### Blockers
- **B1**: `platform/backend/app/devices/poller.py:101` and `:297->exit` — new code that no test runs (coverage report in `backend.txt`).
  Expected: a test where a `suspect` poll of an offline device publishes `WentOnline`, and one where a refresh stops after
  `REFRESH_READS` overtaken reads. Found: removing the publish loop, or `REFRESH_READS = 2`, leaves the tests green (`nopub`, `reads1`).

### Observations
- `app/firmware/updates.py:245`: using the stored `device.boot_id` instead of the one just read passes every test (`before`). It is
  objection O11 of the plan; a test with a stale stored `boot_id` would hold it. Worth adding with B1.
- `poller.py` `_ask`: the case "lower `rev`, then a normal one on the second read" has no test (`second`: not recomputing `new_boot`
  passes). The effect would be a needless `/info` and provisioning, not a false `Rebooted`.
- `push.py`: the commit of a `suspect` push (it only saves `last_seen_at`) has no test (`pushcommit`).
- A `suspect` push moves `last_seen_at`, so by reading the code a refresh within `REFRESH_REUSE_S` (1 s) returns the state of the
  old run without asking the board. The woken poller corrects it.
- The dev database is still at `c41f6a8d2e57`: the running dev app needs `make db-migrate`. QA did not touch it, so there was no live
  check of a simulator restart on the dev stack.

### After round 1
- **B1**: `test_a_push_handled_before_an_older_read_is_not_a_restart` now has the device offline and expects `WentOnline`;
  `test_a_refresh_does_not_chase_a_board_for_ever` expects three reads.
- The observations too: the run read before an update, a `rev` that went back only once, `last_seen_at` of a suspect push. Each of the
  QA's mutations (`nopub`, `reads1`, `before`, `second`, `pushcommit`) now fails a test.
- A refresh reuses a read under a second old by `state_at`, not by `last_seen_at`: after a push of a restart it returned the old run.
- `make db-migrate` run on the dev stack.

## QA — APPROVED (round 2)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint` | `docs/tasks/evidence/T060/qa/r2/lint.txt` | PASS |
| 2 | Backend tests with coverage | `docs/tasks/evidence/T060/qa/r2/backend.txt` | PASS (943; every file of this task at 100 %) |
| 3 | Frontend and simulator tests | `docs/tasks/evidence/T060/qa/r2/frontend.txt`, `simulator.txt` | PASS (449, 186) |
| 4 | `make e2e` | `docs/tasks/evidence/T060/qa/r2/e2e.txt` | PASS (51) |
| 5 | Old rules gone (DoD 2) | `docs/tasks/evidence/T060/qa/r2/grep.txt` | PASS (no match) |
| 6 | B1 and the observations of round 1: 6 mutations | `docs/tasks/evidence/T060/qa/r2/mutations.txt` | PASS: `base` is the unchanged code, each of the other 6 fails a test |
| 7 | Live, a simulator of this worktree: restart, uptime falling behind | `docs/tasks/evidence/T060/qa/r2/live.txt` | PASS: stored at once, one `restarted` in the log |
| 8 | Garage host tests | `docs/tasks/evidence/T060/qa/r2/firmware.txt` | PASS |

### Observations
- The running `sim-garage-a`/`-b` of the dev stack are older than this branch's simulator (no `boot_id`, `/sim/boot_id` answers 404): rebuild
  them (`make dev-up`) before checking T061 or T062 by hand. This check used a throwaway simulator; its device was removed afterwards.
