# T039 — Firmware: the scan module and `GET /api/v1/networks` (2.2.0)

**Plan**: docs/plans/wifi-network-picker.md · **Depends on**: T038

## Context
The board lists the WiFi networks it can see, for the pickers of T040. The WiFiS3 library cannot be used
(plan, Decisions): `WiFi.scanNetworks()` keeps 10 access points before removing duplicates, and its
`modem.write()` reads the whole reply into a doubling `std::string` that can exhaust the ~10 KB heap (≈70
access points), and waits its full 10 s on the bare `OK` of an empty scan. So `scan.cpp` sends
`AT+WIFISCAN` and reads `Serial2` (the UART `ModemClass modem` wraps; `ModemClass` keeps no input buffer of its
own) itself, with a fixed 128-byte line buffer and no heap.

Read first: NOTES, "WiFi scan (probe, …)" (T038), and the fixtures in `test/fixtures/`. They give the reply
format, the not-connected scan time, the module's mode after a setup Restart, and the decision **"Scan again" in
setup mode: yes/no**. Below, "if Scan again" means "if that decision is yes". The mode command is
`AT+WIFIMODE` (`_MODE` in WiFiS3). Serial captures: the one-container command of T038 ("Serial capture").
Docker via `sg docker -c "…"`. Bench board `garage-33ad84` only.

## Objective
Firmware 2.2.0 answers `GET /api/v1/networks` with up to 20 distinct networks, strongest first: scanned at boot
in setup mode (and never again there unless Scan again), on demand with a 10 s cache in normal mode; bounded
time, no heap; host tests for the parser, reader, scan decision and JSON.

## Step 1 — `firmware/scan.{h,cpp}`
- `struct Net { char ssid[33]; int8_t rssi; bool secure; }`; `struct Table { Net nets[20]; uint8_t count;
  uint32_t at; bool valid; }` (static, ~0.7 KB).
- `void line(Table&, const char* line)`: one reply line. Split the **last four** ` | ` separators from the right
  (SSID = everything before them, so an SSID containing ` | ` stays whole). Reject: fewer than four separators,
  BSSID not 17 characters, empty SSID, SSID over 32 bytes, RSSI or channel not numeric. `secure =
  strcmp(sec, "open") != 0`. Same SSID already in the table: keep the better RSSI. Table full: replace the
  weakest only if the new one is stronger. Keep `nets` sorted by RSSI, strongest first.
- Byte source, so host tests feed a string: `struct Source { virtual int read() = 0; /* -1 = nothing yet */
  virtual void write(const char*) = 0; virtual void flushInput() = 0; virtual uint32_t ms() = 0; }`. On the board
  it wraps `Serial2` and `millis()` and calls `watchdog::heartbeat()` while waiting.
- `bool read(Source&, Table&)`: `flushInput()`, `write("AT+WIFISCAN\r\n")`, skip leading `\r\n`; then either
  `OK\r\n` (0 networks, success) or `+WIFISCAN: <len>|` (digits, `|`), then **exactly** `<len>` bytes split on
  `\r\n` into a 128-byte line buffer (a longer line is skipped up to its `\r\n`) calling `line()`, then `OK\r\n`.
  `+WIFISCAN: 0|OK` = 0 networks, success. `ERROR`, any other start, or 12 s since the command (`ms()`) →
  failure. It fills a local table and copies it into the given one only on success (failure keeps the old list).
  Stamps `at`, sets `valid`.
- `enum class Want { Cached, Scan }`; `Want decide(const Table&, uint32_t now, bool setupMode, bool scanParam,
  bool scanAgainBuilt)` — pure:
  - normal mode: `Scan` if `!valid` or `now - at >= 10000`; else `Cached` (`scanParam` ignored);
  - setup mode: `Scan` only if `scanAgainBuilt && scanParam && (!valid || now - at >= 10000)`; else `Cached`
    (a plain GET never scans with the setup network up).
