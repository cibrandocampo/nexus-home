# T035 — Backend: heartbeat, `hub_url` provisioning, take-over and fixed stack addresses

**Plan**: docs/plans/navigation-and-push.md (phase B) · **Depends on**: T034, T032

## Context
With pushes arriving (T034), a board that pushes fine only needs a slow heartbeat; boards on older
firmware keep 2 s polling. The platform also has to point each push-capable board at itself without
fighting another platform that receives the board's pushes (the user's rule: set `hub_url` only when it
is empty or this platform's own; otherwise "pushes elsewhere" and an admin "Take over"). The board
cannot resolve hostnames, so push needs an IPv4 `DEVICE_BASE_URL`; the dev and E2E stacks use hostnames
today (`http://backend:8000`, `http://server:8000`).

## Objective
Push boards are read every `HEARTBEAT_S`; boards are provisioned and taken over by the rules below; both
compose stacks run push with a fixed app address.

## Step 1 — Settings
`HEARTBEAT_S` (default 60, 10–600) in `core/config.py`, `.env.example`, `docs/configuration.md`. A helper
`push_ready()` = `DEVICE_BASE_URL` set and its host an IPv4 address.

## Step 2 — Poller intervals
A device's interval: `HEARTBEAT_S` when `push_capable` and its `push_state == "ok"` and its `hub_url` is
this platform's (tracked in a column `push_target`: `own` / `elsewhere` / `none`, set by provisioning);
otherwise `POLL_INTERVAL_S`. Offline rules unchanged (a failed heartbeat goes through the existing quick
retries; offline in ~75 s). The wake event (T034) still interrupts the sleep.

## Step 3 — Provisioning (`app/devices/provision.py`)
Runs from the device task (never inside a push handler), and **only** on these triggers (not on every
read):
- the first successful read of each device after process start;
- every restart read (`/info` re-read);
- every read of a device whose `push_target == "elsewhere"` that reports `push.fails >= 5`;
- a heartbeat read of a device whose `push_target == "own"` that finds a `rev` above the stored one (a
  change this platform did not receive by push: the board may now push to another platform after a
  take-over there).

When `push_capable` and `push_ready()`, read the board's settings and decide, with `own =` the
`hub_url` path ends with `/api/devices/push/<this instance id>` and `mine = push_url()`:

| Board's `hub_url` | `push.fails` | Action | `push_target` |
|---|---|---|---|
| equal to `mine` | any | nothing written | `own` |
| empty | any | write `mine` | `own` |
| `own` with another address | any | write `mine` | `own` |
| another platform's | ≥ 5 | write `mine` | `own` |
| another platform's | < 5 | nothing written | `elsewhere` |

When `push_ready()` is false or the device is not push capable: nothing written, `push_target =
"none"`. Errors are logged and retried at the next trigger.

**How it talks to the board.** Not through `settings.read_settings` / `change_settings`: those filter
the fields through the driver's `settings_fields` (no `hub_url`) and need a `User`. Use the device
client directly — `client_for(device)` (host lock, `ensure_idle` → skipped during an update) and
`settle_token` first, then `GET /settings` and `POST /settings {"hub_url": …}` — and record the write
as a `DeviceCommand` with `user_id = NULL` and command `push_provision` (the column is nullable), so the
history says the platform changed it.

Production: the user confirmed (2026-12-10) that automatic provisioning is fine (no production
platform runs yet).

