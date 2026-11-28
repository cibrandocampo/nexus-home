# T019 — Simulator: firmware updates

**Plan**: docs/plans/platform-middleware.md (phase 3) · **Depends on**: none

## Context
The simulator answers `POST /firmware` with 501 `not_simulated`. The platform's update flow (T020)
and its end-to-end tests need a board that downloads, checks and "flashes" a file like the real one.

## Objective
The simulator implements `/firmware` as `firmware/fwupdate.cpp` and the garage README describe it.

## Step 1 — Behaviour
`POST /firmware {"url"}` (token): `door_busy` 409 while the door moves; the URL is tried with a HEAD (5 s,
`server_unreachable` 502 when nothing answers, `file_not_found` 502 on a 404); the file is downloaded
(`download_timeout` / `download_failed`), its header checked (magic and CRC as T017's `check_ota`:
`verify_failed`); then the answer `{"result":"flashing","from":"<version>"}`, silence for
`SIM_FLASH_S` (default 20, real seconds), and a restart with `reset_reason` `pin` and the new version.
The version is the file name's (`garage-<version>.ota`): the simulator cannot read the compiled one
(documented). Hooks: `/sim/firmware_fail` makes the next update fail with a given code.

## Step 2 — Contract
The contract test exempts nothing firmware-related any more: every error in the README table is
produced. README of the simulator updated.

## DoD
1. `make lint-simulator test-simulator` pass (coverage at its current level).
2. Dev stack: an update of `sim-garage-a` from a file served in the dev network ends with the new
   version and `reset_reason: pin`.

## Files
| File | Action |
|------|--------|
| `platform/simulator/sim/{device,app,firmware}.py`, `tests/test_firmware.py`, `tests/test_contract.py`, `README.md` | Create / modify |

## Implementation notes

- `sim/firmware.py`: `check_url` (http.cpp: plain `http://`, no space, comma or quote, ≤ 159
  characters: `invalid_url`), `fetch` (HEAD 5 s → `server_unreachable` / `file_not_found`; GET 120 s →
  `download_timeout` / `download_failed`; redirects not followed, no environment proxy), `verify`
  (length, CRC-32, magic: `verify_failed`), `version_in` (the version from `garage-<version>.ota`).
  The HTTP client takes a test transport like the platform's.
- `Device.firmware_url` (the token is checked by the router; `door_busy` while the door moves),
  `firmware_failed` (logs `firmware_update_failed`, source `api`, as the firmware does),
  `start_flash` (answer `{"result":"flashing","from":<version>}`, silent `SIM_FLASH_S`, restart with
  the new version and `reset_reason` `pin`). Hook `/sim/firmware_fail {"code"}`.
- Contract: no exemptions left; the error table's `server_unreachable` and `file_not_found` are
  produced with their 502. The garage README's event list was missing `firmware_update_failed` (the
  firmware logs it since 2.0.4): added, and the contract test checks it is documented.
- Tests: 109 (12 new for firmware: an update to the end, the silent flash, a file without a version,
  ten download errors, six refused URLs, door busy, token, the fail hook); coverage 99 %.
- DoD 2: dev stack, a fixture `.ota` served as `garage-2.0.9.ota` from a temporary container on the
  compose network: `sim-garage-a` 2.0.6 → 2.0.9, `reset_reason` `pin`; a missing file → 502
  `file_not_found` (`dev-update.txt`). The simulators were rebuilt; they start again at 2.0.6.

## QA — RETURNED (round 1)

**Date**: 2026-11-28

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-simulator` | `docs/tasks/evidence/T019/qa/lint.txt` | PASS |
| 2 | `make test-simulator` (109 passed, contract included, coverage 99 %) | `docs/tasks/evidence/T019/qa/test.txt` | PASS |
| 3 | Full platform suites `make test`: backend 628 passed, 100 %; simulator PASS | `docs/tasks/evidence/T019/qa/full-test.txt` | PASS |
| 4 | Full platform suites: frontend (`make test-frontend`, `vitest run`): 1 failed / 207, three runs | `docs/tasks/evidence/T019/qa/test-frontend.txt`, `test-frontend-3.txt`, `test-frontend-4.txt` | FAIL |
| 5 | Firmware host tests (`make test` in the device folder) | `docs/tasks/evidence/T019/qa/firmware-host-tests.txt` | PASS |
| 6 | DoD 2: dev stack, `sim-garage-a` updated from a file served in `nexus-dev_default`: 2.0.9 → 2.1.0, `reset_reason` `pin`, silent while flashing, back after 20 s; `file_not_found`, `verify_failed`, `server_unreachable` (502) and `invalid_url` (400) on the real network | `docs/tasks/evidence/T019/qa/dev-update-2.txt` (`dev-update.txt`: first run, already at 2.0.9) | PASS |
| 7 | Faithful to `http.cpp` handleFirmware / `fwupdate.cpp` (order of checks, codes, answer) | review | FAIL (B1) |

### Blockers
- **B1**: `platform/simulator/sim/firmware.py:19` — `DOWNLOAD_TIMEOUT_S = 60  # the board's DOWNLOAD_MAX_MS`,
  but `devices/garage-iot-controller/firmware/fwupdate.cpp:10` has `DOWNLOAD_MAX_MS = 120000` (120 s, unchanged
  since 2.0.4). The simulator gives up (`download_timeout`) after half the board's time, and the comment
  states a wrong fact about the board; the task's implementation notes repeat "GET 60 s". T020 will size
  its client timeout and its download serving window on this simulator. Expected: 120 s (or the board's
  real budget, documented), and the notes corrected.
