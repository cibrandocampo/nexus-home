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

## Execution evidence
**Date**: 2026-12-24
**Files**:
- `client.py`: the token and `Nexus-Time` on every request; `health()`; the board is identified before it gets its token.
- `service.py`: `identify()`, adding a board of either firmware, `accepts`/`check_token` tied to the device id. `settings.py`, `scan.py`,
  `updates.py`: use them.
- `poller.py`: `_refused()`; reads `/info` while the version is unknown. `updating.py`: `rotating()`. Model, schema, migration.
- `DevicesPage.jsx` and the three languages: a found board without a version.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Linters and unit tests | `evidence/T056/qa.txt` | pass |
| 2 | End to end | `evidence/T056/e2e.txt` | 51 passed |

### Decisions
- Identifying a board waits at most `DEVICE_TIMEOUT_S`, also before the 150 s firmware request.
- A command the board refuses (`door_busy`…) does not withdraw the confirmation: only no answer, a bad answer or a 401. An `/info` with another id
  does too.
- If the answer to a new token is lost, the token is stored unless the board shows it is not on it (`token_set` false, or a 401).
- With only an id to go by (3.0.0), the type must be known; before 3.0.0 unknown types are still accepted, as until now.
- After settling an unconfirmed rotation the poller reads again 0.5 s later instead of within the same poll.
- Another board at a device's address is now reported as `device_mismatch` (409), no longer as a generic 502.

## QA — RETURNED (round 1)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Linters (backend, frontend, simulator, e2e) | `docs/tasks/evidence/T056/qa/lint.txt` | PASS |
| 2 | Backend: 912 tests, coverage 99 % | `docs/tasks/evidence/T056/qa/coverage-backend.txt` | PASS |
| 3 | Frontend: 449 tests | `docs/tasks/evidence/T056/qa/test-frontend.txt` | PASS |
| 4 | Simulator: 158 tests, contract included | `docs/tasks/evidence/T056/qa/test-simulator.txt` | PASS |
| 5 | End to end on the production image, simulator unchanged: 51 passed | `docs/tasks/evidence/T056/qa/e2e.txt` | PASS |
| 6 | Firmware host tests (nothing changed under `devices/`; board build not repeated) | `docs/tasks/evidence/T056/qa/firmware-host.txt` | PASS |
| 7 | Constraint "never leave a board with a token nobody knows", probed in a scratch copy | `docs/tasks/evidence/T056/qa/probes.txt` | FAIL (B1) |

### Blockers
- **B1**: `platform/backend/app/devices/service.py`, `_give_token` and `_may_have_taken` — a board can be left on a token nobody knows.
  Expected (constraint, and this task's own decision): the token is stored unless the board shows it is not on it (`token_set` false or a
  401). Found: any error with a status counts as "not taken". Two cases, each ending in a 502, the board on the new token and no row:
  (a) the POST is answered 200 with an unreadable body (`device_bad_answer`, status 200): `_give_token` raises without even checking;
  (b) the POST's answer is lost and the check gets a 500 or an unreadable 200: `return exc.status is None` gives False.
  Unlikely with a healthy board (it sends `Content-Length`, so a cut answer is already "no answer"), but only a reset by hand
  recovers it. Needs a test of each case.

### Observations
- **O1** (older than this task): `settings.py`, `_rotate` has the same hole: a 200 with an unreadable body is taken as "the board refused it",
  and the new token is lost (`docs/tasks/evidence/T056/qa/probe-rotate.txt`). Worth fixing with B1.
- **O2**: `client.py`, `_send` caps the timeout at `DEVICE_TIMEOUT_S` for every request without a token, not only for identifying: a firmware
  POST to a device with no stored token would wait 3 s instead of 150 s. No current path stores a device without one. Cap it in `_identify`.
- **O3**: `poller.py`, `_refused` keeps a database session open during `settle_token`'s requests to the board, against the `DevicePoller`
  docstring ("No database connection is held while the board answers"); repeated each poll while neither token is accepted.
- **O4**: `service.py`, `_register` does not compare the id of the final `/info` with `health.id`.

### Fixes after QA round 1
- B1: only the board's own error answer means "not taken". Any other answer to a new token is checked, and it is stored unless the board refuses it or
  says it has none. O1: rotating a token follows the same rule. O2: the short wait applies only to identifying. O3: said in the docstring.
  O4: an `/info` with another id is refused when adding.

## QA — APPROVED (round 2)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1: the four round 1 probes (unreadable answer, lost answer and doubtful check) now store the token | `docs/tasks/evidence/T056/qa/round2/probes.txt` | PASS |
| 2 | O1: a rotation answered with an unreadable 200 keeps the board's token | `docs/tasks/evidence/T056/qa/round2/probe-rotate.txt` | PASS |
| 3 | O2: a request without a token waits its own timeout (150 s) | `docs/tasks/evidence/T056/qa/round2/probes.txt` | PASS |
| 4 | O3 documented in the docstring; O4 fixed, with a test | review, `docs/tasks/evidence/T056/qa/round2/coverage-backend.txt` | PASS |
| 5 | Linters | `docs/tasks/evidence/T056/qa/round2/lint.txt` | PASS |
| 6 | Backend: 920 tests, coverage 99 %, every line of `app/devices` covered | `docs/tasks/evidence/T056/qa/round2/coverage-backend.txt` | PASS |
| 7 | End to end: 51 passed | `docs/tasks/evidence/T056/qa/round2/e2e.txt` | PASS |

`probes.txt` ends with one failure of the probe itself (it read the empty 204 of a successful rotation as JSON); corrected and run again in
`probe-rotate.txt`. Frontend, simulator and firmware suites not repeated: no file of theirs changed since round 1.

### Observations
- No test in the suite covers O2 (the long wait of a request without a token); only the QA probe did.