- Board glue (not host-compiled, `#ifndef HOST_TEST`): `bool run(bool bootScan)` — `bootScan` → `AT+WIFIMODE=1`
  through `modem.write()` (as `readMac()` in `net.cpp`; it consumes its own `OK`); `read(serialSource, table)`;
  a setup-mode rescan (Scan again) is followed by `AT+WIFIMODE=2` through `modem.write()`. Logs
  `[scan] N networks in M ms` or `[scan] failed after M ms` in **both** modes.
  `const Table& get(uint32_t now, bool setupMode, bool scanParam)` — `decide()` then `run(false)` if `Scan`.
  `SCAN_AGAIN` is a **macro** in `config.h` (`#ifndef SCAN_AGAIN` / `#define SCAN_AGAIN 0` or `1` from T038's
  decision), not a `constexpr`: `web_setup.h` tests it with `#if` (T040), which cannot see variables.

## Step 2 — JSON and route
- In `api.cpp` (with the other JSON answers; reuse its `esc()`): `{"networks":[{"ssid":"…","rssi":-58,"secure":true},…],"age_s":N}`;
  `age_s = (millis() - at) / 1000`; `"networks":[],"age_s":null` when never scanned successfully. Written by a
  function `api::networksJson(out, n, table, now)` so it can be host-tested. Worst case 20 × 32 bytes escaped at
  ≤6× ≈ 4.7 KB: fits `body[7168]`.
- `http.cpp`: route `networks` **before** the `if (setup) {…}` block, like `settings && get`: GET only (other
  methods → 405 `method_not_allowed` "Use GET"); normal mode `authorized()` required (401 as `GET /settings`);
  setup mode no token. Query `scan=1` read in both modes and passed to `get()` (only setup mode with Scan again
  uses it).
- `net.cpp` `startSetupNetwork()`: `scan::run(true)` before `WiFi.beginAP()`.
- `test/api_smoke.sh`: add `GET /networks` without token (expects 401 when the board has a token) and with the
  token when one is given (expects 200 and a `"networks"` key, checked with `grep`), and `POST` (expects 405).

## Step 3 — Host tests `test/scan_test.cpp`
Add to `test/run.sh` like the other suites (`-DHOST_TEST -Istubs`, `scan.cpp` and `api.cpp` with what they need;
stub what `api.cpp` pulls in, as `push_test` does). Cases:
- the T038 fixtures parse to the expected networks (count, order, dedupe, `secure`);
- `line()`: fewer fields, BSSID 16/18 chars, empty SSID, 32-byte SSID kept, 33-byte rejected, SSID with ` | `
  inside, duplicates with different RSSI (best kept), 25 distinct networks (the 20 strongest kept, sorted),
  `open` vs `WPA2`;
- `read()`: bare `OK` → 0 networks, success; `+WIFISCAN: 0|OK` → 0 networks, success; stale `OK\r\n` and junk
  in the source before the command are flushed; an SSID containing `\r\nOK\r\n` inside the counted bytes does not
  end the reply early; `ERROR` → failure, old table kept; a 200-byte line skipped and the next parsed; more than
  20 networks → the whole `<len>` consumed (only `OK` left, then nothing); `<len>` larger than the bytes delivered
  → failure once the fake clock passes 12 s;
- `decide()`: normal mode Cached within 10 s, Scan after and when invalid; setup mode plain GET never Scan (valid
  or not); setup `scan=1` Scan only with `scanAgainBuilt` and outside 10 s;
- `networksJson()`: SSIDs with `"`, `\` and control characters escaped (the output parses as JSON: check with a
  tiny hand check of the escapes), 20 × 32-byte SSIDs of `"` fit the buffer, `age_s:null` when never scanned.

## Step 4 — Release and docs
- `firmware/config.h`: `FW_VERSION "2.2.0"`, `SCAN_AGAIN`. The task's commit subject ends with `(2.2.0)`.
- RAM and flash: `make build` hides the compiler's summary, so run in the image
  `arduino-cli compile --fqbn arduino:renesas_uno:unor4wifi firmware` and keep the lines
  `Sketch uses … (NN%)` and `Global variables use … (NN%)`.
