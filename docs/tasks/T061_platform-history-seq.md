# T061 — Platform: history by boot and seq, with the board's dates

**Plan**: docs/plans/board-time.md · **Depends on**: T060

## Context
`history.py` still works out when a boot started from its uptime and finds repeated entries by comparing their content. Boards
on 3.0.0 send `boot_id`, `seq` and `at` in `/log`.

## Objective
Every event is stored once, with the date the board gave it.

## Step 1 — Data (one migration)
- `device_boots`: add `board_boot_id` (`String(8)`, null, **not unique**, indexed with `device_pk`) and `last_seq` (`BigInteger`, default 0);
  `started_at` nullable; drop `last_uptime_s` and `last_read_at`.
- `device_events`: add `seq` (`BigInteger`, null in old rows).
- The downgrade recreates the dropped columns with `last_uptime_s` = 2147483647, so 1.2.x starts a new boot, `last_read_at` = now,
  and gives `started_at` = now where it is null.

## Step 2 — Boot rows (`state.py`)
Storing a new boot, or the first state, creates its `device_boots` row in the same transaction, also when the `boot_id` repeats.
If the current `boot_id` has no row (devices from before this migration), any stored state creates it. `started_at` is the state's `booted_at`;
filled in by a later state when it was null, never changed afterwards.

## Step 3 — `history.py`
- `parse_log`: requires `boot_id`; entries have `seq`, `at` (UTC, or null), `t` and the rest, checked as today.
- The row is the **newest** one of the device with that `board_boot_id`, locked while storing. None: skip and wake the poller; history
  never creates rows.
- Store entries with `seq > last_seq`, oldest first, stopping at the first without `at`. `last_seq` becomes the last one
  stored. A gap in `seq` logs today's warning about lost events.
- Entries older than the retention are not stored but do move `last_seq`.
- Devices with `firmware_outdated` are skipped. Remove `same_boot`, `new_entries`, `BOOT_SLACK_S`, `DRIFT`.
- Attribution (`commands._credit`): a command up to **4 s** after the event (2 s today).
- `core/scheduler.py` keeps the latest boot of each device: check that it still holds.

## Step 4 — Tests
Two overlapping reads store once; a burst of identical events in one second is stored whole; more than 64 lost events; a restart
starts `seq` again; a repeated `boot_id`; the log of the previous boot arriving after the restart; a log before its boot is stored; an
entry without a date is stored by a later read; retention; an event at 03:00 read at 08:00 keeps its date; attribution with a
board 2 s behind; old firmware skipped; migration up and down with existing rows.

## Constraints (from the refutation; they win over the steps above)
- The migration check goes down to `c41f6a8d2e57` (the head of 1.2.x) and up again, not just one step: that is the real rollback, and it
  covers the migrations of T056 and T060 too.

## DoD
1. From `platform/`: `make lint test` and `make e2e` pass.
2. The migration goes up, down and up on a database with old boots and events, and old events stay.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and unit tests | `make lint test` | `docs/tasks/evidence/T061/qa.txt` | pass |
| 2 | End to end | `make e2e` | `docs/tasks/evidence/T061/e2e.txt` | pass |
| 3 | Migration | `alembic upgrade head`, `downgrade c41f6a8d2e57`, `upgrade head` in the dev backend container | `docs/tasks/evidence/T061/migration.txt` | no errors, same event count |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/devices/{history,state,commands,models}.py` | Modify |
| `platform/backend/alembic/versions/<date>_device_events_seq.py` | Create |
| `platform/backend/tests/` (`fakeboard`, history, commands, state store) | Modify |
