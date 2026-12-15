# T034 — Backend: instance id, push endpoint and the device wake event

**Plan**: docs/plans/navigation-and-push.md (phase B, "Platform") · **Depends on**: T033, T032

## Context
Boards on firmware 2.1.0 POST their complete `/state` to `hub_url` on every change (T031); the
simulator does the same (T032). The platform receives it here. The board is blocked waiting for the
answer, so **the handler must never call the board** (no `/info`, no `settle_token`, nothing through the
device client). Each platform identifies itself with an instance id in the push URL so a board's
`hub_url` can be recognised as "own" even after `DEVICE_BASE_URL` changes (T035 uses it).

## Objective
`POST /api/devices/push/{instance_id}` authenticates the board, stores its state through T033's
`store_state`, wakes the device's poller task on a restart, and never contacts the board.

## Step 1 — Instance id
Generated once (16 lowercase hex characters, `secrets.token_hex(8)`) and stored in the database (a
one-row table or the key-value table from T024 if it fits); read at start into memory. Helper
`push_url()` = `DEVICE_BASE_URL + "/api/devices/push/" + id` (None when `DEVICE_BASE_URL` is empty).

## Step 2 — Device columns
`Device.push_capable` (bool, default false; set from `/info.push` wherever `/info` is applied —
`apply_info` in `service.py` — **and** whenever a stored state carries a `push` object, so a board that
already runs 2.1.0 when this platform version first starts is recognised on its first read without an
`/info` re-read) and `Device.push_state` (text null: `off` / `ok` / `failing`, plus
`push_fails` int null; set from `state.push` whenever a state is stored). Migration. Expose
`push_capable`, `push_state` in `DeviceOut`.

## Step 3 — The endpoint (`app/devices/push.py`, router without session dependencies)
1. Path id ≠ this instance's → 404 (no body details).
2. Per-IP rate limit **before** anything else (new `PUSH_IP`, e.g. 120/min, keyed by `client_ip`).
3. Body ≤ 8 KiB (reject larger with 413 before parsing); JSON `{device_id: str, state: object}`; the
   state must pass `storable()` (`app/devices/client.py`) and have an int `rev` → else 400.
4. Find the device by `device_id`; bearer token compared (constant time, `hmac.compare_digest`) with the
   decrypted stored token; when the device has a stored *previous* token (left by an unconfirmed
   rotation, see `app/devices/settings.py`), that one is accepted too and the handler **itself** swaps it
   in the database (previous → current, previous cleared) — it does **not** call
   `service.settle_token`. Unknown device or bad token → 401, logged with the device id and IP, never the
   token. Then a per-device rate limit (`PUSH_DEVICE`, e.g. 60/min).
5. `is_updating(device)` → 202, nothing stored (the update flow follows the board).
6. Restart detection with `restarted(device, uptime, now)` (poller): when it says restarted, store
   nothing and wake the device task (Step 4); answer 202.
7. Otherwise `store_state(...)`, mark online (publish `WentOnline` if it was offline), publish
   `StateChanged` when `changed_rev`; answer 204.

## Step 4 — Wake event
The poller supervisor keeps, per device, an `asyncio.Event` next to its task; the device task's sleep
becomes `await asyncio.wait_for(event.wait(), delay)` (cleared after waking). `poller.wake(device_pk)`
sets it; a no-op when polling is not running (tests, before start). The task, once woken, does its
normal read (which handles the restart: `/info`, forced store, `Rebooted`).

## Step 5 — Tests (`tests/test_devices_push.py`)
Good token → stored, events; same `rev` → stored, no event; older `rev` → not stored; wrong instance id
404; bad token 401 (token not in logs); unknown device 401; previous token accepted and swapped without
any board call (assert the fake board received nothing); new token before the platform stored it → 401;
oversized body 413; unstorable state 400; per-IP limit before auth (bad tokens still limited); per-device
limit; during an update 202 and nothing stored; restart → 202, nothing stored, wake called; the handler
never calls the board in any case (fake board call counter stays 0); `push_state` stored; offline device
goes online on a push; wake event works with the poller running and is a no-op without it.

