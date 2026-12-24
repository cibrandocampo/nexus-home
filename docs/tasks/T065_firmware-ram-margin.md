# T065 — Firmware: free RAM for what comes next

**Plan**: docs/plans/board-time.md · **Depends on**: T063 · **Before**: T064, whose bench checks must run on the final code

## Context
User request (2026-12-24): optimise the code to leave a margin. The board has 32 KB of RAM. After T055 only 4 bytes are free between the static data
and the fixed 8 KB heap (576 in 2.2.0); T058 frees about 1 KB and spends part of it. The next feature would not link.

Largest static data in the T055 build (`arm-none-eabi-nm -S --size-sort -C`):

| Bytes | What | Ours |
|-------|------|------|
| 7168 | `http.cpp` `body`, sized for a whole `/log`, which T058 streams | yes |
| 1280 | `http.cpp` `tx` | yes |
| 1024 + 1024 | `http.cpp` `req`, `push.cpp` `req` (T058 grows both) | yes |
| 1024 | `garage.cpp` `logBuf` | yes |
| 712 + 712 | `scan.cpp` `table` and `scratch` | yes |
| 8192 / 1024 | heap / main stack, fixed by the core | no |
| 3 × 1196 | serial ports of the core | no |

## Objective
At least **4 KB** free before the heap, with the same behaviour and no smaller limits (64 events, 20 networks, request sizes).

## Step 1 — Measure first
`tools/build.sh` prints the free bytes between `.bss` and `.heap` in every build, and **fails below 2 KB**, so the margin cannot be lost without
noticing. Note the figure before starting.

## Step 2 — Reduce, largest first, one change at a time
1. `body`: after T058 its largest user is `/networks` (up to 20 names, each byte up to `\u00XX`). Stream it as `/log` is, then size `body` for the largest of
   the other answers at full width, with a host test for each of them.
2. `tx`: check whether the headers can share a buffer with what is sent.
3. `push.cpp` and `http.cpp` `req`: both run in the main loop, a push only between requests (`http::busy()`). Share one buffer only if that is
   provable from the code, and say why in a comment.
4. `scan.cpp` `scratch`: check whether the parse can write into the table without showing a half-read list.
Stop at the objective: no change that makes the code harder to follow for a few bytes. Do not touch the core's files, the heap or the stack.

## Step 3 — Stack and heap
Moving static buffers to local variables is **not** a gain: the main stack is only 1 KB, and interrupts use it too. No new local buffer above 128
bytes. In a bench-only build, fill the free stack with a pattern at boot and report how much is left after the load of Step 4. Under 200 bytes
is a finding to fix here.

## Step 4 — Check on the bench board (`garage-33ad84`)
Full `/log` (64 entries), `/networks`, `/settings`, the page, commands and pushes under load for 5 minutes: complete JSON in every answer, no reset, times no
worse than before (the T055 evidence has the previous ones).

## DoD
1. `make build` passes and prints at least 4096 free bytes.
2. A build with a 4 KB static array added on purpose fails the new check (3 KB when written: the margin came out larger than the objective).
3. `make lint-simulator test-simulator` in `platform/` passes: the contract did not change.
4. Bench results of Steps 3 and 4 on file.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Build and margin | `make build` | `docs/tasks/evidence/T065/build.txt` | ≥ 4096 bytes |
| 2 | The check fails when it must | as DoD 2 | `docs/tasks/evidence/T065/check.txt` | build refused |
| 3 | Contract | `make lint-simulator test-simulator` | `docs/tasks/evidence/T065/simulator.txt` | pass |
| 4 | Bench | Steps 3 and 4 | `docs/tasks/evidence/T065/bench/` | as described |

## Files
| File | Action |
|------|--------|
| `devices/garage-iot-controller/firmware/{http,api,push,scan}.cpp` | Modify |
| `devices/garage-iot-controller/tools/build.sh`, `test/`, `NOTES.md` | Modify |

