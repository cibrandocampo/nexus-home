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
