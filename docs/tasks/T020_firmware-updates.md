# T020 — Firmware updates from the platform

**Plan**: docs/plans/platform-middleware.md (phase 3) · **Depends on**: T018, T019

## Context
An admin installs a version on a device. The board downloads the file from the platform over plain HTTP
on the LAN, flashes itself and restarts; the platform follows it to the end, as `tools/update.sh` does.

## Objective
`GET /api/devices/{id}/firmware` answers the device's firmware in the shape of Home Assistant's `update`
entity; `POST /api/devices/{id}/firmware {version}` runs an update and records it.

## Step 1 — Serving the file
`DEVICE_BASE_URL` (e.g. `http://10.1.1.20:8000`, the app's LAN address and published port; empty by
default: an update then answers 409 `device_base_url_missing`, the rest of the app works without it). `GET` and `HEAD /api/firmware/download/{ticket}/<type>-<version>.ota`
with no auth: the ticket is random, created per update and valid until it ends (at most 10 min); 404
otherwise; no redirects; `Content-Length` set.

## Step 2 — Update
- `GET /api/devices/{id}/firmware` (user+): `installed_version` (`sw_version`), `latest_version` (newest
  stable release for the type, or null), `release_summary` (first lines of its notes), `release_url`,
  `in_progress`, `update_available`, and the last update (from, to, result, when, by whom).
- `POST /api/devices/{id}/firmware {version, source?}` (admin): the version must be in the catalogue
  (404 `firmware_not_found`); one update at a time per device (409 `update_in_progress`); offline device
  409 `device_offline`; the board's `door_busy` → 409. Runs as a background task (the poller's
  supervisor style, one per update) and answers 202 with the update record.
- The task: mark the device updating (the poller pauses it: no offline flag, no failed polls), `POST
  /firmware {url}` with a 150 s timeout under the host lock; board errors (`server_unreachable`,
  `file_not_found`, `download_*`, `verify_failed`, `storage_error`) end it as failed with that code; then
  wait up to 3 min for the board to answer again with a fresh uptime and the requested version; a lost
  answer is resolved by asking `/info` which version runs (as `update.sh`). Result `ok`, `failed:<code>`,
  `wrong_version`, `timeout`.
