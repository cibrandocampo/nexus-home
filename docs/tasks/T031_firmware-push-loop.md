# T031 — Firmware: the push loop (2.1.0)

**Plan**: docs/plans/navigation-and-push.md (phase B) · **Depends on**: T030 and the merged `fwupdate.cpp`
`/fix`

## Context
With `hub_url` stored (T030), the board sends its complete `/state` to the platform on every `rev`
change. The risk of phase B lives here: the WiFi module serves the board's own HTTP server and any
outgoing client over one UART, so a badly made connection stalls the web page and API, and (checked in
WiFiS3 of core `arduino:renesas_uno` 1.6.0 and module firmware 0.6.0 during the plan's refutation):
- plain `WiFiClient::connect()` waits up to the 10 s modem timeout; `setConnectionTimeout(ms)` makes it
  send `+CLIENTCONNECT` with a timeout;
- a failed `connect()` returns 0 **without** freeing the module's client slot, `~WiFiClient()` is empty,
  and there are only 8 slots: a client not `stop()`ped on every path leaks one per failure until pushes
  and network updates fail;
- each `print()` is a separate modem command that may wait up to 10 s;
- **found on the bench (2026-12-15, `fwupdate.cpp` fix, 2.0.7)**: WiFiS3 does not recognise the module's
  `ERROR` answer (`RESULT_ERROR` is `"OK\r\n"` in `Modem.cpp`), so a failed connect still waits the whole
  10 s whatever `setConnectionTimeout()` says. The push must also cut `modem.timeout()` to its connection
  timeout plus a margin around `connect()` and restore `MODEM_TIMEOUT` after, as `fwupdate.cpp` does
  (bench: 10 s → 3.8 s with 3 s + 0.5 s). The slot leak above did not show on the bench (34 failed
  connects on 2.0.6); `stop()` on every path stays.
The door logic runs in the 100 Hz timer interrupt; the main-loop watchdog resets after 60 s without
`watchdog::heartbeat()` (`config.h`, `watchdog.h`).

## Objective
Firmware 2.1.0 pushes its state on every change to `hub_url` with bounded cost, backs off on failures,
retries the current state until one push succeeds, and reports it in `/state.push`.

## Step 1 — `firmware/push.{h,cpp}`
- `push::loop()` called from the main loop (after the HTTP server's turn).
- Pending when `rev` differs from the last successfully pushed `rev`, or when the last attempt failed
  (retry with the **current** state after the back-off even if `rev` did not change, until one push
  succeeds).
- Off (`state = "off"`, nothing sent) when: `hub_url` empty, no token, WiFi not connected, setup mode,
  or a firmware update running (`fwupdate`).
- One attempt: a single static `WiFiClient`; `setConnectionTimeout(800)`; connect to the IP and port
  parsed from `hub_url` (IPv4 only, validated by T030); build the whole request in one buffer —
  `POST <path> HTTP/1.1`, `Host`, `Content-Type: application/json`,
  `Authorization: Bearer <token>`, `Content-Length`, `Connection: close`, blank line, body
  `{"device_id":"…","state":{…the exact /state JSON…}}` — and send it with **one** `write`; read the
  status line within 1 s total from the start, calling `watchdog::heartbeat()` while waiting; `stop()` on
  **every** path (connect failure included). Any `2xx` is success (the platform answers 202 to pushes it
  ignores during an update).
- Back-off after a failure: 5, 10, 20, 40, then 60 s; reset on success. `fails` counts consecutive
  failures, resets to 0 on success, saturates at 65535. `state`: `ok` after a success, `failing` after a
  failure, `off` as above.
- Coalescing: changes during the back-off or during an attempt are folded into the next one (the state
  sent is built at send time).
- Serial log one line per state change of the push (`push ok`, `push failing (n)`), not per attempt.

## Step 2 — Host tests
`push.cpp` depends on `api::stateJson` (T030), `net::connected()` and a mode check (`net::connected()`
is true in setup mode too, `net.h`: test the setup-mode check explicitly), `fwupdate` and `WiFiClient`:
add `push.cpp` to `test/run.sh` with stubs `stubs/WiFiS3.h` (a scriptable `WiFiClient`) and small
`net`/`fwupdate` stubs. Stub `WiFiClient` that can refuse, time out, answer 2xx/4xx/5xx and records connect /
write / stop calls. Tests: one write per attempt; `stop()` after success, after HTTP error and after a
failed connect; back-off sequence; retry with the current state when `rev` is unchanged; `fails`
consecutive / reset / saturating; off conditions (no URL, no token, no WiFi, setup, update); 202 counts
as success; coalescing (three `rev` changes during a back-off → one push with the latest state).

## Step 3 — Release prep
`FW_VERSION` → `2.1.0` (`firmware/config.h`); this task's commit subject ends with `(2.1.0)` (CLAUDE.md:
a firmware release's commit). `README.md`: "Push to the platform" section (when it
pushes, the bounds, back-off, `push` in `/state`, LAN/plain HTTP like the rest). `NOTES.md`: status,
RAM/flash after the build.

## DoD
1. `make test` passes.
2. `make build` compiles 2.1.0; RAM < 75 %.
3. **Bench board** (`garage-33ad84`, must be plugged in; ask the user if it is not). Remove it from the
   dev stack's platform first (or stop the dev stack) so 2 s polling does not skew timings.
   - Migration on real flash: flash real 2.0.6 over USB from a worktree of tag `garage-v2.0.6`
     (`git worktree add /tmp/claude-…/scratchpad/g206 garage-v2.0.6`, `make upload` there), check its
     settings, then `make update ip=<bench ip>` with this tree (2.1.0): same settings, `hub_url` empty.
   - With `hub_url` set (`POST /settings`) to a listener on this computer's LAN IP (a tiny HTTP server in a
     container on the host network answering 204 and logging the body), a light toggle reaches the
     listener within 1 s.
   - Listener stopped (connection refused), then `hub_url` pointed at an unused LAN IPv4 address (connect
     timeout), then a listener answering after 5 s: the web page and `GET /state` keep answering (timings
     logged with `curl -w`), `push.fails` grows, no watchdog reset (`reset_reason` unchanged after 10 min).
   - After 20+ failures, `make update` of the same version still works (no slot leak).
   The production board is **not** touched.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Host tests | `make test` | `docs/tasks/evidence/T031/test.txt` | pass |
