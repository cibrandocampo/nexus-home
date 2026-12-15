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
