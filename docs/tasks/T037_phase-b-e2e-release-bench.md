# T037 — Phase B end-to-end, release 2.1.0 and bench checks

**Plan**: docs/plans/navigation-and-push.md (phase B) · **Depends on**: T031, T036

## Context
Everything for push is in place: firmware 2.1.0 (T030, T031), simulator (T032), platform (T033–T035),
UI (T036). This task proves it end to end against the simulators, prepares the firmware release and
runs the platform against the real bench board. The production board (`garage-3562d4`, 10.1.3.103) is
**not** touched: the user updates it afterwards.

## Objective
E2E covers push; the release `garage-v2.1.0` is ready to publish; the bench board works with the
platform over push; the docs are current.

## Step 1 — E2E (`platform/e2e/tests/push.spec.js`)
With `HEARTBEAT_S` 10 in the E2E stack (set by T035):
- after adding a simulator, it is provisioned (`push_target` own) and the device page says Push;
- a door change from the simulator's `/sim/*` button shows on the dashboard within 2 s (faster than
  the 10 s heartbeat, so through push);
- `/sim/push_pause`, a change, then within ~12 s the heartbeat repairs it;
- the light countdown moves while no board read happens;
- Settings shows "Push: 1 de 1".

## Step 2 — Release
`git-conventions` and the release flow in `devices/garage-iot-controller/README.md` ("Releases"; T031's
commit already carries `(2.1.0)`); prepare the release notes (push, `hub_url`,
`ssid`, settings migration, compatibility: platform ≥ this PR). Publishing the tag is done by the user
or with their explicit OK.

## Step 3 — Bench board (`garage-33ad84`, must be plugged in; ask the user otherwise)
The dev stack's committed `DEVICE_BASE_URL` (172.31.251.10, a Docker bridge address) is not reachable
from a board on the LAN. For these checks, a **local, uncommitted** change (as T022 did): in
`platform/.env` set `DEV_DEVICE_BASE_URL=http://<this computer's LAN IP>:18000` (T035 made it a
variable; the published backend port) and make sure the host firewall allows the LAN to that port.
Undo it afterwards. With the dev stack so configured and the bench board
added to it:
1. update it to 2.1.0 from the platform's firmware page (an uploaded build) — settings kept;
2. provisioned automatically, device page says Push, backend reads it every 60 s;
3. a light toggle from its web page appears in the platform within 1 s;
4. stop the backend 5 min: the board's web page stays responsive, `push.fails` grows, no watchdog reset;
   start it: within the back-off the board is back to `ok`;
5. unplug the board's power: offline in ≤ 90 s;
6. a second platform instance reachable from the LAN: a second dev stack from a copy of `.env`
   (`.env.dev2`) with its own `DEV_SUBNET` (`172.31.252.0/24`), `DEV_BACKEND_IP`, every `DEV_*_PORT`
   (+1 each, backend 18001) and `DEV_DEVICE_BASE_URL=http://<LAN IP>:18001`, started with
   `docker compose -p nexus-dev2 --env-file .env.dev2 -f dev/docker-compose.yml up -d`; register the
   board there: it sees `elsewhere` and polls every 2 s; "Take over" there moves it; the first platform,
   at its next heartbeat with a missed `rev` (toggle the light), sees `elsewhere`. Tear the second stack
   down (`down -v`) afterwards.
Record timings and logs.

## Step 4 — Docs
`platform/README.md` (push and heartbeat, what users see), `docs/configuration.md` (`HEARTBEAT_S`, IPv4
`DEVICE_BASE_URL`), garage `README.md`/`NOTES.md` (bench results, production update steps for the user),
root `README.md` roadmap line, the plan's status.

## DoD
1. From `platform/`: `make qa` and `make e2e` pass (push spec included).
2. `make test build` in the device folder pass with 2.1.0.
3. Bench checks 1–6 recorded (needs the bench board; the user is asked to plug it in if it is not).
4. The production board is untouched (its `/info` still says 2.0.6, read-only check).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | CI checks and E2E | `make qa e2e` | `docs/tasks/evidence/T037/qa-e2e.txt` | pass |
| 2 | Firmware | `make test build` | `docs/tasks/evidence/T037/firmware.txt` | pass, 2.1.0 |
| 3 | Bench | steps 1–6 | `docs/tasks/evidence/T037/bench/*.txt` | each as described |
| 4 | Production untouched | `curl http://10.1.3.103/api/v1/info` | `docs/tasks/evidence/T037/prod-info.txt` | `sw_version` 2.0.6 |

## Files
| File | Action |
|------|--------|
| `platform/e2e/tests/push.spec.js` | Create |
| `platform/README.md`, `platform/docs/configuration.md` | Modify |
| `devices/garage-iot-controller/{README.md,NOTES.md}` | Modify |
| `README.md`, `docs/plans/navigation-and-push.md` | Modify |

## Execution evidence

**Date**: 2026-12-15/16