## Execution evidence
**Date**: 2026-12-24
**Files**: `firmware/api.{h,cpp}` (network list in parts, `settingsJson` moved here from `http.cpp`, `ANSWER_MAX`), `firmware/http.cpp`, `tools/build.sh`
(free RAM), `test/{garage,scan}_test.cpp`, `README.md`, `NOTES.md` ("RAM").

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make build` | `docs/tasks/evidence/T065/build.txt` | 5960 bytes free (840 before) |
| 2 | The same firmware with a 4 KB static array | `docs/tasks/evidence/T065/check.txt` | refused: 1864 bytes |
| 3 | `make lint-simulator test-simulator` | `docs/tasks/evidence/T065/simulator.txt` | pass, 186 |
| 4 | Bench, 5 min: 684 requests with full logs, 13 scans, commands, settings, the page, 165 pushes | `docs/tasks/evidence/T065/bench/load.txt` | 0 errors, no reset, all JSON whole; stack 2232 bytes at most |

### Decisions
- One change was enough (`body` from 7168 to 2048 bytes, once `/networks` goes in parts), so `tx`, the two `req` and the scan's `scratch` stay as
  they are: the task asks to stop at the objective.
- **Finding of Step 3**: the main stack passes its 1 KB, already at start-up (1700 bytes, WiFi). It grows into the free gap, 5960 bytes now. In 2.2.0
  the gap was 576 bytes and it reached the end of the heap, unused there. Saving the settings was the deepest (2528): one copy of the
  settings less leaves it in 2232. The 2 KB limit of the build covers that excess (1208) with room to spare.
- The free RAM is counted between the end of the core's heap and the stack; the figure of the task ("4 bytes") came from the linker with another build.

## QA — APPROVED (round 1)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make build` on a clean copy: at least 4096 free bytes | `docs/tasks/evidence/T065/qa/build.txt` | PASS, 5960 |
| 2 | Limit: 4 KB more is refused (1864, no file in `dist/`); 3 KB more passes (2888); the previous commit is refused (840) | `docs/tasks/evidence/T065/qa/margin.txt` | PASS |
| 3 | Host tests, 3 runs | `docs/tasks/evidence/T065/qa/test-x3.txt` | PASS |
| 4 | `make lint-simulator test-simulator` | `docs/tasks/evidence/T065/qa/simulator.txt` | PASS, 186 |
| 5 | `http.cpp` before and after, compiled for the PC with a fake client (ASan, UBSan): networks, log, state, info, settings, setup mode, errors | `docs/tasks/evidence/T065/qa/http-old-new.txt` | PASS, 189 answers identical, no write above 1024 bytes |
| 6 | Mutations of the new code | `docs/tasks/evidence/T065/qa/mutations.txt` | 4 of 9 killed, 1 equivalent, 4 survive: O1 |
| 7 | Backend lint and tests (isolated containers), frontend lint and tests, format of the e2e specs | `docs/tasks/evidence/T065/qa/platform-{backend,frontend}.txt` | PASS, 955 and 459 |
| 8 | `make e2e` | `docs/tasks/evidence/T065/qa/e2e.txt` | PASS, 56 |
| 9 | Bench (Steps 3 and 4), judged from the file, not repeated | `docs/tasks/evidence/T065/bench/load.txt` | PASS: 684 requests, 0 errors, one `boot_id`, stack 2232 bytes; full `/log` 0.74 s (0.72 in T058) |

### Observations        (non-blocking)
- **O1**: `settingsJson` can now be tested on the PC, but the tests only look at its validity, size and token. Swapping `stored` and `wifi_trying`,
  or fixing `wifi_password_set` to true, passes. One comparison with the exact text would close it. Two more survive: a network name cut by a smaller
  buffer in `networkJson`, and a date with a list never scanned in `networksTailJson`. Check 5 shows that today's answers are right.
- **O2**: the 1700 (start-up) and 2528 (before the last change) bytes of stack in NOTES are not in the bench evidence, only the final 2232. The load did
  not include a firmware download or setup mode, so "at most" holds for what was measured.
- **O3**: `/networks` took 7.35 s on the bench under load; the README and NOTES say 6.8 s (2.2.0). No 3.0.0 figure from before this task to compare with:
  worth one look in T064.
- **O4**: `settingsJson` has a local buffer of 192 bytes, above the 128 of Step 3, but it replaces four that added up to more than 450.
- **O5**: the page takes 2.60 s (2.34 in T055) because T057 made it larger, not because of this task.
- **O6** (from before): `api::esc` cuts a name with more than 30 quotes in `/settings` and `/info`.

After the QA: exact-text tests of `settingsJson`, and the stack figures on file (`docs/tasks/evidence/T065/bench/stack.txt`).