## Step 4 — Take over
`POST /api/devices/{id}/push/take-over` (admin, `DEVICE_TOKEN_USER` rate limit): writes `hub_url =
push_url()` regardless (same client path, recorded with the admin's `user_id`) and sets `push_target =
"own"`; 409 `push_unavailable` when `push_ready()` is false or the device is not push
capable. `DeviceOut` exposes `push_target`.

## Step 5 — Status
`/api/system/status` (T024): `devices.push` = devices with `push_target == "own"` and `push_state ==
"ok"`; `heartbeat_s`; admin block `push_ready` (and why not: `device_base_url_missing` /
`device_base_url_not_ipv4`).

## Step 6 — Fixed addresses
- `platform/dev/docker-compose.yml`: a network with subnet `${DEV_SUBNET:-172.31.251.0/24}`, the backend
  at `${DEV_BACKEND_IP:-172.31.251.10}`, the simulators on it;
  `DEVICE_BASE_URL: ${DEV_DEVICE_BASE_URL:-http://172.31.251.10:8000}`. The published host ports become
  variables with today's values as defaults (`${DEV_BACKEND_PORT:-18000}`, `${DEV_FRONTEND_PORT:-15173}`,
  `${DEV_DB_PORT:-15432}`, `${DEV_MAILPIT_SMTP_PORT:-11025}`, `${DEV_MAILPIT_WEB_PORT:-18025}`), so a
  second dev stack (T037) or a LAN-reachable `DEVICE_BASE_URL` (bench checks) is a `.env` change.
  The service `environment:` overrides `env_file`, and `make dev-up` passes `-f` explicitly (no
  override file is read): these variables are the way to change them. Document them in `.env.example`.
- `platform/e2e/docker-compose.yml`: the app (`server`) gets a fixed address in `172.31.250.16–.127`
  (outside the scanned `172.31.250.0/28` and the `ip_range` `172.31.250.128/25`), e.g.
  `172.31.250.20`; `DEVICE_BASE_URL=http://172.31.250.20:8000`; `HEARTBEAT_S: "10"` (the lower bound:
  a change seen within 2 s still proves push, and `devices.spec.js`'s offline-within-30 s check still
  fits).
- `docs/configuration.md` / `docs/deployment.md`: push needs `DEVICE_BASE_URL` with the NAS LAN IP (the
  guide already uses it).

## Step 7 — Tests
Intervals per state; every row of the provisioning table (equal to `mine` → `own`, nothing written;
empty → written; own with an old address → rewritten; other live platform → `elsewhere`, not written;
`elsewhere` with `fails` 4 → kept, 5 → taken); hostname `DEVICE_BASE_URL` → `none`, nothing written; not
push capable → nothing; triggers: runs once per process start and after a restart read, **not** on
other reads of an `own` device, yes on a heartbeat with a missed `rev` (and then → `elsewhere` when
another platform took it); a board already on 2.1.0 at first start is recognised (`push` in its state)
and provisioned; the provisioning write recorded with `user_id` NULL; take-over endpoint roles, 409s and
`push_target` `own` after it; a lost push repaired by the next heartbeat; offline timing of a push
board (heartbeat failure → quick retries → offline); status fields; provisioning never runs inside the
push handler.

## DoD
1. From `platform/`: `make lint-backend coverage-backend` pass.
2. `make dev-down dev-up`: both simulators get `hub_url` pointing at `172.31.251.10`, `push_target` `own`,
   `push_state` `ok`; the simulators' request counters (`/sim/status`) show one `/state` read per 60 s;
   a press of `sim-garage-b`'s `/sim/*` button appears in the API within 1 s.
3. `make e2e` passes (all existing specs with push and `HEARTBEAT_S` 10); while it runs, `docker network
   inspect` shows dev on 172.31.251.0/24 and the E2E network with `server` at its fixed address (both
   stacks up at once).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and tests | `make lint-backend coverage-backend` | `docs/tasks/evidence/T035/backend.txt` | pass |
| 2 | Dev stack on push | logs + API reads | `docs/tasks/evidence/T035/dev-push.txt` | as DoD 2 |
| 3 | E2E and networks | `make e2e` + `docker network inspect …` | `docs/tasks/evidence/T035/e2e-networks.txt` | as DoD 3 |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/devices/{provision.py,poller.py,router.py,models.py,schemas.py}`, `app/system.py`, `app/core/config.py` | Create / modify |
| `platform/backend/alembic/versions/<date>_device_push_target.py` | Create |
| `platform/backend/tests/test_devices_provision.py` (+ poller, status tests) | Create / modify |
| `platform/dev/docker-compose.yml`, `platform/e2e/docker-compose.yml`, `platform/.env.example` | Modify |
| `platform/docs/{configuration,deployment}.md` | Modify |

## Execution evidence

**Date**: 2026-12-15

**Files**:
- `platform/backend/app/devices/provision.py` — new: the provisioning table, take-over, `push_provision` /
  `push_take_over` audit rows (`user_id` NULL for provisioning), `push_unavailable`.
- `platform/backend/app/devices/poller.py` — `interval()` (heartbeat for `own` + `ok` + capable),
  `_provision_due()` (first read after start, restart, `elsewhere` with `fails ≥ 5`, heartbeat with a missed
  `rev`), provisioning after the read is committed.
- `platform/backend/app/devices/push.py` — `push_blocked()` / `push_ready()`, `is_own()`.
- `platform/backend/app/devices/{models.py,schemas.py,router.py}` — `push_target` column and field;
  `POST /api/devices/{id}/push/take-over`.
- `platform/backend/app/system.py` — `devices.push`, `heartbeat_s`, admin `push_ready` / `push_blocked`.
- `platform/backend/app/core/config.py`, `platform/.env.example`, `platform/docs/{configuration,deployment}.md`
  — `HEARTBEAT_S`, push needs an IPv4 `DEVICE_BASE_URL`, the `DEV_*` variables.
- `platform/backend/alembic/versions/20261216_c41f6a8d2e57_device_push_target.py` — the column.
- `platform/backend/tests/test_devices_provision.py` — new (39 tests); `tests/fakeboard.py` (`push`,
  `hub_url`); `tests/test_system_status.py`.
- `platform/dev/docker-compose.yml` — fixed network, backend at `172.31.251.10`, `DEVICE_BASE_URL`, ports as
  `DEV_*` variables. `platform/e2e/docker-compose.yml` — server at `172.31.250.20`, `DEVICE_BASE_URL` on it,
  `HEARTBEAT_S` 10.
- `.claude/skills/{platform-api,dev-workflow}/SKILL.md` — `push_unavailable`, the dev network.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend coverage-backend` | `docs/tasks/evidence/T035/backend.txt` | PASS: 853 passed, 99 % |
| 2 | Dev stack on push | `docs/tasks/evidence/T035/dev-push.txt` | PASS: both simulators provisioned at start (`hub_url` on 172.31.251.10, `own`, `ok`); 2 `/state` reads each in 150 s; sim-garage-b button seen in 0.16 s |
| 3 | E2E and networks | `docs/tasks/evidence/T035/e2e-networks.txt` | PASS: 28 passed; while it ran, dev on 172.31.251.0/24 (backend .10) and E2E on 172.31.250.0/24 (server .20) |

### Decisions

- The dev network also has an `ip_range` (`172.31.251.128/25`, `DEV_IP_RANGE`) so no other container can
  take the backend's fixed address.
- The take-over audit row uses command `push_take_over` (provisioning: `push_provision`), entity
  `settings`, `used = true` (never credited to history events).
- A "heartbeat read" for the missed-`rev` trigger is a read of a device whose interval was the heartbeat
  before it (capable, `ok`, `own`); a polled read of an `own` device whose pushes fail does not provision.
- `provision` returns None (target unchanged) when the board cannot be asked; the next trigger retries.
- The bench board in the dev database runs 2.0.7 (no push): provisioning left it alone (`none`).

## QA — APPROVED (round 1)

**Date**: 2026-12-15

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend` (ruff check + format) | `docs/tasks/evidence/T035/qa/lint-backend.txt` | PASS |
| 2 | Backend suite with coverage (`coverage run -m pytest`, `coverage report -m`) | `docs/tasks/evidence/T035/qa/coverage-backend.txt` | PASS: 853 passed, 99 % (fail_under 95); `provision.py`, `poller.py`, `push.py`, `router.py`, `system.py` fully covered (only `config.py` 123-124 missing, pre-existing lines) |
| 3 | Migration: single head `c41f6a8d2e57`, applied, `alembic check` finds no drift | `docs/tasks/evidence/T035/qa/alembic.txt` | PASS |
| 4 | Other stacks: lint frontend/simulator/e2e, frontend tests (293), simulator tests (155) | `docs/tasks/evidence/T035/qa/other-suites.txt` | PASS |
| 5 | Firmware host tests (garage; not touched) | `docs/tasks/evidence/T035/qa/firmware-host-tests.txt` | PASS |
| 6 | DoD 2: `make dev-down dev-up` → both simulators provisioned at start (`hub_url` on 172.31.251.10, audit rows `push_provision` with `user_id` NULL), `push_target` `own`, `push_state` `ok`; bench board (2.0.7) left `none`, never written | `docs/tasks/evidence/T035/qa/dev-push.txt` | PASS |
| 7 | DoD 2: heartbeat — `/api/v1/state` 2 → 4 between 20:17:51 and 20:20:23 (2 reads in 152 s) on both simulators; `/settings` only the provisioning GET+POST and QA's own reads | `docs/tasks/evidence/T035/qa/dev-push.txt` | PASS |
| 8 | DoD 2: `sim-garage-b` `/sim/button` seen in `GET /api/devices/8` after 0.089 s; `/api/system/status` `devices.push` 2, `heartbeat_s` 60, admin `push_ready` true | `docs/tasks/evidence/T035/qa/dev-push.txt` | PASS |
| 9 | Take-over live: sim-a `hub_url` set to another platform → `POST /push/take-over` 200, `push_target` `own`, `hub_url` back to this platform, audit row `push_take_over` with the admin's id; bench device → 409 `push_unavailable` with no board request | `docs/tasks/evidence/T035/qa/dev-takeover.txt` | PASS |
| 10 | DoD 3: `make e2e` with the dev stack up | `docs/tasks/evidence/T035/qa/e2e.txt` | PASS: 28 passed |
| 11 | DoD 3: networks while both stacks ran — dev 172.31.251.0/24 (backend .10), E2E 172.31.250.0/24 (server .20, sims .10/.11), server `DEVICE_BASE_URL=http://172.31.250.20:8000`, `HEARTBEAT_S=10`; both E2E sims provisioned and pushing | `docs/tasks/evidence/T035/qa/e2e-networks.txt` | PASS |

Scope: every step and listed file done; the skill updates (`platform-api` error table, `dev-workflow` dev network)
keep the docs in step. Simulator state restored after the checks (sim-a `hub_url` back via take-over, sim-b door
closed again); temporary scripts removed from the containers.

### Observations        (non-blocking)
- `provision._apply` decides from a `GET /settings` and commits afterwards: a take-over that runs between a
  poller provisioning's read and its commit can be overwritten with `elsewhere` while the board pushes here (the
  device then stays polled until the next trigger). Narrow window; worth a row lock or re-check if T036 exposes
  take-over prominently.
- `_provision_due` recognises a heartbeat read as `interval(before) == heartbeat_s`; with `HEARTBEAT_S` equal to
  `POLL_INTERVAL_S` (both accept 10–60) every rev change of a polled `own` device would provision (an extra
  `GET /settings`, nothing written). Harmless config edge.
- A failed first provisioning (board busy or unreachable) is retried only at the next trigger (restart, process
  start), as the task specifies.
- After QA: a heartbeat read is decided by the device's push state (`pushes_here`), not by comparing intervals (QA observation 2: equal `HEARTBEAT_S` and `POLL_INTERVAL_S`); test added, provisioning and poller tests 65 passed.
