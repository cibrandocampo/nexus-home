# T058 — Firmware and simulator: dates, boot_id and seq in the answers

**Plan**: docs/plans/board-time.md · **Depends on**: T055, T057

## Context
The board has dates (T055) and receives the time (T057); now its answers carry them. Fields are only added: the counters
(`uptime_s`, `since_s`, `remaining_s`, `t`, `age_s`) stay. RAM is nearly full, so `/log` is no longer built in one buffer.

## Objective
`/state`, the push, `/log` and `/networks` carry dates (null without one), `boot_id` and `seq`.

## Step 1 — Answers
- `stateJson` (state and push): `boot_id`, `time`, `booted_at`, `door.changed_at`, `light.off_at` (now + `remaining_s`; null when not timed).
- `/log`: `boot_id`, `time`, `uptime_s`, and `seq` and `at` in each event, newest first.
- `/networks`: `scanned_at` (now minus the age), null without a list or a date.
- Dates are `"2026-12-23T17:00:00Z"`. Write JSON keys only in `http.cpp` and `api.cpp`: the contract test reads only those.

## Step 2 — Streamed `/log`
Headers without `Content-Length` (`Connection: close` ends the answer), then entries one by one with `garage::entry(seq)` into the
existing `body`, sent when it fills. Stop at the first overwritten entry; always close the JSON. Remove the static
64-entry copy and `garage::recent()`. Move the formatting of one entry to `api.cpp` (`size_t logEntryJson(…)`), so host tests reach it.

## Step 3 — Buffers
After Step 2, which frees 1 KB: `push.cpp` `req` +256 bytes and `http.cpp` `req` +128 (the `Nexus-Time` header is about 56). Host test: state, push and log entry with every field at its widest (SSID all quotes, all numbers at
`uint32` maximum, all dates set) fit their buffers and are complete JSON. A push that does not fit is dropped without a
trace today (`len + 2 > room`): this test guards it.

## Step 4 — Simulator, README, contract
The simulator gives the same fields; a restart draws a new `boot_id` and loses the date. New hooks: `/sim/clock` (`{"offset_s": n}`: move
the board's clock) and `/sim/boot_id` (`{"value": "…"}`: the id after the next restart, to repeat one). README examples and field
notes, and `clock_set` in the list of events. The contract test sends a `Nexus-Time` first, so date types match the
examples, and one test covers the nulls before any time. Add the `/log` and `/networks` keys to the keys check.
Correct the RAM figures in `NOTES.md` (the 69 % leaves out the 8 KB heap).

## Constraints (from the refutation; they win over the steps above)
- A third simulator hook, `/sim/uptime_lag` (`{"seconds": n}`): `uptime_s` loses n seconds without a restart. `/sim/clock` only moves the date and cannot
  reproduce the 2026-12-23 incident, which came from the uptime.
- `api.cpp` now needs the boot id and the clock: update the source lists in `test/run.sh`.

## DoD
1. In `devices/garage-iot-controller`: `make build` passes, widest-fields test included.
2. From `platform/`: `make lint test` and `make e2e` pass (the platform ignores the new fields for now).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Firmware | `make build` | `docs/tasks/evidence/T058/build.txt` | tests pass, links |
| 2 | Platform and simulator | `make lint test` | `docs/tasks/evidence/T058/qa.txt` | pass, contract included |
| 3 | End to end | `make e2e` | `docs/tasks/evidence/T058/e2e.txt` | pass |

## Files
| File | Action |
|------|--------|
| `devices/garage-iot-controller/firmware/{api.h,api.cpp,http.cpp,push.cpp,garage.h,garage.cpp}` | Modify |
| `devices/garage-iot-controller/test/{garage_test,push_test,scan_test}.cpp`, `test/run.sh`, `README.md`, `NOTES.md` | Modify |
| `platform/simulator/sim/`, `platform/simulator/tests/`, `platform/simulator/README.md` | Modify |
