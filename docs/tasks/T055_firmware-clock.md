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
