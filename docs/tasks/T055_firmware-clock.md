# T055 — Firmware: clock module, dated events and boot id

**Plan**: docs/plans/board-time.md · **Depends on**: none

## Context
The garage board counts 100 Hz ticks since boot, about 0.11 % slow, and has no date. Later tasks give it the
time in a request header (T057, T058). This one adds the clock and stamps events with it. No API change yet.

## Objective
The core stamps its events with UTC dates once it is given a time, and the board has a `boot_id` that never repeats.

## Step 1 — `firmware/clock.{h,cpp}` (namespace `clk`; `clock` clashes with `<time.h>`)
- State: a 64-bit offset `epoch_ms − ticks × 10`, whether there is a date, the pending step back, the tick of the
  last logged correction. Ticks come from the garage core. The main loop writes, inside the core's interrupt
  `Lock`; the timer interrupt only reads.
- `bool parse(const char* s, size_t len, int64_t& ms)`: exactly `YYYY-MM-DDTHH:MM:SS.mmmZ` (24 characters), valid
  calendar date, year 2024 to 2099. Anything else is refused.
- `void format(char* out, uint32_t epochS)`: `YYYY-MM-DDTHH:MM:SSZ`, with 32-bit `printf` arguments only (the board
  links newlib-nano, which has no `%lld`).
- `offer(int64_t ms)`:
  - no date yet: accept, and date backwards everything that has none (Step 2);
  - more than 2 s ahead of the board: accept at once, and forget any pending step back;
  - more than 2 s behind: keep it as pending; accept when the **next** offer implies the same offset within 2 s;
  - within 2 s: ignore, and forget any pending step back.
- `clock_set` event (new `Event`, source `Api`, `value` = correction in seconds, absolute; 0 for the first date): on the
  first date after a boot, and for corrections of 10 s or more at most once an hour. It must **not** change `rev`
  (`note()` does: record it directly under the lock).

## Step 2 — `garage.{h,cpp}`
- `LogEntry.at`: epoch seconds, `uint32_t`, 0 = unknown; stamped in `record()`.
- The door's last change and the boot get an epoch stamp of their own, next to the ticks they have.
- One `uint32_t` counter of all entries since boot; `seq` is computed from it, never stored (newest = total).
- `bool entry(uint32_t seq, LogEntry& out)`: copies one entry under a short lock, false when it was overwritten.
  `uint32_t lastSeq()`. Keep `recent()` until T058 removes its last user.
- A correction never changes a stamp already set. On the first date every missing stamp is filled from its ticks.
- `State` gains `doorChangedAt` and `bootedAt` (0 = unknown).

## Step 3 — `boot_id` (`firmware/bootid.{h,cpp}`)
8 lowercase hex characters. Drawn with `SATSE.random(uint8_t*, size_t)` after the WiFi module is up and before the web
server starts, in `net.cpp`. The call returns 0 and leaves the buffer untouched on failure: check it, 3 attempts.
If it still fails, use a boot counter kept in its **own** data flash block, written only in that case. Look at how
`settings.cpp` lays out its slots and take a block outside them: **stored settings must survive**. `const char* get()`.

## Step 4 — Tests (`test/clock_test.cpp`, added to `test/run.sh`; extend `garage_test.cpp`)
Parse: valid, wrong length, wrong separators, 31 April, 29 February in and out of leap years. Format at 2024-02-29,
2036-02-07, 2038-01-19 and 2099-12-31. Each `offer` rule, including a late header between two good ones. Dating backwards
of entries, door and boot. A stamp survives a correction. `seq` across a full ring. `clock_set`: first date, 9 s, 10 s, twice in
an hour, `rev` unchanged. `boot_id`: random works, fails once, always fails (two boots give different ids), settings
intact afterwards.

## Constraints (from the refutation; they win over the steps above)
- **Interrupt lock**: `Lock` is private to `garage.cpp`, does not nest (the inner one re-enables interrupts for the outer) and
  `record()` runs inside the timer interrupt. So `clk` functions take **no lock**: `garage.cpp` takes its one lock and calls them, and
  exposes `garage::offerTime(ms)` to the web server. No lock is ever taken inside `record()`.
- `garage_test`, `push_test` and `scan_test` compile `garage.cpp`: add `clock.cpp` to each of them in `run.sh`.
- **Flash**: `settings.h` exports where its area ends; `bootid.cpp` starts there, with a `static_assert`. Host tests share **one** flash
  array between both, or "settings intact" proves nothing.

## DoD
1. `make test` in `devices/garage-iot-controller` passes with the new tests.
2. `make build` links: only about 576 bytes of RAM are free, and an overflow fails the link.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Host tests | `make test` | `docs/tasks/evidence/T055/test.txt` | all pass, clock tests listed |
| 2 | Board build | `make build` | `docs/tasks/evidence/T055/build.txt` | links |

## Files
| File | Action |
|------|--------|
| `devices/garage-iot-controller/firmware/{clock,bootid}.{h,cpp}` | Create |
| `devices/garage-iot-controller/firmware/{garage.h,garage.cpp,net.cpp}` | Modify |
| `devices/garage-iot-controller/test/{clock_test.cpp,garage_test.cpp,run.sh}`, `test/stubs/` | Create / modify |

