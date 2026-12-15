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
