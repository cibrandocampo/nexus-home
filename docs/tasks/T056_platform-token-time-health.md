# T056 — Platform: token and time on every request, identity through /health

**Plan**: docs/plans/board-time.md · **Depends on**: none

## Context
From firmware 3.0.0 every board endpoint except `GET /api/v1/health` needs the token (T057). Today `state()`, `log()` and
`info()` in `app/devices/client.py` send none. The platform must send it first, and keep working with 2.2.0 boards, which
have no `/health` and answer it with **405** (an unknown path that is not a POST).

## Objective
Every request to a registered board carries its token and the time, only after checking that the board is the right one.

## Step 1 — `client.py`
- `DeviceClient` gets an optional `device_id`. `client_for(device)` and every `DeviceClient(device.host, …)` for a registered
  device pass it (`firmware/updates.py`, `settings.py`, `scan.py`, `service.py`).
- With a token, every request sends `Authorization` and `Nexus-Time: 2026-12-23T17:00:00.123Z` (UTC, milliseconds). The time
  is taken **after** acquiring `host_lock`. Without a token, neither is sent.
- `health()`: `GET health`, no token. On 404 or 405 it reads `/info` without a token. Returns the `id`.
- With a token and a `device_id`, a host not yet confirmed for that id is checked with `/health` first. The check and the
  request share **one** hold of `host_lock` (an `asyncio.Lock`: taking it twice hangs for ever), so split the raw send
  from the locking. Another id raises `DeviceError(200, "device_mismatch")` and the token is not sent.
- Confirmations live in memory per host; any failed request or 401 clears them. `reset_locks()` clears them too.

## Step 2 — Discovery and adding
- `scan._probe`, `scan._still_there`, `settings._new_host`, `service._read_info` identify with `health()`. The id must match
  `DEVICE_ID` and a type known to the platform.
- A scan result of a 3.0.0 board has only the id: name, model and version come from the row when registered, empty
  otherwise. On a 2.2.0 board they still come from `/info`. `DevicesPage.jsx` shows the id when there is no name, and
  no empty version.
- `add_device`: `health()`, then the token, then `check_info` of `/info` read with the token. With no token from the admin: try
  `_give_token`; a 401 means the board already has one → `TOKEN_REQUIRED`. A 2.2.0 board with `auth` true goes
  straight to `TOKEN_REQUIRED`, as today.

## Step 3 — A refused token is not offline
- `Device.token_refused` (bool, default false, migration, in `DeviceOut`).
- Poller: a 401 keeps `online`, sets `token_refused` and does not count as a failure for going offline. If a previous
  token is stored (unconfirmed rotation), call `settle_token` first and read again.
- Cleared by the next accepted read, and by re-entering the token.
- Not set while `rotate_token` runs for that device: a marker like `updating.claim`, always released.

## Step 4 — Tests
`fakeboard.py`: a `firmware3` switch (`/health`, token on everything else; off = 2.2.0, 405 on `/health`). Tests: header and token on
state, log, info, settings, commands; time taken after waiting for the lock; mismatch sends no token; confirmation cleared
after a failure; no deadlock (with a timeout in the test); scan, add, host change against both firmwares; adding with and
without a token; 401 keeps it online and marks it; cleared later; polling during a rotation; unconfirmed rotation.

## Constraints (from the refutation; they win over the steps above)
- `health()` returns the id **and**, when it fell back, the `/info` answer (2.2.0: name, model, version, `auth`). `ScanResult.auth` is true for
  a 3.0.0 board: whether it has a token is only known when adding it.
- **Never leave a board with a token nobody knows**: once the board takes the token from `_give_token`, save the row with it, even if the
  check or `/info` fails afterwards. The poller reads `/info` while `sw_version` is empty. Test: `/info` fails after the token was set.
- A 401 may belong to a token that was replaced while the request waited: under the row lock, compare the token used with the stored one;
  if they differ, read again and mark nothing. Test this interleaving.
- A 401 proves the board answers: it sets `online` to true, also when it was offline.
- `settle_token` raises `BUSY` during a firmware update: call it inside the `try` that already covers `_ask` in `poll_once`.

## DoD
1. From `platform/`: `make lint` and `make test` pass.
2. `make e2e` passes with the unchanged simulator (it answers as 2.2.0).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and unit tests | `make lint test` | `docs/tasks/evidence/T056/qa.txt` | pass |
| 2 | End to end | `make e2e` | `docs/tasks/evidence/T056/e2e.txt` | pass |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/devices/{client,service,scan,settings,poller,models,schemas}.py` | Modify |
| `platform/backend/app/firmware/updates.py` | Modify |
| `platform/backend/alembic/versions/<date>_device_token_refused.py` | Create |
| `platform/backend/tests/{fakeboard,test_devices_*}.py` | Modify |
| `platform/frontend/src/pages/DevicesPage.jsx` and its test | Modify |
