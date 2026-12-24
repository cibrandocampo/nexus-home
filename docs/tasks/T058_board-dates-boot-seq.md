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

## Execution evidence
**Date**: 2026-12-24
**Files**:
- `firmware/api.{h,cpp}`: the answers are written in pieces (`Json`), with dates, `boot_id`, `seq`; `logHeadJson`, `logEntryJson`. `http.cpp`:
  streamed `/log`. `garage.{h,cpp}`: `State.now`; `recent()` removed. `push.{h,cpp}`: `BODY_MAX`.
- Host tests: dates and nulls, widest answers; `garage_test.cpp` has its own `recent()`.
- Simulator: the same fields, hooks `/sim/clock`, `/sim/boot_id`, `/sim/uptime_lag`, tests, contract. README and NOTES of the garage.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Firmware | `evidence/T058/build.txt` | pass, links |
| 2 | Platform and simulator | `evidence/T058/qa.txt` | pass |
| 3 | End to end | `evidence/T058/e2e.txt` | 51 passed |
| 4 | Bench board (extra) | `evidence/T058/bench/` | nulls before the time, dates after it; five full logs of 64 entries, 0.73 s each |

### Decisions
- The widest state takes 632 bytes, so the push body needs 671: its buffer grew to 720 (was 672), not by the 256 planned.
- Answers are written straight into their buffer: one `snprintf` with every value and five dates took too much of the 1 KB stack.
- `/sim/uptime_lag` takes the date with it, as lost ticks do on a board; the next request with the time corrects it.
- The simulator has no `/networks`: the README example is checked against `networksJson` instead.
- The bench ran a scratch build with a throwaway token, as in T057.

## QA — APPROVED (round 1)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make build`: host tests, widest answers (state 632 bytes), links (129264 bytes) | `docs/tasks/evidence/T058/qa/build.txt` | PASS |
| 2 | `make lint` | `docs/tasks/evidence/T058/qa/lint.txt` | PASS |
| 3 | Backend: 922 passed | `docs/tasks/evidence/T058/qa/backend.txt` | PASS |
| 4 | Frontend: 449 passed | `docs/tasks/evidence/T058/qa/frontend.txt` | PASS |
| 5 | Simulator and contract: 186 passed, 99 % coverage | `docs/tasks/evidence/T058/qa/simulator.txt` | PASS |
| 6 | `make e2e`: 51 passed | `docs/tasks/evidence/T058/qa/e2e.txt` | PASS |
| 7 | `respondLog()` run on the host from a scratch copy (ASan/UBSan): empty, full and dated log, and entries overwritten while sending. Always valid JSON, no gaps in `seq`, writes within 1024 bytes | `docs/tasks/evidence/T058/qa/stream.txt` | PASS |
| 8 | 7 mutations of the firmware in a scratch copy: all killed, baseline passes | `docs/tasks/evidence/T058/qa/stream-and-mutations.txt` | PASS |

The bench board was not contacted: its check (Execution evidence, 4) was only read, not repeated.

### Observations        (non-blocking)
- `respondLog()` has no host test in the repository (`http.cpp` is not compiled for the host); check 7 was a throwaway harness.
- `api.h`: "Every function returns the length of the whole answer" is not true of `networksJson`, which returns the cut length.
- `firmware-patterns` still describes `/log` as "recent events with uptime timestamps", without `seq`, `at` or `boot_id`.