## Execution evidence
**Date**: 2026-12-24
**Files**:
- `firmware/clock.{h,cpp}`: the date as an offset from the ticks, the rules for accepting a time, text to time and back.
- `firmware/bootid.{h,cpp}`: random id, three attempts, counter in its own data flash block as fallback.
- `firmware/garage.{h,cpp}`: dates in entries, door and boot; `lastSeq()`, `entry()`, `offerTime()`; `clock_set`.
- `firmware/settings.{h,cpp}`: the flash layout is exported (`FLASH_BLOCK`, `FLASH_END`). `firmware/net.cpp`: draws the id.
- `test/clock_test.cpp`, `test/stubs/SoftwareATSE.h`, `test/run.sh`.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Host tests | `evidence/T055/test.txt` | pass, 20 clock sections |
| 2 | Board build | `evidence/T055/build.txt` | links |

### Decisions
- A step back takes the later of the two times that agree: it waited less on its way.
- The hour between logged corrections counts from the last one logged; the first date does not start it.
- **RAM**: 4 bytes are left before the heap (576 before). `LogEntry` grew by 4 bytes, twice over: the log, and the copy in
  `respondLog()` that T058 removes (1 KB). So the `http.cpp` buffer planned in T057 moved to T058.
- **Board only**, not compiled by the host tests: `SATSE.random` and the reading and writing of the boot counter in the real data
  flash. `-DBOOT_ID_COUNTER=1` forces the counter, so both are checked on the bench: T064, check 4.
- After QA round 1: the name `clock_set` is tested (B1); the board-only parts are documented and have a check (B2).

## QA — RETURNED (round 1)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Host tests, three runs | `docs/tasks/evidence/T055/qa/test-x3.txt` | PASS |
| 2 | Board build links (127080 bytes) | `docs/tasks/evidence/T055/qa/build.txt` | PASS |
| 3 | No compiler warning in `firmware/`; free RAM before the heap 576 → 4 bytes, as stated | `docs/tasks/evidence/T055/qa/ram.txt` | PASS |
| 4 | `SATSE.random` and the data flash driver behave as the code assumes (core 1.6.0 source) | `docs/tasks/evidence/T055/qa/core-api.txt` | PASS |
| 5 | Coverage of new code: `clock.cpp`, `bootid.cpp` 100 % of the lines the host compiles | `docs/tasks/evidence/T055/qa/coverage-mutations.txt` | PASS |
| 6 | 13 mutations of the new rules that compile: all caught | `docs/tasks/evidence/T055/qa/coverage-mutations.txt` | PASS |
| 7 | Every other new line tested, or documented as hardware-only | `docs/tasks/evidence/T055/qa/clock-set-name.txt` | FAIL (B1, B2) |
| 8 | Platform suites and linters, simulator contract included (scratch copy) | `docs/tasks/evidence/T055/qa/platform-*.txt` | PASS |

Not run: e2e and the production image build (nothing under `platform/` changed).

### Blockers
- **B1**: `firmware/garage.cpp:537` — the new `clock_set` name has no test. Expected: a host test fails when it changes. Found: with the
  string replaced by `"BROKEN"` the whole host suite still passes (`clock-set-name.txt`). Add a check of `name(Event::ClockSet)`.
- **B2**: `firmware/bootid.cpp:36-40` — the counter's real data flash read and write are left out of the host build, and nothing says so:
  the evidence lists only `SATSE.random` as board-only, and no T064 check reaches the fallback. Expected: documented as hardware-only
  in this task, with a bench check or the reason there is none.

### Observations
- The fallback id can repeat in two cases: the flash write fails (every such start gives `00000001`; it is only printed to serial), or
  the counter is damaged, for example by a power cut between erase and program (it starts again at 1, and the test asserts that).
  Both need the random generator to fail too, and the plan covers a repeated id, but "never repeats" is not strictly true.
- The core tests went into `clock_test.cpp`; `garage_test.cpp`, listed under Files and Step 4, was not touched. The coverage is equivalent.
- The README's "Layout" and "Tests" do not mention `clock`, `bootid` or `clock_test.cpp`; T058 modifies the README and could add them.
- 4 bytes of RAM are left: any static data added before T058 Step 2 breaks the link. The edits to T057 and T058 are consistent with it.

## QA — APPROVED (round 2)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1: with `clock_set` renamed, `clock_test.cpp:153` now fails | `docs/tasks/evidence/T055/qa/round2/bench-build-ram-mutation.txt` | PASS |
| 2 | B2: board-only parts documented here and in the README, bench check in T064 (check 4); the `-DBOOT_ID_COUNTER=1` build compiles | `docs/tasks/evidence/T055/qa/round2/bench-build-ram-mutation.txt` | PASS |
| 3 | Host tests, three runs | `docs/tasks/evidence/T055/qa/round2/test-x3.txt` | PASS |
| 4 | Board build links (127112 bytes), no warnings in `firmware/`, still 4 bytes of RAM before the heap | `docs/tasks/evidence/T055/qa/round2/build.txt`, `bench-build-ram-mutation.txt` | PASS |

Platform suites not repeated: since round 1 nothing changed in `platform/`, `http.cpp`, `api.cpp` or the README's API section.

### Observations
- The real random generator and data flash are still unproven on a board until T064, check 4.
- From round 1, still true: a fallback id can repeat if the flash write fails or the counter is damaged; 4 bytes of RAM are left until T058.

## Bench check (2026-12-24, after QA)
On `garage-33ad84`: random ids differ across a restart, the counter fallback gives 1 then 2 with the settings intact, every rule for
accepting a time behaves as in the host tests, and the committed build takes 45 s of continuous requests without a reset
(`evidence/T055/bench/`). The board now answers at 10.2.3.114. A power cut with the counter is left for T064.
