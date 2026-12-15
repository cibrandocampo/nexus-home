# T030 — Firmware: `hub_url` setting (GAR3), `/info.push`, `wifi.ssid` and `push` in `/state`

**Plan**: docs/plans/navigation-and-push.md (phase B) · **Depends on**: none (phase B branch
`feat/navigation-and-push-b`, created from `main` after phase A's PR is merged)

## Context
Phase B makes the garage board push its state to the platform on every change; the platform keeps a
60 s heartbeat. This task adds the board's contract for it — a stored push URL, a capability flag, the
network name and the push status — without the push loop itself (T031). Read the `firmware-patterns`
skill, `devices/garage-iot-controller/README.md` (API, Stored settings) and `NOTES.md` before starting.
Prerequisite: the separate `/fix` for `fwupdate.cpp` (failed `connect()` leaks a module client slot and
is unbounded) is **merged** before T031 starts; Claude opens it with `/fix` right after phase A's PR,
and it does not bump `FW_VERSION` (the fix ships inside 2.1.0, T031). This series does not do it.

Host tests: `test/run.sh` compiles only `garage.cpp`, `watchdog.cpp` and `settings.cpp` with
`stubs/Arduino.h`; the JSON builders and the settings "changed" comparison live in `http.cpp`, which
needs WiFiS3, `net::` and `display::`. Extract them into a host-compiled unit (`firmware/api.{h,cpp}`:
`stateJson`, `infoJson`, `settingsDiff`) called by `http.cpp`, and add it to `run.sh`. The simulator's
contract test (`platform/simulator/tests/test_contract.py`) reads `http.cpp` only and looks up
`size_t stateJson(`, `void respondInfo()`, `size_t settingsJson(`, the entity ids and `respondError(`:
point it at **both** `http.cpp` and `api.cpp` (search the concatenation; keep the function names it
looks up, or update them to the moved ones) in this task, so the move itself keeps it working.

Run T032 right after this task: until the simulator follows, the simulator's contract test is red (one
commit, accepted).

## Objective
The board stores and serves `hub_url`, announces `push: true` in `/info`, and reports `wifi.ssid` and
`push` in `/state`, with settings saved by 2.0.0–2.0.6 still read after the update.

## Step 1 — Settings format GAR3 (`firmware/settings.{h,cpp}`)
- `Data` gets `char hubUrl[96]` (empty = push off). New `MAGIC = 0x47415233` ("GAR3"); keep the GAR2
  record layout as `RecordV2` (and the existing GAR1 one) and read, in `begin()`: GAR3, else GAR2 (2.0.3–
  2.0.6) with `hubUrl` empty, else GAR1 (2.0.0–2.0.2) as today. The next save writes GAR3. The
  `static_assert` on the block size stays (record ~312 bytes ≤ 1024).
- Validation in `save()` (and the HTTP layer): empty, or `http://` + IPv4 dotted quad (each octet
  0–255) + optional `:port` (1–65535) + a path starting with `/`; printable ASCII, no spaces, no CR/LF;
  ≤ 95 characters. Anything else → 400 `invalid_hub_url`.

## Step 2 — HTTP (`firmware/http.cpp`)
- `POST /settings` accepts `hub_url` (string). `handleSettings` compares every field to decide whether
  anything changed and needs a save: add `hub_url` to that comparison, or a POST with only `hub_url`
  answers `ok` and saves nothing.
- `GET /settings` returns `hub_url`.
- `GET /info` adds `"push": true`.
- `GET /state`: `wifi` gets `"ssid": "<current network>"` (JSON-escaped like the other strings); a new
  top-level `"push": {"state": "off", "fails": 0}` — `state` is `off` here (T031 drives `ok`/`failing`);
  `fails` is a consecutive-failure counter, reset to 0 on success, saturating (never wrapping). Neither
  field bumps `rev` (like `light_level` and `wifi.rssi`).