- **B2**: `platform/frontend/src/pages/ProfilePage.test.jsx` — the frontend suite fails in every full run
  (`make test-frontend` twice, `vitest run` once): "saves the language and the colour scheme at once"
  (scheme stays `light`, line 120) and "shows the account and saves a new name" ("Unable to find
  role=heading name Profile"). The file passes 3/3 run alone (`test-frontend-profile-isolated.txt`): a
  timing-dependent test under load. Not caused by T019 (no frontend file touched), but the suite is red;
  someone is already editing `platform/frontend/vite.config.js` (`testTimeout`, uncommitted, not part of
  T019) and that change does not fix it: the failing waits are Testing Library's `findBy`/`waitFor`
  (1 s default), not the test timeout.

### Observations (non-blocking)
- `fwupdate.cpp` probe answers `invalid_url` with **502** (and logs `firmware_update_failed`) for a URL with
  no path (`http://host`), a host of 64+ characters or port 0; the simulator sends a HEAD to `/` instead. The
  platform always builds full paths, so this is a fidelity gap only.
- `/sim/firmware_fail` fails after the download; the board's `storage_error` (`ota.begin`) comes after the
  HEAD and before the download. Documented in the simulator README ("after its download"), acceptable.
- `check_url`'s length check (`> 159`) is unreachable: `fwjson.string(..., 160)` already refuses longer
  values with "url required", as the board does. Harmless.
- `verify` accepts files of 12 bytes or more; T017's `check_ota` requires more than its 20-byte header.
  Only the module's checks matter here, fine.
- QA left `sim-garage-a` at 2.1.0 (`reset_reason` `pin`) in the dev stack; recreate the container to go back
  to 2.0.6.

## Fixes after QA round 1

- **B1**: the download waits 120 s, the board's `DOWNLOAD_MAX_MS` (`fwupdate.cpp`); a test checks the
  timeout the GET gets. The note above said 60 s: corrected.
- **B2** (outside T019): the frontend's `findBy` / `waitFor` wait up to 10 s (`src/test/setup.js`),
  within the 15 s per test; 208 passed twice alone and once with the backend suite running at the same
  time (load 6.4). Separate commit.
- O1: `check_target` follows `probe()`: no path, an empty host, a host of 64 bytes or more, or a port
  that `atoi` reads as 0 → 502 `invalid_url` (after the door check, logged as a failed update), five
  tests. O3: the unreachable length check is gone (the JSON reader refuses a longer url first).
- O2 (the fail hook fails after the download): kept, documented in the simulator README.
- 115 simulator tests, coverage 99 %.

## QA — APPROVED (round 2)

**Date**: 2026-11-28

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1: download timeout 120 s = `fwupdate.cpp` `DOWNLOAD_MAX_MS = 120000`; test `test_the_download_waits_as_long_as_the_board`; notes corrected | `platform/simulator/sim/firmware.py:19`, `docs/tasks/evidence/T019/qa/test-r2.txt` | PASS |
| 2 | B2: frontend suite (`make test-frontend`): 20 files, 208 passed, coverage over thresholds | `docs/tasks/evidence/T019/qa/test-frontend-r2.txt` | PASS |
| 3 | `make lint-simulator` | `docs/tasks/evidence/T019/qa/lint-r2.txt` | PASS |
| 4 | `make test-simulator`: 115 passed, contract included, coverage 99 % | `docs/tasks/evidence/T019/qa/test-r2.txt` | PASS |
| 5 | Firmware host tests (`make test` in the device folder) | `docs/tasks/evidence/T019/qa/firmware-host-tests-r2.txt` | PASS |
| 6 | Backend suite: not re-run cleanly. The backend container was recreated during the first try, and other agents' backend runs (T018 in progress, several `coverage run -m pytest` at once on the shared test DB) broke the second (`full-test-r2.txt`: errors from 56 %, stopped). T019 touches no backend file and the simulator is a separate package; round 1 ran the backend with T019's code: 628 passed, 100 % (`full-test.txt`) | `docs/tasks/evidence/T019/qa/full-test-r2.txt`, `full-test.txt` | PASS (round 1; not affected by the round-2 changes) |
| 7 | DoD 2: dev stack (simulators rebuilt from the working tree), `sim-garage-a` 2.0.6 → 2.2.0 from a file served in `nexus-dev_default`, `{"result":"flashing","from":"2.0.6"}`, silent while flashing, back after 20.1 s with `reset_reason` `pin`; `file_not_found`, `verify_failed` (bad CRC), `server_unreachable` and `invalid_url` (no path) with 502, `invalid_url` (https) with 400 | `docs/tasks/evidence/T019/qa/dev-update-r2.txt` | PASS |
| 8 | O1 fix: `check_target` follows `probe()` (no path, empty host, host ≥ 64 bytes, port 0 / not a number → 502 `invalid_url`, logged as a failed update); order of checks in `firmware_url` as `handleFirmware` (url, then http:// and separators, then `door_busy`) | review, `test_urls_the_module_cannot_use_fail_like_a_download` | PASS |

### Observations (non-blocking)
- `check_target` reads an empty port as 80: `http://host:/path` goes ahead in the simulator, but the board does `atoi("/path")` → 0 → 502 `invalid_url`. A signed port (`:-1`) is the reverse: the board's `atoi` + `uint16_t` cast gives 65535, the simulator refuses it. The platform never builds such URLs, so this is a fidelity gap only.
- QA left `sim-garage-a` at 2.2.0 (`reset_reason` `pin`) in the dev stack; recreate the container to go back to 2.0.6.
- The backend suite needs a clean run once T018 has settled. It belongs to the branch's next QA, not to T019.
