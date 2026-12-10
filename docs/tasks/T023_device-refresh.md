# T023 — Device refresh endpoint

**Plan**: docs/plans/navigation-and-push.md (phase A) · **Depends on**: none

## Context
The device page and the dashboard get an "Actualizar" button that asks a board for its state right now,
through the platform. Today only the poller reads `/state` (every 2 s); in phase B the poller drops to a
60 s heartbeat for push boards, so the user must be able to force a fresh read. The plan's refutation
(O4) ruled out routing the refresh through the poller task: the device task sleeps with
`asyncio.sleep` and the supervisor keeps only `Task` objects (`app/devices/poller.py`), and the poller
does not run in tests. The board already never gets two requests at once: every request to a host takes
`host_lock` (`app/devices/client.py`).

## Objective
`POST /api/devices/{id}/refresh` (role `user`) reads `/state` from the board, applies it exactly as a
poll would (store, bus events, online flag, restart handling), and returns the device as `DeviceOut`.

## Step 1 — Share the poller's read and apply
- In `app/devices/poller.py`, `_ask(device)` (reads `/state`, and `/info` again after a restart) and
  `_answered(device, answer)` (applies the answer and returns the bus events) are module-private. Do
  **not** rename them (`tests/test_devices_poller.py` monkeypatches `module._ask`): add a public wrapper
  `read_now(db, device)` in the same module that calls `_ask`, `_answered`, commits and publishes the
  events. Keep the poller's own behaviour identical (its tests must pass unchanged).
- The read goes through the device client (`client_for` in `app/devices/service.py`), so it takes the
  per-host lock and raises 409 `update_in_progress` during a firmware update (`ensure_idle`).

## Step 2 — The endpoint
- `POST /api/devices/{device_pk}/refresh` in `app/devices/router.py`, `RequireUser`, answers `DeviceOut`.
- Coalescing: a module-level dict `device_pk → asyncio.Future` of the read in flight; a second refresh of
  the same device while one runs awaits the same future and returns its result (both callers get the
  same answer; the board gets one request).
- Reuse: when the last successful refresh or poll of this device stored a state less than 1 s ago
  (`last_seen_at` within 1 s of now, and online), return the stored device without asking the board.
- Rate limit: `COMMAND_USER` (30/min per user, `app/core/ratelimit.py`) — it reaches a board, like a
  command; hit it once per call that actually reads the board (not for coalesced or reused answers).
- Errors: the existing envelope from the device client (`device_unreachable` 502 — timeouts included,
  `client.py` maps them to it —, `device_bad_answer`, `device_token_invalid`…, see `client.py` /
  `commands.py` `_board_error`) and 404
  `device_not_found`. A failed refresh does **not** change `online` (the poller's rules decide it) and
  publishes nothing.
- Document it in `.claude/skills/platform-api/SKILL.md` (endpoint list) and the OpenAPI docstring.

## Step 3 — Tests (`tests/test_devices_refresh.py`)
With the fake board (`tests/fakeboard.py`) and the patterns of `test_devices_commands.py`:
- user and admin get 200 with the new state; anonymous 401; `none` role 403; unknown id 404;
- a changed `rev` publishes `StateChanged` on the bus; same `rev` stores the new counters and publishes
  nothing;
- a restarted board (lower uptime) is handled as the poller does (`/info` re-read, `Rebooted`);
- two concurrent refreshes → one board request, same answer;
- a refresh within 1 s of a stored read → no board request;
- board down → 502 `device_unreachable`, `online` unchanged, no events;
- during an update (`updating.claim`) → 409 `update_in_progress`;
- rate limit: the 31st board read in a minute → 429.

## DoD
1. From `platform/`: `make lint-backend coverage-backend` pass, coverage ≥ the configured threshold, the
   existing poller tests unchanged and passing.
2. Dev stack with `POLL_INTERVAL_S=60` in `.env` (so the poller does not decide offline first; restore
   it afterwards), admin session from a curl login: `curl -X POST .../api/devices/<id>/refresh` on
   `sim-garage-a` answers 200 with the device; after `/sim/offline` on that simulator (from inside the
   dev network, as the simulator README shows) it answers 502 `device_unreachable` and an immediate
   `GET /api/devices/<id>` still says online.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and tests | `make lint-backend coverage-backend` | `docs/tasks/evidence/T023/backend.txt` | both pass |
| 2 | Refresh on the dev stack | curl as in DoD 2 | `docs/tasks/evidence/T023/dev-refresh.txt` | 200, then board error with `online` unchanged |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/devices/poller.py` | Modify (shared read/apply) |
| `platform/backend/app/devices/router.py` | Modify (endpoint) |
| `platform/backend/tests/test_devices_refresh.py` | Create |
| `.claude/skills/platform-api/SKILL.md` | Modify |