- Setup mode (`/setup`, access point): `hub_url` is not asked for on the setup page; it stays as stored.

## Step 3 — Host tests (`test/garage_test.cpp`)
- Migration: a flash holding a GAR2 record (write it with a `testSaveV2` helper like the existing
  `testSaveV1`) and a GAR1 record are both read with every field and `hubUrl` empty; after a save, GAR3.
- `hub_url` validation: valid (`http://10.1.1.20:8000/api/devices/push/0123456789abcdef`), and invalid
  hostname, `https://`, port 0 / 70000, octet 256, space, CR, LF, 96 characters.
- A settings POST that only changes `hub_url` saves.
- `/state` and `/info` JSON shapes (the fields above, valid JSON, `ssid` escaped).
- `rev` unchanged when only RSSI or push status change.

## Step 4 — Docs
`README.md`: Stored settings (`hub_url`), API tables (`/settings`, `/info.push`, `/state.wifi.ssid`,
`/state.push`), a short "Push to the platform" section stub (the loop arrives in T031). `NOTES.md`:
status line. Do **not** bump `FW_VERSION` here (T031 releases 2.1.0).

## DoD
1. `make test` in `devices/garage-iot-controller` passes (host tests).
2. `make build` compiles for the board (flash and RAM usage printed; RAM stays below 75 %).
3. `platform/` `make test-simulator`: the contract test still finds every function after the move, and
   fails **only** on the new fields (`hub_url`, `push`, `wifi.ssid`) until T032 updates the simulator —
   record the output (it proves the contract test sees them).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Host tests | `make test` | `docs/tasks/evidence/T030/test.txt` | pass |
| 2 | Build | `make build` | `docs/tasks/evidence/T030/build.txt` | compiles, RAM < 75 % |
| 3 | Contract sees the change | `make test-simulator` | `docs/tasks/evidence/T030/contract.txt` | only the new fields fail |

## Files
| File | Action |
|------|--------|
| `devices/garage-iot-controller/firmware/{settings.h,settings.cpp,http.cpp}` | Modify |
| `devices/garage-iot-controller/firmware/api.{h,cpp}` | Create (extracted JSON builders and settings diff) |
| `devices/garage-iot-controller/test/{garage_test.cpp,run.sh}` (and stubs if needed) | Modify |
| `devices/garage-iot-controller/{README.md,NOTES.md}` | Modify |
| `platform/simulator/tests/test_contract.py` | Modify (read `http.cpp` and `api.cpp`) |

## Execution evidence

**Date**: 2026-12-15

**Files**:
- `devices/garage-iot-controller/firmware/settings.{h,cpp}` — `hubUrl[96]`, format `GAR3`; `GAR2` kept as
  `RecordV2` and read before `GAR1`; `validHubUrl()` and `invalid_hub_url`; `testSaveV2`; records written
  and read back by one helper.
- `devices/garage-iot-controller/firmware/api.{h,cpp}` — new, host-compiled: `esc`, `stateJson` (with
  `wifi.ssid` and `push`), `infoJson` (with `push: true`), `settingsDiff` (now includes `hub_url`).
- `devices/garage-iot-controller/firmware/http.cpp` — calls `api::`; `currentState()` gathers the live values
  (push fixed at `off`/0 until T031); `hub_url` read from `POST /settings` and returned by `GET /settings`.
- `devices/garage-iot-controller/firmware/net.{h,cpp}` — `net::ssid()`: the network joined (the trial one
  during a switch), empty when offline.
- `devices/garage-iot-controller/test/{garage_test.cpp,run.sh}` — `api.cpp` compiled; GAR2/GAR1 migration,
  `hub_url` validation, `settingsDiff`, `/state` and `/info` JSON (strict JSON checker in the test).
- `devices/garage-iot-controller/{README.md,NOTES.md}` — Stored settings, API table, State example and
  fields, `/info.push`, "Push to the platform" stub, status line.