- `FirmwareUpdate` record: device, user, from, to, source, started/finished, result. Bus events
  `UpdateStarted` / `UpdateFinished` (the HA adapter's `in_progress` and result).
- Admin-only; rate limited.

## Step 3 — Tests
Fake board scripted through every path (ok, each board error, lost answer then ok, lost answer and old
version, timeout, wrong version, door busy, offline, concurrent update refused, ticket served once valid
and 404 after), the poller pause, roles, the HA-shaped answer.

## DoD
1. `make lint-backend coverage-backend` pass, coverage ≥ 95 %.
2. Dev stack: an uploaded test version installed on `sim-garage-a` through the API ends `ok` with the
   new version; a second request meanwhile gets 409.

## Files
| File | Action |
|------|--------|
| `platform/backend/app/firmware/{updates,download}.py`, `devices/poller.py`, `devices/bus.py`, router, schemas, models | Create / modify |
| `platform/backend/alembic/versions/<date>_firmware_updates.py` | Create |
| `platform/backend/tests/test_firmware_updates.py` | Create |
| `.env.example`, `docs/configuration.md`, `.claude/skills/platform-api/SKILL.md` | Modify |

## Status: Completed (2026-11-28)

### Implementation notes

- `app/devices/updating.py`: the devices under an update. `claim` (409 `update_in_progress`),
  `release`; `client_for`, `settle_token` and a host change call `ensure_idle`, so commands, settings,
  restart, token changes and the log reader get 409 instead of queueing behind the update's 150 s
  request for the host lock; the poller skips the device (no failed poll, no offline flag).
- `app/firmware/download.py`: `issue` / `revoke` tickets (`secrets.token_urlsafe(16)`, ≤ 10 min);
  `GET|HEAD /api/firmware/download/{ticket}/<type>-<version>.ota`, no auth, 404 for anything else,
  `Content-Length` set (uvicorn drops the body of a HEAD).
- `app/firmware/updates.py`:
  - `GET /api/devices/{pk}/firmware` (user+): Home Assistant's `update` entity — `installed_version`,
    `latest_version` (newest stable release; pre-releases and uploads never count), `release_summary`
    (first note lines within 255 characters), `release_url`, `in_progress`, `update_available`
    (semver), `last_update` (with `by: {id, name}`).
  - `POST` (admin, `FIRMWARE_UPDATE_USER` 20/h): `{version, source?}` (a release before an upload of
    the same version); checks in order `device_not_found`, `device_base_url_missing`,
    `firmware_not_found`, `update_in_progress`, `device_offline`; settles the token, claims the device,
    records `FirmwareUpdate`, starts the task, publishes `UpdateStarted`, and waits up to 3 s for the
    board's first answer: `door_busy` → 409 (recorded `failed:door_busy`), anything else → 202 with the
    record. Downgrades and test versions are allowed (the UI warns, T021).
  - The task, like `tools/update.sh`: `POST /firmware {url}` with a 150 s timeout; a board error →
    `failed:<code>` (`unauthorized` → `failed:device_token_invalid`); then `GET /state` every 2 s for up
    to 3 min until the uptime is below the time since the request + 5 s, then `/info`: same id and the
    version → `ok` (and `sw_version` stored at once), another version → `wrong_version`, another board
    → `failed:device_mismatch`. A lost answer is watched the same way; a board answering unrestarted
    90 s after the request did not flash → `failed:no_answer`. Nothing back → `timeout`; a bug →
    `failed:internal_error`. Always: the ticket revoked, the row finished, the device released,
    `UpdateFinished` published.
  - Lifespan: `recover()` marks rows left unfinished `interrupted` at start; `stop()` cancels running
    tasks at shutdown (recorded `interrupted`).
- `DEVICE_BASE_URL`: `http://host[:port]` only, ≤ 48 characters (the board's URL buffer is 160; the
  longest URL is ~153). Dev: `http://backend:8000` (the simulators' network).
- Fake board: `firmware_urls`, `flash_polls`, `flash_to`, `ignore_firmware`, `lose`.

### Evidence

- `make lint-backend coverage-backend`: 707 passed, 100 %.
- DoD 2 (dev stack): an upload of `garage-2.0.6.bin` as `2.3.0-bench`, installed on `sim-garage-a`
  (2.2.0): 202, a second request meanwhile 409 `update_in_progress`; the simulator sent HEAD and GET
  to the ticket URL (200 both); after 20.5 s `ok`, `installed_version` 2.3.0-bench, the device online,
  `reset_reason` pin.

## QA — RETURNED (round 1)

**Date**: 2026-11-28

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend` | `docs/tasks/evidence/T020/qa/lint-backend.txt` | PASS |
| 2 | `make coverage-backend` (707 passed, 100 %) | `docs/tasks/evidence/T020/qa/coverage-backend.txt` | PASS |
| 3 | Other linters (frontend, simulator, e2e) | `docs/tasks/evidence/T020/qa/lint-{frontend,simulator,e2e}.txt` | PASS |
| 4 | Simulator tests (contract included), frontend tests (208) | `docs/tasks/evidence/T020/qa/test-{simulator,frontend}.txt` | PASS |
| 5 | Firmware host tests | `docs/tasks/evidence/T020/qa/firmware-host-tests.txt` | PASS |
| 6 | `make e2e` (production image, 22 passed) | `docs/tasks/evidence/T020/qa/e2e.txt` | PASS |
| 7 | DoD 2: sim-garage-a 2.3.0-bench → 2.0.6-bench (an upload, a downgrade): 202, second request 409 `update_in_progress`, `ok` after 17 s, installed 2.0.6-bench, online | `docs/tasks/evidence/T020/qa/dod2-install-downgrade.txt`, `dod2-backend-log.txt` | PASS |
| 8 | While updating: command, restart, settings read, rotate → 409 `update_in_progress`; `in_progress` true | `docs/tasks/evidence/T020/qa/dod2-install-downgrade.txt` | PASS |
| 9 | While updating: token re-entry (`PATCH /api/devices/5 {token}`) | `docs/tasks/evidence/T020/qa/dod2-install-downgrade.txt` | FAIL (B1) |
| 10 | Ticket URL 404 (GET and HEAD) once the update ended | `docs/tasks/evidence/T020/qa/dod2-ticket-after.txt` | PASS |
| 11 | `/sim/firmware_fail` `verify_failed` / `storage_error` → `failed:<code>`, device released | `docs/tasks/evidence/T020/qa/dod2-fail-{verify,storage}.txt` | PASS |
| 12 | Moving door → 409 `door_busy` at once, recorded `failed:door_busy`, not in progress | `docs/tasks/evidence/T020/qa/dod2-door-busy.txt` | PASS |
| 13 | Four concurrent installs: one 202, three 409, the one ends `ok` | `docs/tasks/evidence/T020/qa/dod2-race.txt` | PASS |
| 14 | Offline device (sim-garage-b, `/sim/offline`) → 409 `device_offline` | `docs/tasks/evidence/T020/qa/dod2-offline.txt` | PASS |
| 15 | Lost answer (board hangs 200 s): `failed:no_answer`, device online throughout (poller paused), released | `docs/tasks/evidence/T020/qa/dod2-lost-answer.txt` | PASS |
| 16 | Anonymous GET/POST firmware → 401 | `docs/tasks/evidence/T020/qa/dod2-roles-anon.txt` | PASS |
| 17 | Poller pause free of races | code review (`app/devices/poller.py:85-96`) | FAIL (B2) |

### Blockers

- **B1**: `platform/backend/app/devices/settings.py:245-258` (`update_device`) — re-entering the token
  with the same host calls `check_token` (`DeviceClient(...).settings()`) with no `ensure_idle`, so
  during an update it queues behind the update's 150 s request and then reaches the board while it
  flashes. Expected 409 `update_in_progress` (the implementation notes say "token changes … get 409";
  only a host change is guarded, in `_new_host`). Found on the dev stack: `PATCH /api/devices/5
  {"token": …}` during an update answered 502 `device_unreachable` after 3.1 s
  (`dod2-install-downgrade.txt`, line "token re-entry meanwhile") and recorded that refusal. Needs
  `ensure_idle(device.id)` at the start of `update_device` (before any board request) and a case in
  `test_while_it_updates_the_device_is_left_alone`.
- **B2**: `platform/backend/app/devices/poller.py:85-96` — `poll_once` checks `is_updating` before
  `await db.get(...)`; an update claimed during that await makes `_ask` → `client_for` raise the 409
  `AppError`, which is caught as a failed poll (`self._failed`: `failures += 1`, and with
  `POLL_OFFLINE_AFTER=1`, which the settings allow, `online = False` and `WentOffline` mid-update).
  The task requires "no offline flag, no failed polls". Expected: an `update_in_progress` refusal (or
  `is_updating` re-checked after the snapshot) treated as a skipped poll, with a test that claims the
  device between the check and the request.

### Observations (non-blocking)

- A scan (`scan.py` `_probe` / `_still_there`) does not skip a device being updated: its probe of that
  host waits for the host lock behind the 150 s firmware request, so a scan during an update can take
  up to ~150 s longer.
- Deleting a device during its update is allowed (tested); re-adding it at once would start polling a
  board that is flashing. Consider 409 `update_in_progress` on delete too.
- The 202 can carry `result: null` for an update the board already refused within the 3 s wait
  (seen with `verify_failed`): `_finish` may not have committed when the row is refreshed. Clients must
  read `GET …/firmware` anyway (T021).
- `apply_info` stores `sw_version` cut to 32 characters while catalogue versions go up to 48: a long
  test version would show truncated as `installed_version` after an `ok`.
- `docs/configuration.md` (LAN section) still says firmware updates "(phase 3) will need" the port
  open: now they do.
- New error codes `update_in_progress`, `device_base_url_missing` have no frontend translation yet
  (as `firmware_exists` from T018): T021 lists them.
- A request cancelled exactly at the row's commit would leave a row with `result` null until the next
  start (`recover()`); the device is released in every path checked.
- Dev stack after this QA: sim-garage-a on 2.3.0-bench (its version before), sim-garage-b on 2.0.6,
  both online, door of sim-garage-a closed; updates 2-7 and one refused device update (B1 probe)
  recorded in the dev database.

## Fixes after QA round 1

- **B1**: `update_device` (token re-entry or host change) calls `ensure_idle` first, inside its
  recorded try: 409 `update_in_progress` (recorded) during an update; the left-alone test covers it.
- **B2**: a poll that loses the race with the claim (`client_for` raises `updating.BUSY`) is a
  skipped poll, not a failure; test with `POLL_OFFLINE_AFTER=1`: no failure, no request, still online.
- Observations: removing a device during its update → 409; when the board refuses within the 3 s
  wait, the 202 already carries the recorded `failed:<code>`; `devices.sw_version` and
  `firmware_updates.from_version` widened to 48 (migration `longer firmware versions`);
  `configuration.md` wording. A scan probing the host of an updating board still waits behind it
  (rare, scans are by hand; left as is). Frontend error texts: T021.
- `make lint-backend coverage-backend`: 708 passed, 100 %.

## QA — APPROVED (round 2)

**Date**: 2026-11-28

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend` | `docs/tasks/evidence/T020/qa/round2/lint-backend.txt` | PASS |
| 2 | `make coverage-backend` (708 passed, 100 %) | `docs/tasks/evidence/T020/qa/round2/coverage-backend.txt` | PASS |
| 3 | B1 live: during an update on sim-garage-a, token `PATCH`, host `PATCH`, `DELETE` and a second install → 409 `update_in_progress` at once (≤ 0.02 s); the update ends `ok` 2.0.6-bench, device online | `docs/tasks/evidence/T020/qa/round2/live-busy-refusals.txt` | PASS |
| 4 | B1 mutation: `ensure_idle` removed from `update_device` → the left-alone test fails (502 `device_unreachable`); restored exactly | `docs/tasks/evidence/T020/qa/round2/mutation-b1.txt` | PASS |
| 5 | B2 mutation: the `exc is BUSY` skip removed from `poll_once` → the race test fails (`failures` 1, delay 5.0); restored exactly | `docs/tasks/evidence/T020/qa/round2/mutation-b2.txt` | PASS |
| 6 | Delete guard mutation → the left-alone test fails (204); restored exactly | `docs/tasks/evidence/T020/qa/round2/mutation-delete.txt` | PASS |
| 7 | 202 after an immediate refusal: unit (wait removed → `result` None, test fails; restored) and live (`/sim/firmware_fail verify_failed` → 202 with `result: failed:verify_failed`, `finished_at` set) | `docs/tasks/evidence/T020/qa/round2/mutation-202-body.txt`, `live-busy-refusals.txt` | PASS |
| 8 | Migration `longer firmware versions` on the dev DB: downgrade → `sw_version`/`from_version` 32, upgrade → 48, head `884d289e7b97`; `alembic check` clean | `docs/tasks/evidence/T020/qa/round2/migration-roundtrip-columns.txt`, `alembic-check.txt` | PASS |
| 9 | `configuration.md` LAN wording | `git diff platform/docs/configuration.md` | PASS |

Round 1 checks not touched by the fixes (frontend, simulator, e2e, firmware host tests) stand from round 1:
the fixes change only backend files.

### Observations (non-blocking)

- Module-level `AppError` instances (`updating.BUSY` and the existing `DEVICE_NOT_FOUND`, `OFFLINE`, …)
  are re-raised as the same object, so each raise prepends frames to its `__traceback__`: depth 2, 4,
  6 after three raises (`docs/tasks/evidence/T020/qa/round2/busy-traceback.txt`). Frames (and their
  locals) stay referenced for the life of the process: a slow leak on every 409/404 of that kind. A
  project-wide pattern older than T020; worth a `/fix` (raise a fresh instance, or clear
  `__traceback__` in the handler).
- The widening migration's downgrade fails on Postgres if a stored `sw_version` / `from_version` is
  longer than 32 characters (no `USING` cut). Acceptable for a downgrade; noted.
- Scan probes of an updating board's host still wait behind the update (accepted in the fixes).
- Dev stack after this QA: sim-garage-a on 2.3.0-bench (as before), sim-garage-b on 2.0.6, both
  online; updates 8-10 recorded (8 and 10 `ok`, 9 `failed:verify_failed`).
