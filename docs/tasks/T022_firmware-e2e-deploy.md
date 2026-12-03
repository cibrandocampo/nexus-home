# T022 — Firmware end-to-end, deployment docs, a real OTA on the bench board

**Plan**: docs/plans/platform-middleware.md (phase 3) · **Depends on**: T016, T021

## Steps
1. E2E: the server's `DEVICE_BASE_URL` points at itself in the e2e network; an admin uploads a test
   build, installs it on the simulator, the device page shows the new version; a second install while one
   runs is refused; a downgrade is warned.
2. Deployment on the Synology (`platform/docs/deployment.md` or a section of configuration.md):
   project in Container Manager, the data volumes (Postgres, firmware), `DEVICE_TOKEN_KEY`,
   `DEVICE_BASE_URL` with the NAS's LAN address and published port, the firewall rule for the boards,
   the reverse proxy for HTTPS, first start, backups.
3. Bench board (NEEDS USER: plugged in): add it, install a test build from the platform, check it comes
   back with it, install the previous version back.
4. Docs: platform README, CHANGELOG, garage README (updates from the platform), plan's phase 3.

## DoD
1. `make e2e` twice in a row green; the Platform workflow green on the PR.
2. Bench board flow recorded (NEEDS USER: plug in the board).

## Status: Completed — 2026-11-28 (step 3, the bench board: 2026-12-03)

### Implementation notes

- E2E (`e2e/tests/devices.spec.js`, after the boards are added): the server's `DEVICE_BASE_URL` is
  `http://server:8000`, the simulators flash in 3 s (`SIM_FLASH_S`). An admin reaches the catalogue from
  Devices, uploads two builds (`2.9.0-e2e`, `2.0.5-e2e`, the backend's synthetic `.ota` fixture copied
  to `e2e/tests/fixtures/`), opens E2E Garage's settings: the older one is warned (and as a test
  version), the newer one installed: "Installing…", the button disabled, a second install through the
  API refused 409 `update_in_progress`, then "Installed 2.9.0-e2e (was 2.0.6)" and the device page
  shows 2.9.0-e2e.
- Found by the E2E run: the simulators' clock runs at `SIM_SPEED` 10, so after the restart their uptime
  was above "time since the request + 5 s" and the update would have timed out. `updates.py` now also
  takes an uptime below the one the poller last read as the restart (as the poller does); two backend
  tests (`boot_uptime` on the fake board). 710 backend tests, 100 %.
- `platform/docs/deployment.md`: Synology step by step (folder, `.env` table, the DSM firewall rule
  for `APP_PORT` from the boards, first start and checks, reverse proxy, devices, backups, updating);
  linked from `configuration.md` and the README.
- Docs: platform README (Firmware), CHANGELOG, garage README (updates from the platform), plan (phase 3
  implemented).

### Evidence

- `make e2e` twice in a row: 23 passed, 23 passed. `make lint-e2e` clean.
- DoD 1, the Platform workflow on the PR: after the push.
- Step 3 / DoD 2: waits for the bench board to be plugged in.

## QA — RETURNED (round 1)