- `platform/simulator/tests/test_contract.py` — reads `http.cpp` + `api.cpp`; `size_t infoJson(` instead of
  `void respondInfo()`.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Host tests | `docs/tasks/evidence/T030/test.txt` | PASS (`all tests passed`, `fwupdate` not on this branch yet) |
| 2 | Build | `docs/tasks/evidence/T030/build.txt` | PASS: 115100 bytes (43 % flash), 20144 bytes (61 % RAM) |
| 3 | Contract sees the change | `docs/tasks/evidence/T030/contract.txt` | 3 failed / 113 passed: `wifi.ssid` and `push` in `/state` (README and `api.cpp`), `push` in `/info`; `hub_url` is written by `settingsJson` (grep in the same file) but its assertion comes after `/info`'s in that test |

### Decisions

- The state wrapper in `http.cpp` is `currentState()`, not `stateJson()`: the contract test looks up
  `size_t stateJson(` in `http.cpp` + `api.cpp`, and must find the builder.
- `settingsDiff` compares every stored field (network included); `handleSettings` passes the old network in
  both, so its behaviour is unchanged.
- `wifi.ssid` comes from `net::ssid()` (the stored network, or the one on trial during a switch), empty when
  offline; `/state` is not served in setup mode.
- Deviation from the series: the `fwupdate.cpp` `/fix` did bump `FW_VERSION` (2.0.7, PR #42) so production can
  take it before 2.1.0; GAR2 is documented as 2.0.3–2.0.7.

## QA — RETURNED (round 1)

**Date**: 2026-12-15

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Firmware host tests (`make test`) | `docs/tasks/evidence/T030/qa/test.txt` | PASS (`all tests passed`, no compiler warnings) |
| 2 | Firmware build (`make build`) | `docs/tasks/evidence/T030/qa/build.txt` | PASS (`dist/garage-2.0.6.bin`, 115108 bytes) |
| 3 | Build size and warnings (`arduino-cli compile --warnings all`) | `docs/tasks/evidence/T030/qa/compile-size.txt` | PASS: 115100 bytes (43 % flash), 20144 bytes (61 % RAM < 75 %); every warning is in the Renesas core, none in `firmware/` |
| 4 | Contract test (`make test-simulator`) | `docs/tasks/evidence/T030/qa/contract.txt` | PASS for DoD 3: 3 failed / 113 passed, the failures are only `wifi.ssid` + `push` in `/state` (2 tests) and `push` in `/info` |
| 5 | Contract sees every moved function and the new keys | `docs/tasks/evidence/T030/qa/contract-keys.txt` | PASS: `size_t infoJson(`, `size_t stateJson(`, `size_t settingsJson(` found once each in `http.cpp` + `api.cpp`; keys include `push`, `ssid`, `fails`, `hub_url` |
| 6 | Simulator lint (`make lint-simulator`) | `docs/tasks/evidence/T030/qa/lint-simulator.txt` | **FAIL**: E501 in `tests/test_contract.py:5` |
| 7 | Remaining platform suites, review | — | Not run (phase 6 failed) |

### Blockers
- **B1**: `platform/simulator/tests/test_contract.py:5` — the edited module docstring line is 102
  characters; ruff's limit is 100 (`E501 Line too long (102 > 100)`), so `make lint-simulator` (and the
  platform CI lint job) is red. Rewrap the line. Evidence: `docs/tasks/evidence/T030/qa/lint-simulator.txt`.

### Observations (non-blocking, from a first read of the diff; the full review runs next round)
- `handleSetup` also goes through `applyFields`, so `POST /setup` accepts `hub_url` although the setup
  page does not ask for it. Harmless (validated the same way), but the README says "Not on the setup page";
  decide whether setup should ignore it or document that the API accepts it.
- Comments and README say GAR2 covers 2.0.3–2.0.7 while this branch is on 2.0.6 and PR #42 (2.0.7) is
  still open; correct once #42 merges, stale if it does not.