**Files**:
- `platform/e2e/tests/push.spec.js` — new: provisioned and read at the heartbeat; a button press reaches the
  dashboard through push with no read; a lost push (`/sim/push_pause`) repaired at the heartbeat; the light
  countdown moves with no read; Settings count the pushing devices and say push is ready.
- `platform/simulator/sim/{garage,device}.py`, `tests/{conftest,test_door}.py`, `README.md` — the uptime and
  the log's times count real seconds whatever `SIM_SPEED` (found by the spec: see Decisions).
- `platform/README.md` (push, heartbeat, what users see), `platform/CHANGELOG.md` (1.0.0 cut, phase B under
  Unreleased), root `README.md` (roadmap), `docs/plans/navigation-and-push.md` (phase B implemented).
- `devices/garage-iot-controller/NOTES.md` (bench results with the platform), `NEXT_SESSION.md` (production
  update steps for the user).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make qa`, `make lint-e2e e2e` | `docs/tasks/evidence/T037/qa-e2e.txt`, `e2e-final1.txt`, `e2e-final2.txt` | PASS: backend 854 (99 %), frontend 27 files, simulator 156, linters clean; E2E 33/33 twice in a row after the fixes below |
| 2 | `make test build` (device) | `docs/tasks/evidence/T037/firmware.txt` | PASS: three host suites, `garage-2.1.0.bin` |
| 3.1 | Update from the platform, settings kept | `bench/1-update.txt`, `bench/1-settings-*.txt` | PASS: uploaded 2.1.0 installed over 2.1.0 (the bench already ran it, and 2.0.x cannot read its settings), result ok in 32 s, every setting unchanged |
| 3.2 | Provisioned, Push, read every 60 s | `bench/2-heartbeat.txt`, `bench/1-update.txt` | PASS: `hub_url` written by the platform on its own, `own`/`ok`; reads at 22:27:18, 22:28:18, 22:29:18, 22:30:19 |
| 3.3 | A light toggle shows within 1 s | `bench/3-toggle.txt`, `bench/3-capture*.txt` | PASS with an observation: 0.1-0.45 s after the board's answer in 27 of about 30; 3 first attempts failed and arrived with the 5 s retry (5.4 s at most), not reproduced under a packet capture (8 of 8 fine) |
| 3.4 | Backend stopped 5 min | `bench/4-backend-down.txt` | PASS: 123 state reads and 13 pages all 200 (page 1.97-2.11 s), `fails` 1→8, uptime 742→1075 s (no reset), `ok` 31 s after the backend came back |
| 3.5 | Power cut: offline within 90 s | — | NOT RUN: the user chose to skip it; listed for the user (NEXT_SESSION, PR) |
| 3.6 | Second platform, take over | `bench/6-*.txt` | PASS: second stack sees `elsewhere` and polls every 2.2 s; take over moves `hub_url`; the first sees `elsewhere` 27 s after a toggle (its heartbeat); with the second gone, the first took it back by itself when `fails` reached 5 (77 s) |
| 4 | Production untouched | `docs/tasks/evidence/T037/prod-info.txt` | PASS: `garage-3562d4` says 2.0.6 (GET only) |

### Decisions

- **Simulator uptime in real seconds** (bug found by the spec): at `SIM_SPEED` 10 the simulator's uptime ran
  10× faster, so after a restart the platform dated the boot too early, turned down the new state as older
  than the stored one, and answered every push 202 "restart" while re-reading the board every second. A
  real board's uptime is real time; the simulator now counts it so (door and light still at its speed), with
  a test that fails without the fix (`assert 40 == 4`).
- The countdown spec checks that the count goes down by 3 s or more in 5 s with no read, not an exact
  figure: each answer re-anchors it, and a push from the simulator carries its 10× count.
- Bench setup, all undone: `DEV_DEVICE_BASE_URL=http://10.1.3.13:18000` in `platform/.env` (restored from a
  copy afterwards), a second stack `nexus-dev2` from a scratchpad env file (removed with `down -v`), the
  bench token from the dev database in a private scratchpad file. With the dev `.env` back, the dev platform
  sets the bench's `hub_url` to its Docker address again (documented in NEXT_SESSION).
- Release: the tag `garage-v2.1.0` goes on the merge commit after the PR is merged, with the user's OK; the
  workflow generates the PR list, and these notes go above it:

> **Garage controller 2.1.0: the board pushes its state to the platform.**
>
> - **State push**: on every change the board sends its complete state to the platform
>   (`hub_url`, set by the platform itself), so a change shows there within a second and the platform
>   reads the board only once a minute. Bounded cost (one connection, about 1 s at worst), back-off
>   5/10/20/40/60 s on failures, retried until one push succeeds. `/state.push` reports `off`, `ok` or
>   `failing`; `/info.push` is `true`.
> - **New setting `hub_url`** (empty = push off; `http://<IPv4>[:port]/path`). `/state.wifi.ssid` names
>   the network the board is on.
> - **Settings migration**: settings saved by 2.0.3–2.0.7 are kept, with `hub_url` empty. Going back to
>   2.0.x is not supported: 2.0.x does not read the new format and starts unconfigured (setup page or USB).
> - **Compatibility**: push needs the nexusHome platform from the phase B pull request on (an older
>   platform, or one with `DEVICE_BASE_URL` empty or a hostname, keeps polling the board, which works as
>   before).
> - Includes 2.0.7 (the update check's bounded connect).

## QA — APPROVED (round 1)

**Date**: 2026-12-16

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make qa` (ruff, eslint, prettier incl. e2e specs; backend 854 passed 99 %, frontend 27 files / 316 tests, simulator 156 passed 99 %, new simulator lines covered) | `docs/tasks/evidence/T037/qa/qa.txt` | PASS |
| 2 | New simulator test fails on the pre-fix code (scratch copy, `assert 40 == 4`) | `docs/tasks/evidence/T037/qa/sim-test-without-fix.txt` | PASS |
| 3 | `make e2e`, run 1: 33 passed, the five push specs included | `docs/tasks/evidence/T037/qa/e2e-1.txt` | PASS |
| 4 | `make e2e`, run 2: 33 passed | `docs/tasks/evidence/T037/qa/e2e-2.txt` | PASS |
| 5 | `make test build` (device): three host suites, `dist/garage-2.1.0.bin` | `docs/tasks/evidence/T037/qa/firmware.txt` | PASS |
| 6 | Bench 3.1, 3.2, 3.4, 3.6 (implementer's records read: settings identical before/after, update `ok` in 32 s, reads every ~60 s, backend-down log, take over / take back timings) | `docs/tasks/evidence/T037/bench/*.txt` | PASS |
| 7 | Bench 3.3 re-run by QA: dev backend at `http://10.1.3.13:18000` (temporary), board re-provisioned in 5 s with push `ok`; 12 of 12 light toggles in the platform's DB 0.25-0.35 s after the board's answer (time includes one `/state` read) | `docs/tasks/evidence/T037/qa/bench-provision.txt`, `bench-toggle.txt` | PASS |
| 8 | Bench 3.5 (power cut, offline in 90 s) | — | NOT RUN (user's decision; listed in NEXT_SESSION) |
| 9 | Production untouched: `garage-3562d4` `/info` says 2.0.6 (GET only) | `docs/tasks/evidence/T037/qa/prod-info.txt` | PASS |
| 10 | Bench on 2.1.0 with `push: true` | `docs/tasks/evidence/T037/qa/bench-info.txt` | PASS |
| 11 | No `garage-v2.1.0` tag or release created; `platform/.env` restored (sha256 identical) and the bench back on the dev platform's Docker `hub_url` | `docs/tasks/evidence/T037/qa/bench-provision.txt` | PASS |

### Observations (non-blocking)

- Bench 3.3: the implementer saw 3 of about 30 first pushes fail (delivered by the 5 s retry, 5.4 s at most),
  with the board at -78/-79 dBm. QA's 12 toggles all arrived in under 0.4 s. Worth watching on the garage
  board after the production update.
- `push.spec.js` waits up to 3 s for the pushed door change (the task said 2 s); the spec also asserts that
  the server did not read the board, which is what proves the change came by push.
- `push.spec.js` uses the simulators that `devices.spec.js` adds (file order, one worker); running it alone
  fails. This follows the existing suite's pattern and is stated in the spec's header.
- At `SIM_SPEED` > 1 the simulator's `door.since_s` can now be larger than `uptime_s` (door on ticks, uptime
  on real seconds). This is intentional and tested; a real board never does this.
- `platform/CHANGELOG.md` now has a `1.0.0 — 2026-12-15` section. This matches the published
  `platform-v1.0.0` (on #39; #40 and #41 come after it and sit under Unreleased).
- `platform/docs/configuration.md` and the garage `README.md` are listed in the task but unchanged. They
  already cover `HEARTBEAT_S`, the IPv4 `DEVICE_BASE_URL` and `hub_url` (from T035 and T030/T031).

### After QA: the PR's first CI run (E2E red)

- `devices.spec.js` "offline, then online again" failed on CI: a pushing board is noticed offline only
  from its next heartbeat (HEARTBEAT_S 10) plus three reads that time out (3 s each), about 20 s, and the
  board stayed silent only 25 s. The spec now keeps it silent 40 s (test timeout 120 s).
- That left the simulator with a divergence from `push.cpp` that `push.spec.js` then hit: after a silent
  spell the simulator never pushed again without a new `rev`, so it reported push `off` while answering
  (`push.cpp` forgets what it pushed while off and pushes at once when back). Also, a new `hub_url` or
  token did not skip the back-off as in `push.cpp`. Both fixed in `sim/push.py`, with two tests that fail
  without the fix (158 simulator tests pass); `test_fails_saturate` now sets its hub first.
- Evidence: `docs/tasks/evidence/T037/e2e-ci-fix1.txt`, `e2e-ci-fix2.txt`: 33/33 twice.