**Date**: 2026-11-28

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-e2e` | `docs/tasks/evidence/T022/qa/lint-e2e.txt` | PASS |
| 2 | `make lint-backend` | `docs/tasks/evidence/T022/qa/lint-backend.txt` | PASS |
| 3 | `make coverage-backend`: 710 passed, 100 % | `docs/tasks/evidence/T022/qa/coverage-backend.txt` | PASS |
| 4 | `make e2e` run 1: 23 passed, the firmware spec included | `docs/tasks/evidence/T022/qa/e2e-run1.txt` | PASS |
| 5 | `make e2e` run 2 in a row: 23 passed | `docs/tasks/evidence/T022/qa/e2e-run2.txt` | PASS |
| 6 | `updates.py` restart condition vs `poller.restarted()`, `tools/update.sh`, the firmware's `handleFirmware` | `docs/tasks/evidence/T022/qa/review.txt` | PASS |
| 7 | e2e fixture identical to the backend's `synthetic.ota`, not git-ignored | `docs/tasks/evidence/T022/qa/review.txt` | PASS |
| 8 | Deployment guide accuracy (compose, `.env.example`, configuration.md, DSM 7.2) | `docs/tasks/evidence/T022/qa/review.txt` | FAIL (B1) |
| 9 | DoD 1, the Platform workflow green on the PR | — | after the push |
| 10 | Step 3 / DoD 2, bench-board OTA | — | NEEDS USER |

### Blockers

- **B1**: `platform/docs/deployment.md:13-15` (step 1.3) — says Docker creates `data/postgres` and
  `data/firmware` on the first start, "nothing to set in File Station". On DSM, Container Manager's
  Docker does not create a missing bind-mount source: the project fails to start with "Bind mount
  failed: '…/data/firmware' does not exist" (both `${DATA_PATH}/firmware` and `${DATA_PATH}/postgres`
  are bind mounts in `docker-compose.yml`). Expected: create `data/postgres` and `data/firmware` in
  File Station before the first start (ownership still needs nothing: `firmware-perms` and the
  Postgres entrypoint chown them), which works whether or not the daemon would have created them.

### Observations (non-blocking)

- The restart change is sound: `device.uptime_s` is the last uptime the poller stored (polls are
  paused while the device is claimed, a stale value after failed reads is only lower than the real
  one, `None` is excluded, `ticks` is 64-bit so no wrap) and the firmware flashes right after
  answering, so it never answers `/state` between the answer and the restart. An uptime below that
  value only happens after a real restart: the same rule as `poller.restarted()`. The one widened
  case, a restart for another reason in the seconds between the last poll and the request, ends
  `wrong_version` (or after the flash `ok`) instead of `failed:no_answer`; both say "check it".
  Offline boards are refused before (`device_offline`).
- `deployment.md` step 7 includes the whole project folder in Hyper Backup, `data/postgres` too;
  configuration.md says that copy is only consistent with the stack stopped. Say "the dumps for the
  database; `.env` and `data/firmware` in Hyper Backup" (or exclude `data/postgres`).
- `deployment.md` "Updating": whether Container Manager's Action → Build pulls a newer `stable` image
  is worth checking on the NAS; the command-line path is certain.
- `.env.example` `DATA_PATH` comment still says only "the database lives in $DATA_PATH/postgres";
  configuration.md now also names `$DATA_PATH/firmware`.
- Step 1 says "the dashboard shows the new version"; the spec checks the device page (where the
  version is shown). Fine, just worded differently.

## Fixes after QA round 1

- **B1**: `deployment.md` step 1.3 creates `data/postgres` and `data/firmware` before the first start
  (DSM does not create a missing bind-mount folder); their owner is set by the containers.
- Backups: Hyper Backup takes `.env` and `data/firmware`, not `data/postgres` (the dumps cover it).
- Updating: the command line (`docker compose pull && up -d`), or stop, pull the image in Container
  Manager, start: no claim about "Build".
- `.env.example`: the `DATA_PATH` comment names both folders. Step 1 of this task says "the device
  page" (what the spec checks).

## QA — APPROVED (round 2)

**Date**: 2026-11-28

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1: step 1.3 creates `data/postgres` and `data/firmware`; owner set by `firmware-perms` / the Postgres entrypoint (both bind mounts in `docker-compose.yml`) | `docs/tasks/evidence/T022/qa/review-round2.txt` | PASS |
| 2 | Backups: Hyper Backup takes `.env` + `data/firmware`, `data/postgres` left to the dumps; matches configuration.md | `docs/tasks/evidence/T022/qa/review-round2.txt` | PASS |
| 3 | Updating: `docker compose pull && up -d`, or stop / pull / start; no claim about Build | `docs/tasks/evidence/T022/qa/review-round2.txt` | PASS |
| 4 | `.env.example` `DATA_PATH` comment, task step 1 wording, links and anchors | `docs/tasks/evidence/T022/qa/review-round2.txt` | PASS |
| 5 | Code unchanged since round 1 (mtimes predate the round 1 runs): lint, coverage 710 / 100 %, `make e2e` x2 still valid | `docs/tasks/evidence/T022/qa/review-round2.txt`, round 1 files | PASS |
| 6 | DoD 1, the Platform workflow green on the PR | — | after the push |
| 7 | Step 3 / DoD 2, bench-board OTA | — | NEEDS USER |

### Observations (non-blocking)

- None new. The approval covers everything except the bench board (NEEDS USER) and CI on the PR.

## Step 3 / DoD 2 — bench board (2026-12-03)

The first attempt (2026-11-28, update 13) and its repeat (update 14) ended in `timeout`: the board
downloaded the file (HEAD and GET 200 in the backend log) and then hung, with no network and no USB
serial, until a power cycle. Cause: the WiFi module's HTTP client (ArduinoHttpClient in
uno-r4-wifi-usb-bridge 0.6.0) matches `Content-Length: ` case-sensitively; uvicorn with httptools writes
`content-length`, so `startDownload` failed with `HttpHeaderError`, and the module's AT handler
(`cmds_ota.h`) still queued `otaDownloadProgress`, which polls the freed HTTP client and crashes the
module. `tools/update.sh` worked because `python -m http.server` writes `Content-Length`.

Fixed in `fix/ota-content-length`: the download renames the header and uvicorn runs with `--http h11`
(which keeps names as written); the simulator refuses a lower-case header like the module; tests in the
backend and the simulator. Then, on the bench board `garage-33ad84` from the dev platform
(`DEVICE_BASE_URL` = this computer's LAN address, a local change not committed):

| Update | From → to | Source | Result | Took |
|--------|-----------|--------|--------|------|
| 17 | 2.0.6 → 2.0.7-bench | upload | `ok`, `/info` 2.0.7-bench, `reset_reason` pin | 30 s |
| 18 | 2.0.7-bench → 2.0.6 | release `garage-v2.0.6` | `ok`, `/info` 2.0.6 | 31 s |

Evidence: `docs/tasks/evidence/T022/bench/backend-log-2026-12-03.txt`. Step 3 / DoD 2: done.