- `stateJson`'s escaped `ssid` buffer (`2 * 33`) can truncate a 32-character SSID made mostly of `"`/`\`
  or control characters (same limit as `name` in `/info`); the output stays valid JSON.

### QA round 1 blockers — fixed

- B1: `test_contract.py` docstring wrapped under 100 columns; `make lint-simulator` passes
  (`docs/tasks/evidence/T030/lint-simulator.txt`).
- Observation (setup): the README now says `POST /setup` accepts `hub_url` like `/settings` (the setup page
  does not show it).

## QA — APPROVED (round 2)

**Date**: 2026-12-15

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Round 1 B1: platform lint, simulator included (`make lint`) | `docs/tasks/evidence/T030/qa/r2/lint-platform.txt` | PASS: ruff clean (simulator 12 files), backend ruff, frontend eslint + prettier, e2e prettier |
| 2 | Firmware host tests (`make test`, `-Wall -Wextra`, `api.cpp` compiled) | `docs/tasks/evidence/T030/qa/r2/test.txt` | PASS (`all tests passed`, no warnings) |
| 3 | Firmware build (`make build`) | `docs/tasks/evidence/T030/qa/r2/build.txt` | PASS (`dist/garage-2.0.6.bin`, 115108 bytes; `FW_VERSION` not bumped) |
| 4 | Size and warnings (`arduino-cli compile --warnings all`) | `docs/tasks/evidence/T030/qa/r2/compile-size.txt` | PASS: 115100 bytes (43 % flash), 20144 bytes (61 % RAM < 75 %); no warning in `firmware/` |
| 5 | DoD 3: contract test (`make test-simulator`) | `docs/tasks/evidence/T030/qa/r2/contract.txt` | PASS: 3 failed / 113 passed; the failures are only `wifi.ssid` + `push` in `/state` (README example, command answer) and `push` in `/info` (`size_t infoJson(` found in `api.cpp`) |
| 6 | Backend suite with coverage (`make coverage-backend`) | `docs/tasks/evidence/T030/qa/r2/backend.txt` | PASS: 747 passed, 99 % |
| 7 | Frontend suite (`make test-frontend`) | `docs/tasks/evidence/T030/qa/r2/frontend.txt` | PASS: 24 files, 291 tests |
| 8 | Review: scope, patterns, boundary validation, tests, docs | this section | PASS |

e2e not run: no platform UI change. No board was flashed or contacted.

### Review notes
- `hub_url` is bounded at the HTTP boundary (`json::str` refuses an over-long value, control characters and
  non-ASCII `\u` escapes) and validated again in `settings::validate()`, so `save()` cannot store an invalid URL;
  bytes ≥ 0x80 are refused by the signed-char check in `validHubUrl`.
- Migration GAR3 → GAR2 → GAR1 in `begin()` with per-format CRC; tests cover GAR2 and GAR1 reads, the GAR3
  write to the other block, and the fallback to GAR2 when the new copy is corrupt.
- `settingsDiff` includes `hub_url` and keeps the field-by-field comparison (tested with a byte after a string's
  end). The "only `hub_url` saves" item is proved at `settingsDiff` level: `handleSettings` is not host-compiled,
  and its call to `settingsDiff` is a one-line read.
- Round 1 setup observation answered: README documents that `POST /setup` accepts `hub_url`.

### Observations (non-blocking)
- `settings.cpp` `number()`: the comment says "1-3 decimal digits" but it also reads the 5-digit port; leading
  zeros (`http://010.1.1.20/`) are accepted. Harmless for an address the platform writes.
- GAR2 documented as 2.0.3–2.0.7 while PR #42 (2.0.7) is still open: correct if #42 does not merge before 2.1.0.
- Carried from round 1: the escaped `ssid` buffer can truncate a 32-character SSID made mostly of characters
  that need escaping; the output stays valid JSON.
