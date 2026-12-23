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
2. A build with a 3 KB static array added on purpose fails the new check.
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
