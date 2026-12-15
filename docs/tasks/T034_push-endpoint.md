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
