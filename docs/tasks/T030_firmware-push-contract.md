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