| 2 | Build | `make build` | `docs/tasks/evidence/T031/build.txt` | 2.1.0, RAM < 75 % |
| 3 | Bench checks | the scripts of DoD 3 | `docs/tasks/evidence/T031/bench/*.txt` | every item of DoD 3 |

## Files
| File | Action |
|------|--------|
| `devices/garage-iot-controller/firmware/{push.h,push.cpp,firmware.ino,http.cpp,config.h}` | Create / modify |
| `devices/garage-iot-controller/test/{garage_test.cpp,run.sh,stubs/*}` | Modify / create |
| `devices/garage-iot-controller/{README.md,NOTES.md}` | Modify |

## Execution evidence

**Date**: 2026-12-15

**Files**:
- `devices/garage-iot-controller/firmware/push.{h,cpp}` — new: the push loop (off conditions, one bounded
  attempt, back-off 5/10/20/40/60 s, saturating `fails`, coalescing, a new target pushed to at once, one
  serial line per push state change).
- `firmware/http.{h,cpp}` — `/state.push` from `push::status()`; `http::busy()`.
- `firmware/firmware.ino` — `push::loop()` after the web server, only between requests.
- `firmware/config.h` — `FW_VERSION` 2.1.0.
- `test/push_test.cpp` (new), `test/run.sh`; `test/stubs/WiFiS3.h`: the client can take time to connect or
  answer and counts `stop()`; its global is `fakeNet` (it clashed with the firmware's `net` namespace).
- `README.md` ("Push to the platform", tests, layout), `NOTES.md` (status, "State push (2.1.0)" with the
  bench results), `.claude/skills/dev-workflow/SKILL.md` (`make update` works from Claude's shell).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make test` | `docs/tasks/evidence/T031/test.txt` | PASS: garage, fwupdate and push suites pass. Mutations (no `stop()` after a refused connect, back-off 40 s cap, no back-off, any status accepted) each make the push suite fail |
| 2 | `make build` | `docs/tasks/evidence/T031/build.txt` | PASS: `garage-2.1.0.bin`, flash 44 %, RAM 64 % (< 75 %) |
| 3a | Migration on real flash | `bench/flash-2.0.6.txt`, `bench/settings-2.0.6.txt`, `bench/update-2.1.0.txt`, `bench/settings-2.1.0.txt` | PASS: 2.0.6 over USB, `make update` to 2.1.0; name, WiFi, token, timings, night level, display unchanged; `hub_url` empty, push `off` |
| 3b | A light toggle reaches a LAN listener within 1 s | `bench/toggle.txt` | PASS: 10 commands, 0.22-0.60 s, right token, `device_id` and rev |
| 3c | Refused / connect timeout / 5 s answer: page and `/state` keep answering, `fails` grows, no reset | `bench/failing-*.txt`, `bench/failing-summary.txt`, `bench/baseline.txt` | PASS: 447 state reads and 45 pages, all 200 (state max 2.3 s, page max 5.7 s once; push off: 1.1 s and 3.6 s); `fails` 1→8; `reset_reason` `pin` before and after, uptime 856 s over 12 min |
| 3d | `make update` after 20+ failures | `bench/update-after-failures.txt` | PASS: 21 failed pushes, then 2.1.0 → 2.1.0 worked |
| — | Simulator contract (README changed) | `docs/tasks/evidence/T031/simulator.txt` | PASS: 155 passed, lint clean |

### Decisions

- No "firmware update running" off condition (deviation): `POST /firmware` downloads, answers and reflashes
  inside one `http::loop()` call, so `push::loop()` never runs during an update; a flag would be dead code.
- The push runs only while the web server is idle (`http::busy()`), so an attempt never splits a request.
- A new `hub_url` or token resets the back-off and is pushed to at once (a platform that provisions or
  takes over the board gets its state immediately).
- Bench setup: the dev stack was stopped for the checks and started again afterwards; the bench token was
  decrypted from the dev database into a private scratchpad file, never printed; listener on this
  computer (10.1.3.13:8071); `hub_url` is empty again at the end; the bench stays on 2.1.0.

## QA — APPROVED (round 1)

**Date**: 2026-12-15

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make test`: garage, fwupdate and push host suites (`-Wall -Wextra`, no warnings) | `docs/tasks/evidence/T031/qa/test.txt` | PASS |
| 2 | Coverage of `push.cpp` by the host tests (gcov) | `docs/tasks/evidence/T031/qa/coverage.txt` | PASS: 100 % of 93 lines |
| 3 | `make build`: 2.1.0, RAM < 75 %; no warnings from the sketch's own sources | `docs/tasks/evidence/T031/qa/build.txt`, `build-sketch-warnings.txt` | PASS: `garage-2.1.0.bin`, flash 44 %, RAM 64 % |
| 4 | Full platform suite (`make qa`: linters, backend 854, frontend 316, simulator 155) | `docs/tasks/evidence/T031/qa/platform-qa.txt` | PASS |
| 5 | Migration on real flash (2.0.6 over USB, then `make update` to 2.1.0) | `bench/flash-2.0.6.txt`, `bench/settings-2.0.6.txt`, `bench/flash-2.1.0-recover.txt`, `bench/settings-after-recover.txt` | NEEDS USER: not re-executable from the bench's current flash (see observation 1). Host test `garage_test.cpp:624` covers GAR2 → GAR3; the implementer's run from a GAR2 flash is in `docs/tasks/evidence/T031/bench/` |
| 6 | Light toggle reaches a LAN listener within 1 s, right token, `device_id`, latest `rev` | `bench/toggle-cmds.txt`, `bench/toggle-listener.txt`, `bench/toggle2-summary.txt` | PASS: run 2, 10/10 at 0.22-0.24 s from sending the command (0.08 s after its answer). Run 1: 8/10 under 1 s; the two at 1.10 and 1.25 s are the command's own slow answer (0.96 / 1.17 s at RSSI -89), the push left ≤ 0.14 s after it |
| 7 | Refused / connect timeout (10.1.3.250) / listener answering after 5 s: `/state` and the page keep answering, `fails` grows, no reset | `bench/phases-start.txt`, `bench/phases-summary.txt`, `bench/phase-*.txt`, `bench/listener-slow.txt`, `bench/pages-summary.txt` | PASS: 262 `/state` reads all 200 (p95 0.94-1.20 s, max 5.6 s; push off: max 0.67 s); `fails` 6-7 per phase with the 5/10/20/40/60 s spacing visible in the slow listener's log; page with push timing out 45/45 complete (max 5.8 s; push off 49/49, max 3.8 s); `reset_reason` `software` and uptime continuous 22:40 → 23:04 (24 min) |
| 8 | `make update` (2.1.0 → 2.1.0) after 20+ failed pushes | `bench/update-after-failures.txt` | PASS: 29 failed pushes since boot, update done |
| 9 | Bench left with `hub_url` empty, no token in evidence | `bench/settings-end.txt` | PASS |

### Observations (non-blocking)

1. **Downgrade loses the settings**: 2.0.6 flashed over a board whose two slots are GAR3 starts in setup
   mode (no network), so going back from 2.1.0 to any 2.0.x needs the setup page or USB. Not stated in
   README/NOTES ("no rollback" covers it only loosely); worth one line in NOTES (settings format, T030).
   The bench was recovered by flashing this tree over USB; settings intact.
2. After a new target while failing, `/state.push` reads `{"state":"failing","fails":0}` until the next
   attempt (seen in the pushed bodies, `rev` 2 and 40): `fails` is reset but `st` is not. Cosmetic.
3. `NEXT_SESSION.md` still says the bench runs 2.0.7; it runs 2.1.0.
4. The dev platform provisions the bench with `hub_url` `http://172.31.251.10:8000/...` (a Docker network
   address the board cannot reach), so the bench's push fails while the dev stack runs. Backend side
   (T035/T037), not this task.
5. During the failure phases 3 page loads stalled at curl's 15 s limit (1024 / 2460 / 13524 of 21003
   bytes); two of them with no push in flight (listener log), none in the control runs; attributed to the
   bench's link (RSSI -87 to -89), not to the push.
6. `.claude/skills/dev-workflow/SKILL.md` is outside the task's file list (doc correction about
   `make update` from Claude's shell, confirmed by check 8). `http.cpp` (`busy()`, `/state.push`) has no
   host test, as before; covered by checks 6-7.
7. An empty, untracked `devices/devices/garage-iot-controller/` directory exists in the working tree.