- `README.md` API section: the endpoint (table row + a `### Networks` JSON example with fake names), 401/405, the
  setup-mode behaviour (boot list; `?scan=1` if Scan again), the blocking with the numbers **measured in DoD 3**
  (connected station): the board answers nothing during a scan; a board the platform polls (one not pushing to
  it) may count one or two failed polls, in the worst case show offline for a moment.
- `NOTES.md`: status line (2.2.0, flash/RAM %), connected-scan numbers.

## DoD
1. `make test` passes, with `scan_test` in its output.
2. `arduino-cli compile` (above) prints `Global variables use … (NN%)` with NN < 75.
3. Bench board on this build (`make upload`). Dev stack not polling it (stop the dev stack or remove the board
   there). Run from a container with curl, python3 and ping, e.g. the toolchain image if it has them, else
   `alpine:3.21` with `apk add curl iputils python3`, `--network host`; the board's token from the user's bench
   setup (ask with AskUserQuestion if not known; never print it in evidence).
   - `make smoke ip=<bench ip>` with `GARAGE_TOKEN` passes, including the new lines (401 / 200 / 405).
   - Scan timing: request, then requests 15 s apart: each answers with `age_s` 0–1 (a fresh scan); one request
     within 5 s of the previous answers in < 1 s with a larger `age_s`. Serial capture shows `[scan] N networks
     in M ms` for each fresh scan (M recorded = connected-station scan time).
   - Link: `ping -i 0.2` during three scans; losses recorded; `GET /state` right after each scan answers; the
     capture shows no `[net] connection lost`. (If it does: record it in NOTES and the README.)
   - Door timer during a scan: `POST /light/on?duration=30` (token), then a scan, then `GET /state`:
     `light.remaining_s` went down by about the elapsed time (the timer kept running); `POST /light/off`.
4. `FORCE_SETUP=1` build with a serial capture (T038 one-container command, 40 s): the log shows a `[scan]`
   line and then the setup network starting (`setup page at http://`). Then the release build back, `/info`
   says 2.2.0.
5. README: `grep -n "### Networks" README.md` and the blocking paragraph with numbers.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Host tests | `make test` | evidence/T039/test.log | exit 0, scan_test ran |
| 2 | RAM/flash | `arduino-cli compile` | evidence/T039/compile.log | RAM < 75 % |
| 3 | Smoke | `make smoke` | evidence/T039/smoke.log | 401/200/405 lines |
| 4 | Cache and timing | curls + serial | evidence/T039/cache.log | fresh scans at 15 s, cached within 5 s |
| 5 | Link and timer | ping, `/state`, light | evidence/T039/link.log | losses recorded, timer ran |
| 6 | Setup boot scan | FORCE_SETUP capture | evidence/T039/setup.log | scan line before setup page line |