## DoD
1. From `platform/`: `make lint-backend coverage-backend` pass.
2. Dev stack with the T032 simulator: read the instance id with psql in the dev database container
   (`docker exec nexus-dev-db-1 psql -U app app -c "select …"` on the table of Step 1), and set `hub_url`
   on `sim-garage-a` to the push URL by hand (`curl -X
   POST http://sim-garage-a/api/v1/settings` from inside the dev network with its token) after giving
   the backend an IPv4 address reachable from the simulator (temporary: use the backend container's IP
   from `docker inspect`); a door command through the simulator's own `/sim/*` button shows up in the API
   within 1 s with the poller interval set to 60 s (`POLL_INTERVAL_S=60` in `.env` for the check;
   reads counted on the simulator side, `/sim/status` request counters, since the poller logs nothing on
   a successful read).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and tests | `make lint-backend coverage-backend` | `docs/tasks/evidence/T034/backend.txt` | pass |
| 2 | Push on the dev stack | as DoD 2 | `docs/tasks/evidence/T034/dev-push.txt` | change seen ≤ 1 s with 60 s polling |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/devices/{push.py,poller.py,service.py,models.py,schemas.py}` | Create / modify |
| `platform/backend/app/core/ratelimit.py`, `app/main.py` | Modify |
| `platform/backend/alembic/versions/<date>_device_push.py` | Create |
| `platform/backend/tests/test_devices_push.py`, `tests/fakeboard.py` | Create / modify |
| `.claude/skills/platform-api/SKILL.md`, `.claude/skills/platform-security/SKILL.md` | Modify |

## Note from T033's QA (2026-12-15)

`store_state` only detects a restart when the caller says `restart=True`. A state stored without it
from a rebooted board whose new `rev` is already at or above the stored one hides that restart from
`restarted()` (it stores the low uptime). The push endpoint must therefore check `restarted()` on the
pushed state before storing it, as the poller does, rather than storing it as a plain state.

## Execution evidence

**Date**: 2026-12-15

**Files**:
- `platform/backend/app/devices/push.py` — new: instance id (`platform_instance`, created once, cached),
  `push_url()`, `POST /api/devices/push/{instance_id}` (404 other instance; `PUSH_IP` first; body ≤ 8 KiB
  checked from `Content-Length` and as it arrives; `{device_id, state}` with an int `rev`, storable;
  bearer token in constant time, previous token swapped in with a conditional `UPDATE`; `PUSH_DEVICE`;
  202 during an update; 202 + `poller.wake` on a restart; otherwise `store_state`, online, events, 204).
- `platform/backend/app/devices/poller.py` — per-device `woken` event (the sleep waits on it),
  `Supervisor.pollers`, `wake()`.
- `platform/backend/app/devices/state.py` — stored states set `push_capable` (when they carry `push`),
  `push_state`, `push_fails`.
- `platform/backend/app/devices/{models.py,schemas.py,service.py}` — `PlatformInstance`; `Device.push_capable`,
  `push_state`, `push_fails`; `DeviceOut.push_capable`, `push_state`; `apply_info` reads `/info.push`.
- `platform/backend/app/core/ratelimit.py` — `PUSH_IP` 120/min, `PUSH_DEVICE` 60/min.
- `platform/backend/app/main.py` — push router (before `/devices/{device_pk}`); instance id read at start.
- `platform/backend/alembic/versions/20261215_9b7e3f02c6d1_device_push.py` — columns and table.
- `platform/backend/tests/test_devices_push.py` — new (41 tests); `tests/conftest.py` resets the cached id.
- `.claude/skills/platform-api/SKILL.md`, `.claude/skills/platform-security/SKILL.md` — the endpoint, codes,
  rate limits and its security model.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend coverage-backend` | `docs/tasks/evidence/T034/backend.txt` | PASS: 810 passed, coverage 99 % (`push.py` 100 %) |
