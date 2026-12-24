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

## Execution evidence
**Date**: 2026-12-24
**Files**:
- `app/devices/history.py` — `Entry`/`Log`, `parse_log` with `boot_id`, `seq` and `at`; `store_log` stores what is after `last_seq`.
- `app/devices/state.py` — `board_date`, the `device_boots` row written with the state, `newest_boot`.
- `app/devices/{models,commands,push}.py`, `alembic/versions/20261224_f6c2d8e40b17_device_events_seq.py`, tests, `platform-architecture` skill.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint`, backend (coverage), frontend and simulator tests | `docs/tasks/evidence/T061/qa.txt` | pass: 954 backend, 449 frontend, 186 simulator |
| 2 | `make e2e` | `docs/tasks/evidence/T061/e2e.txt` | 51 passed |
| 3 | Migration down to `c41f6a8d2e57`, up, down, up with 3 old boots and 120 old events (dev database, rows removed afterwards) | `docs/tasks/evidence/T061/migration.txt` | no errors, same events (count and checksum) |

### Decisions
- `store_log` locks the device (`FOR KEY SHARE`) before the boot row, the order `store_state` uses; the other order deadlocks (a test holds it).
- `parse_log` no longer compares an entry's `t` with the uptime, nor needs the uptime: with an uptime that fell behind, the events from
  before were skipped and, as `seq` went on, lost for good. The end-to-end spec being written for T063 found it.
- `core/scheduler.py` needs no change: the latest boot of a device is still the one with the highest id, and it is the one new states use.

## QA — APPROVED (round 1)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint` | `docs/tasks/evidence/T061/qa/lint.txt` | PASS |
| 2 | Backend tests with coverage | `docs/tasks/evidence/T061/qa/coverage-backend.txt` | PASS (954; every file of this task at 100 %) |
| 3 | Frontend and simulator tests | `docs/tasks/evidence/T061/qa/test-frontend.txt`, `test-simulator.txt` | PASS (449, 186) |
| 4 | `make e2e` (builds the production image) | `docs/tasks/evidence/T061/qa/e2e.txt` | PASS (51) |
| 5 | Migration on a throwaway database: up to `c41f6a8d2e57`, up, down, up; 6 old boots, 300 old events, one new boot without a start; `alembic check` | `docs/tasks/evidence/T061/qa/migration.txt` | PASS: same events (count and checksum), no drift from the models |
| 6 | Device tests, 3 runs in a row | `docs/tasks/evidence/T061/qa/repeat3.txt` | PASS (193 each) |
| 7 | 13 mutations of `history.py`, `state.py`, `commands.py` | `docs/tasks/evidence/T061/qa/mutations.txt` | PASS: 12 fail a test; `m3` survives (observations) |
| 8 | Extra cases: only expired entries, a gap behind an undated entry, a removed device | `docs/tasks/evidence/T061/qa/probes.txt` | PASS |
| 9 | Garage host tests | `docs/tasks/evidence/T061/qa/firmware-host-tests.txt` | PASS |

### Observations
- `history.py`, `boot.last_seq = last`: that expired entries move `last_seq` is right (check 8), but no test of the repository holds it.
  `test_a_board_up_for_longer_than_the_retention_gets_nothing_back` ends in a stored entry, so taking `last_seq` from the last *stored*
  one passes too (`m3`). A log with only expired entries, expecting `last_seq` to move, would hold it.
- `poller.py` 110->112 (provisioning that returns None) shows as uncovered in some runs and not in others, also without this change
  (`docs/tasks/evidence/T061/qa/poller-coverage.txt`): only timing covers it. Not from this task; a direct test would settle it.
- `commands._last_start_user` and the history list order by `at`. When a correction sets the board's clock back between a door's start and
  its end, the end can be dated before the start and lose its user. The plan accepts dates that go back a few seconds; ordering by `seq`
  within a boot would avoid it.

After the QA: `test_a_board_up_for_longer_than_the_retention_gets_nothing_back` now also reads a log with only expired entries (its `m3`).