## Files
| File | Action |
|------|--------|
| devices/garage-iot-controller/firmware/scan.h, scan.cpp | Create |
| devices/garage-iot-controller/firmware/api.cpp, api.h | Edit (networks JSON) |
| devices/garage-iot-controller/firmware/http.cpp | Edit (route) |
| devices/garage-iot-controller/firmware/net.cpp | Edit (boot scan) |
| devices/garage-iot-controller/firmware/config.h | Edit (2.2.0, `SCAN_AGAIN`) |
| devices/garage-iot-controller/test/scan_test.cpp, test/run.sh, test/stubs/* | Create / edit |
| devices/garage-iot-controller/test/api_smoke.sh | Edit |
| devices/garage-iot-controller/README.md, NOTES.md | Edit |

## Execution evidence
**Date**: 2026-12-18
**Files**:
- `firmware/scan.h`, `firmware/scan.cpp` — new: line parser, byte-count reader over a `Source`, `decide()`, board glue (`run`, `get`, `Uart` source with watchdog heartbeat, mode commands through `modem.write()`).
- `firmware/api.h/.cpp` — `networksJson()`.
- `firmware/http.cpp` — route `networks` before the setup block (GET only, token in normal mode, `scan=1`).
- `firmware/net.cpp` — boot scan before `WiFi.beginAP()`; **`WL_SCAN_COMPLETED` keeps an existing connection** (see Decisions); the lost-connection log names the status.
- `firmware/config.h` — `FW_VERSION "2.2.0"`, `SCAN_AGAIN 1` (macro).
- `test/scan_test.cpp`, `test/run.sh` — new suite; `test/api_smoke.sh` — 401 / 405 / 200 lines.
- `README.md` — table row, `### Networks` (behaviour, blocking numbers), tests, layout; `NOTES.md` — status, connected-scan numbers, the status-2 finding.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make test` | evidence/T039/test.log | PASS: exit 0, `scan: all tests passed`, no warnings |
| 2 | `arduino-cli compile` | evidence/T039/compile.log | PASS: flash 45 %, **RAM 69 %** (< 75) |
| 3 | `make smoke` on the bench board (final build) | evidence/T039/smoke.log | PASS: 401 without token, 405 on POST, 200 with token and a list |
| 4 | Cache and timing | evidence/T039/cache.log, serial.log | PASS: three requests 15 s apart `age_s` 0 in 6.80-6.86 s; 2 s and 4 s later `age_s` 2 and 4 in 0.18 / 0.10 s; `[scan] N networks in 6683-6701 ms` (connected station) |
| 5 | Link and timer | evidence/T039/link.log, serial.log | PASS: ping lost ~2.6 s per scan (13 of 280 per scan, 14.6 % in all), others up to 4 s late; `/state` after each scan 200 in 0.09-0.10 s; light 30 s → 24 after 7 s, 6 after 25 s; no `connection lost` (0 in serial.log) |
| 6 | Setup boot scan | evidence/T039/setup.log, release.log | PASS: `[scan] 5 networks in 6262 ms` before `[net] setup page at http://192.168.4.1`; release build back, `/info` 2.2.0 |
| 7 | README | `grep -n "### Networks" README.md` → 258 | PASS, blocking paragraph with the measured numbers |

### Decisions
- **Bug found on the bench and fixed in this task**: the first 2.2.0 build dropped the connection after every
  scan (`[net] connection lost`, ~3 s reconnection; evidence/T039/diag.log shows `status 2`). The module reports
  `WL_SCAN_COMPLETED` after a scan until the next connection event while the link stays up. `stationLoop` now
  treats status 2 as connected only when it was already connected (`up`), and still requires an IP. A real loss
  sets a disconnected status, so it is still detected. The cache's slow second answer (3 s) was this reconnection.
- `scratch` table for the reply being read is static (not on the stack): two tables ≈ 1.4 KB, RAM 64 → 69 %.
- The `scan=1` query is matched as a whole parameter (`scan=1`, `scan=1&…`, `…&scan=1`).
- The smoke test never prints SSIDs (count and `age_s` only): the evidence stays free of neighbours' names.
- The JSON escapes control characters as `\u00XX` (existing `esc()`); bytes ≥ 0x80 pass through as UTF-8.

## QA — RETURNED (round 1)

**Date**: 2026-12-18

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make test` three times in a row, `scan_test` in the output | `docs/tasks/evidence/T039/qa/test.txt` | PASS |
| 2 | `scan_test` under ASan + UBSan | `docs/tasks/evidence/T039/qa/sanitize.txt` | PASS |
| 3 | Line coverage of the new code (gcov on `scan.cpp`, `api.cpp`) | `docs/tasks/evidence/T039/qa/coverage.txt` | **FAIL** (B1) |
| 4 | `arduino-cli compile --warnings all`: no warning in `firmware/`; flash 45 %, RAM 69 % (< 75) | `docs/tasks/evidence/T039/qa/compile.txt` | PASS |
| 5 | `make build` (`tools/build.sh`) → `dist/garage-2.2.0.bin` | `docs/tasks/evidence/T039/qa/build.txt` | PASS |
| 6 | Platform `make qa` (lint, backend 854, frontend 316, simulator 158 incl. contract against the README/`http.cpp`) | `docs/tasks/evidence/T039/qa/platform_qa.txt` | PASS |
| 7 | Bench board flashed from the working tree; `make smoke` with token: 401 / 405 / 200 with a list | `docs/tasks/evidence/T039/qa/smoke.txt` | PASS |
| 8 | Cache and timing: fresh scans 15 s apart `age_s` 0 in 6.80-6.86 s; 1-4 s later `age_s` 1-4 in 0.30-0.44 s; `scan=1` ignored in normal mode; list sorted and unique; bad token 401, PUT/DELETE 405 | `docs/tasks/evidence/T039/qa/bench.txt` | PASS |
| 9 | Serial: `[scan] N networks in 6683-6690 ms` for each of 8 fresh scans, no `connection lost` | `docs/tasks/evidence/T039/qa/serial.txt` | PASS |
| 10 | Link: ping -i 0.2 over three scans, 39/300 lost (≈2.6 s per scan), max RTT 3.96 s; `/state` after each scan 200 in 0.09 s | `docs/tasks/evidence/T039/qa/bench.txt` | PASS |
| 11 | Timer: light on 30 s, a scan, `remaining_s` 24 after 7 s | `docs/tasks/evidence/T039/qa/bench.txt` | PASS |
| 12 | `FORCE_SETUP=1` boot: `[scan] 5 networks in 6263 ms` before `setup page at http://192.168.4.1` | `docs/tasks/evidence/T039/qa/setup.txt` | PASS |
| 13 | Release build back on the bench board: `/info` 2.2.0, mode normal | `docs/tasks/evidence/T039/qa/release.txt` | PASS |
| 14 | README `### Networks` (line 258) and the blocking paragraph; no real SSID/BSSID in the changed files | `grep` in this review | PASS |

### Blockers
- **B1**: new parser/JSON lines without a test (coverage.txt).
  - `firmware/scan.cpp:147-150`: the last line inside `<len>` without a final `\r\n` (`if (n && !skipping) { buf[n] = 0; line(scratch, buf); }`) never runs (`#####` on 148-149). Expected: a `read()` case whose counted bytes end without `\r\n` (e.g. `"+WIFISCAN: <len>|home | 02:00:00:00:00:01 | -60 | 6 | WPA2OK\r\n"`) parses that network, and one whose last unterminated line is over 127 bytes is skipped.
  - `firmware/api.cpp:69` and `:72`: the truncation branches of `networksJson()` (`k >= n`) are never taken (`3*`). Expected: a call with a small buffer (e.g. 40 bytes and two networks) returns `n - 1` and leaves a NUL-terminated string within the buffer.

### Observations
- `http.cpp:396`: `strstr(query, "&scan=1")` also matches `&scan=10` / `&scan=1x`; harmless (setup mode only, rate-limited by the 10 s cache), and the query matching is not host-tested.
- `net.cpp` treats `WL_SCAN_COMPLETED` as connected while `up`; that a real drop after a scan moves the status off 2 is an assumption from the module's code, not observed on the bench (the AP was never dropped after a scan). Worth a check in T041 (switch the AP off after a scan, expect `[net] connection lost, status N`).
- The worst-case JSON test uses `"` (2× expansion), as the task asks; control characters (6×) would give ~4.6 KB, still under `body[7168]`.

## Fixes after QA round 1 (2026-12-18)
- **B1**: `scan_test.cpp` now covers the last line inside `<len>` without its `\r\n` (parsed) and the same line over
  the 128-byte buffer (skipped), and `networksJson()` cut by a small buffer (40 and 16 bytes: entries do not fit;
  64 bytes: the entry fits, the closing part does not): returns `n - 1`, NUL inside the buffer. gcov of
  `scan_test` (toolchain image, `--coverage`): no unexecuted line in `scan.cpp` nor in `networksJson()`.
- Observation `&scan=10`: the query is parsed by `scan::scanAsked()` (whole parameter `scan=1` only), host-tested
  (`scan=10`, `xscan=1`, `scan=0`, `scan`, positions in the query); `http.cpp` calls it.
- Observation "a real drop after a scan": taken into T041's bench checks (AP off right after a scan).
- Re-run: `make test` exit 0 (evidence/T039/test.log), also with ASan/UBSan; bench board on the new build,
  `make smoke` 401 / 405 / 200 (evidence/T039/smoke.log).

## QA — APPROVED (round 2)

**Date**: 2026-12-18

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1: gcov of `scan_test` (`--coverage`): no `#####` line in `scan.cpp`; `networksJson()` lines all executed, the cut return (`api.cpp:69`) taken twice (40 / 16 bytes) and `:72` reached with the closing part cut (64 bytes) | `docs/tasks/evidence/T039/qa/coverage-r2.txt` | PASS |
| 2 | `scan_test` under ASan + UBSan (`-fno-sanitize-recover=all`) | `docs/tasks/evidence/T039/qa/coverage-r2.txt` | PASS |
| 3 | `make test` three times in a row, `scan: all tests passed` each time | `docs/tasks/evidence/T039/qa/test-r2.txt` | PASS |
| 4 | `arduino-cli compile --warnings all`: no warning in `firmware/`; flash 45 %, RAM 69 % | `docs/tasks/evidence/T039/qa/compile-r2.txt` | PASS |
| 5 | `make build` → `dist/garage-2.2.0.bin` | `docs/tasks/evidence/T039/qa/build-r2.txt` | PASS |
| 6 | Platform `make qa`: lint, backend 854 (99 %), frontend 316, simulator 158 (contract included) | `docs/tasks/evidence/T039/qa/platform_qa-r2.txt` | PASS |
| 7 | Bench board flashed from the working tree (release build), `/info` 2.2.0, mode normal | `docs/tasks/evidence/T039/qa/upload-r2.txt` | PASS |
| 8 | `make smoke` with token: 401 without token, 405 on POST, 200 with a list | `docs/tasks/evidence/T039/qa/smoke-r2.txt` | PASS |
| 9 | Cache: fresh scans `age_s` 0 in 6.85-6.97 s; 2 s later `age_s` 2 in 0.16 s; `?scan=10` cached (`age_s` 3, 0.47 s); lists sorted and unique; `/state` 200 in 0.09 s after the scans | `docs/tasks/evidence/T039/qa/bench-r2.txt` | PASS |
| 10 | Serial: `[scan] N networks in 6688-6693 ms` for each of the 3 fresh scans, 0 `connection lost` | `docs/tasks/evidence/T039/qa/serial-r2.txt` | PASS |
| 11 | `scanAsked()` in `http.cpp`: whole-parameter match, host-tested (`scan=10`, `xscan=1`, `scan=0`, `scan`, null, positions) | `test/scan_test.cpp:320-331`, test-r2.txt | PASS |

Round-1 items 8-13 (link, timer, `FORCE_SETUP` boot scan) were not re-run: the fixes do not touch the reader's
timing, `net.cpp` or the boot path; the new reader branch only runs for a reply whose last line lacks `\r\n`.

### Observations
- In setup mode `?scan=1` reaching `scanAsked()` through `http.cpp` was not exercised on the board (the setup
  network is not reachable from this host); the glue is one call, and T041's bench checks cover "Scan again".
- `NOTES.md` now says the production board runs 2.1.0 since 2026-12-18: a status fact outside this task's scope;
  keep it only if it is true.
- A last unterminated line ending in a lone `\r` would keep the `\r` in the security field (`secure` stays true,
  which is right for anything but `open`); the module always ends lines with `\r\n`, so not reachable in practice.