| 2 | Push on the dev stack (60 s polling) | `docs/tasks/evidence/T034/dev-push.txt` | PASS: a `/sim/button` press seen in the API in 0.15 s; the simulator's `/api/v1/state` read count did not move; `push_capable` true, `push_state` ok |

### Decisions

- `fakeboard.py` needed no change: its request list already proves the handler never calls the board.
- The instance table is a one-row `platform_instance` (no key-value table exists from T024).
- The previous-token swap is a conditional `UPDATE … WHERE token_previous_encrypted = <the one matched>`:
  two pushes racing both succeed and the swap happens once.
- 404 for another instance uses the generic `not_found` code and message.
- The push is answered 204 whether or not the state was stored (an older `rev` is not an error for the
  board); `push_fails` is kept with `push_state` though `DeviceOut` exposes only the two fields the task
  names.
- Dev check: `POLL_INTERVAL_S=60` was added to `platform/.env` for the check and removed afterwards; the
  simulator's `hub_url` was cleared again.

## QA — RETURNED (round 1)

**Date**: 2026-12-15

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend` | `docs/tasks/evidence/T034/qa/lint-backend.txt` | PASS |
| 2 | `make coverage-backend` (810 passed, 99 %, `push.py` fully covered) | `docs/tasks/evidence/T034/qa/coverage-backend.txt` | PASS |
| 3 | Migration: `alembic check`, downgrade -1, upgrade head, `alembic check` | `docs/tasks/evidence/T034/qa/migration.txt` | PASS |
| 4 | Simulator suite (155 passed) | `docs/tasks/evidence/T034/qa/test-simulator.txt` | PASS |
| 5 | Frontend suite (293 passed) | `docs/tasks/evidence/T034/qa/test-frontend.txt` | PASS |
| 6 | Firmware host tests | `docs/tasks/evidence/T034/qa/firmware-test.txt` | PASS |
| 7 | DoD 2: dev stack, `POLL_INTERVAL_S=60`, `hub_url` set on sim-garage-a, `/sim/button`: rev 20 → 23 seen in the API in 0.156 s, simulator `/api/v1/state` reads 145 → 145, `push_capable` true, `push_state` ok; other instance 404 | `docs/tasks/evidence/T034/qa/dev-push.txt` | PASS |
| 8 | Boundary review: unauthenticated `device_id` in the logs | `docs/tasks/evidence/T034/qa/log-injection.txt` | FAIL |

### Blockers

- **B1**: `platform/backend/app/devices/push.py` `_parse` (device_id check) and `receive_push`
  (`log.warning("Refused a push for device %s from %s", device_id, ip)`) — expected: the device id from
  an unauthenticated body validated at the boundary in the same way as `check_info` does
  (`service.DEVICE_ID`), and anything else answered 400 `invalid_push` before it reaches a log line;
  found: any 1–64 character string is accepted and logged raw on a 401. A push with
  `"device_id": "x\n2026-12-15 00:00:00 INFO app.auth: FORGED LINE"` writes a line to the backend log
  that looks like it came from `app.auth` (`log-injection.txt`, lines 17–18). The logging policy
  (`app/core/logging.py`: messages carry ids, not free text) and the platform-security row the task adds
  ("refusals are logged with the device id and IP") both assume it is a well-formed id. Use
  `DEVICE_ID.fullmatch` (or a `\Z` anchor): `DEVICE_ID` ends in `$`, so `.match` also accepts a
  trailing `\n`. Add a case with a newline (and one with a trailing `\n`) to
  `test_a_malformed_push_is_400`.

### Observations (non-blocking)

- `test_a_strange_push_status_is_stored_as_unknown` does not assert `push_state is None` for the
  `"weird"` status, which is what the case is meant to cover.
- A push with the *current* token while a previous token is still stored proves the board has the
  new one, yet the previous token is kept until something else settles it. The task asks only for the
  previous → current swap; clearing it here would be a small follow-up.
- The restart check runs on the row read without the lock; a stale answer can only cause one extra
  poller read (wake), never a wrong store, since `store_state` checks again under the lock.
- If a board can reach the platform but the platform cannot reach the board, pushes mark it online
  and failed polls mark it offline, so `WentOnline` / `WentOffline` would flap. That is outside T034;
  it may be worth checking in T035 (heartbeat).
- QA's migration round trip dropped and recreated `platform_instance` on the dev database; the original
  id (`718703d4ab266018`) was put back. `platform/.env` and the simulator's `hub_url` were restored.

### Fixes after QA round 1

- **B1**: `device_id` must match the board id pattern (`service.DEVICE_ID.fullmatch`), else 400
  `invalid_push`; tests with an embedded newline, a trailing `\n` and 65 characters.
- Non-blocking 1: the unknown-status case now checks `push_state` too.
- Non-blocking 2: a push with the current token while a previous one is stored confirms the rotation (the
  previous token is cleared with the same conditional `UPDATE`); test added.
- `make lint-backend coverage-backend`: 814 passed, coverage 99 % (`docs/tasks/evidence/T034/backend.txt`).

## QA — APPROVED (round 2)

**Date**: 2026-12-15

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1 re-check: on the running dev backend, device ids with an embedded `\n`, a trailing `\n`, a `\r` and 65 characters answer 400 `invalid_push` and write no app log line; a well-formed unknown id answers 401 and is logged with the id and IP, the token absent | `docs/tasks/evidence/T034/qa/round2/log-injection.txt` | PASS |
| 2 | `make lint-backend` | `docs/tasks/evidence/T034/qa/round2/lint-backend.txt` | PASS |
| 3 | Targeted `tests/test_devices_push.py` (45 passed, the newline cases included) | `docs/tasks/evidence/T034/qa/round2/test-push.txt` | PASS |
| 4 | `make coverage-backend`: 814 passed, 99 %, `push.py`, `poller.py`, `state.py` fully covered (only `core/config.py` 121-122 missed, untouched here) | `docs/tasks/evidence/T034/qa/round2/coverage-backend.txt` | PASS |
| 5 | `alembic check` on the dev database: no pending operations | `docs/tasks/evidence/T034/qa/round2/migration.txt` | PASS |
| 6 | Simulator suite (155 passed) | `docs/tasks/evidence/T034/qa/round2/test-simulator.txt` | PASS |
| 7 | Frontend suite (293 passed) | `docs/tasks/evidence/T034/qa/round2/test-frontend.txt` | PASS |
| 8 | Firmware host tests | `docs/tasks/evidence/T034/qa/round2/firmware-test.txt` | PASS |
| 9 | DoD 2 again: `POLL_INTERVAL_S=60`, `hub_url` on sim-garage-a, `/sim/button`: rev 27 → 30 stored in 0.154 s, simulator `/api/v1/state` reads 458 → 458, `push_capable` true, `push_state` ok (the device row read from the database, which `DeviceOut` serialises) | `docs/tasks/evidence/T034/qa/round2/dev-push.txt` | PASS |
| 10 | Round 1 non-blocking items: the unknown-status case asserts `push_state`; a push with the current token clears a stored previous token (conditional `UPDATE`, test added, consistent with `service.settle_token`) | code review | PASS |

### Observations (non-blocking)

- The 65-character case in `test_a_malformed_push_is_400` (`"a" * 65`) has no hyphen, so it fails
  `DEVICE_ID` for that reason rather than for its length; a well-formed id over 64 characters
  (e.g. `"garage-" + "a" * 58`, which QA sent on the dev stack and got 400) would isolate the length.
- Round 1's other observations (restart check on the unlocked row, online/offline flapping for a
  board the platform cannot reach) still apply and belong to T035.
- `platform/.env` was restored (no `POLL_INTERVAL_S`; backend back on 2.0 s) and sim-garage-a's
  `hub_url` set back to `''`.
