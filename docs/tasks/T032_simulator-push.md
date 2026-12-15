# T032 — Simulator: the push contract

**Plan**: docs/plans/navigation-and-push.md (phase B) · **Depends on**: T030

## Context
`platform/simulator` (FastAPI, `sim/`) speaks the garage board's API for the platform's tests, the dev
stack and the E2E suite; its contract test (`tests/test_contract.py`) checks it against the firmware
README and `http.cpp`, so it fails after T030 until the simulator follows. Read `platform/simulator/
README.md` first.

## Objective
The simulator stores `hub_url`, answers `/info.push`, `/state.wifi.ssid` and `/state.push`, and pushes
its state to `hub_url` on every `rev` change like the firmware (T031's rules), so the platform can be
tested with push and without hardware.

## Step 1 — Contract
`/settings` GET/POST `hub_url` with the firmware's validation (IPv4 only, `invalid_hub_url`); `/info`
`"push": true`; `/state` `wifi.ssid` (`SIM_SSID`, default `nexus-sim`) and `push {state, fails}`; neither
bumps `rev`.

## Step 2 — Push
An asyncio task per simulated board: on `rev` change or after a failed attempt's back-off (5, 10, 20, 40,
60 s — scaled by `SIM_SPEED` like the other timings), POST `{"device_id", "state"}` with the bearer token
to `hub_url` (timeout 1 s), any 2xx = success; `fails` consecutive / reset / saturating; off without URL
or token. Control endpoints for tests (in the existing `/sim/*` style): `/sim/push_pause` and
`/sim/push_resume` (to simulate lost pushes); `/sim/status` gains `push: {sent, failed}` and
`requests: {"/api/v1/state": n, "/api/v1/info": n, …}` (a per-path counter of the API requests it
served), which T034–T036 use to prove how often the platform reads it.

## Step 3 — Tests
Contract test green; push sent on a command, not on RSSI changes; back-off and retry with the current
state; off conditions; 202 is success; pause/resume; the request counters count each path.

## DoD
1. From `platform/`: `make lint-simulator test-simulator` pass (coverage threshold).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and tests | `make lint-simulator test-simulator` | `docs/tasks/evidence/T032/sim.txt` | pass |

## Files
| File | Action |
|------|--------|
| `platform/simulator/sim/{app.py,device.py,garage.py}` (+ `push.py`) | Modify / create |
| `platform/simulator/tests/*` | Modify / create |
| `platform/simulator/README.md` | Modify |

## Execution evidence

**Date**: 2026-12-15

**Files**:
- `platform/simulator/sim/push.py` — new: `Pusher` (pending on `rev` change or after a failure, back-off 5–60 s
  scaled by `SIM_SPEED`, retry of the current state, any 2xx a success, `fails` saturating at 65535, off
  without hub URL / token / while silent, 1 s timeout, pause, `sent`/`failed` counters, reset on restart).
- `platform/simulator/sim/device.py` — `hub_url` read (96-byte reader, `invalid_hub_url`) and validated like
  `settings.cpp validHubUrl`; `/info.push`; `/state.wifi.ssid` (the stored network) and `/state.push`;
  `hub_url` in `/settings`; per-path request counter; push reset on restart and power cycle.
- `platform/simulator/sim/garage.py` — `Settings.hub_url`; `state_json` takes the network name and push.
- `platform/simulator/sim/app.py` — background loop runs the push; `SIM_SSID`; hooks `push_pause` /
  `push_resume`; `/sim/status` gains `push` and `requests`; requests counted per path.
- `platform/simulator/tests/test_push.py` — new (contract fields, URL validation, push loop rules, hooks,
  counters, background loop); `tests/test_api.py` — expectations with the new fields.
- `platform/simulator/README.md` — push, `SIM_SSID`, hooks, status fields, contract sources.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-simulator test-simulator` | `docs/tasks/evidence/T032/sim.txt` | PASS: ruff clean, 154 passed (contract test green again), coverage 99 % |

### Decisions

- `wifi.ssid` is the stored network (`Settings.wifi_ssid`, set from `SIM_SSID`, default `nexus-sim`), so a
  simulated WiFi change also shows in `/state`, as `net::ssid()` does on the board.
- Paused pushes are not attempted at all (no failure counted): to the platform they are pushes lost on the
  way; on resume the pending change goes out at once.
- The push is also `off` while the board is silent (restart, flash, offline hook), the simulator's stand-in
  for "no WiFi" and "firmware update running".

## QA — APPROVED (round 1)

**Date**: 2026-12-15

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-simulator` (ruff check + format check) | `docs/tasks/evidence/T032/qa/lint.txt` | PASS |
| 2 | `make test-simulator`, 3 consecutive runs: 154 passed each, contract test green, coverage 99 % (`push.py`/`app.py` 100 %; the partial branches are pre-existing lines) | `docs/tasks/evidence/T032/qa/test-{1,2,3}.txt` | PASS |
| 3 | Live: simulator image + a stub hub on a throwaway Docker network (SIM_SPEED 10, real network transport): `/info.push`, `wifi.ssid`, `push` off without URL, `invalid_hub_url` for a hostname, pushes with the bearer token on each `rev`, nothing sent while paused, sent on resume, `failing`/`fails` after the hub stops, `/sim/status` `push` and `requests` | `docs/tasks/evidence/T032/qa/live.txt` | PASS |
| 4 | Full E2E suite against the new simulator image (`make e2e`): 28 passed | `docs/tasks/evidence/T032/qa/e2e.txt` | PASS |
| 5 | Backend full suite with coverage: 747 passed, 99 % | `docs/tasks/evidence/T032/qa/backend.txt` | PASS |
| 6 | Frontend suite: 291 passed | `docs/tasks/evidence/T032/qa/frontend.txt` | PASS |
| 7 | Firmware host tests / builds | — | N/A (no change under `devices/`) |

Review: `valid_hub_url` matches `settings.cpp validHubUrl` (length < 96 bytes, printable ASCII without
spaces, `http://`, four octets of 1–3 digits ≤ 255, optional port 1–65535 of up to 5 digits, then `/`);
the push rules match the plan (pending on `rev` change or retry, state built at send time, back-off
5/10/20/40/60 scaled by speed, any 2xx success, saturating `fails`, off without URL/token/while silent,
reset on restart and power cycle); README updated; tests are one concept each with exact assertions.

### Observations        (non-blocking)
- The `SIM_SPEED` scaling of the back-off (`wait / d.speed` in `sim/push.py`) has no test at a speed other
  than 1; the live check at speed 10 (two failures within about 2 s) is consistent with it. A test at
  speed 10 would pin it.
- `device.requests` counts every path served, unknown ones included (keys unbounded); harmless for a
  test-only simulator.
- When T031 lands, re-check parity of `push.state` between setting `hub_url` and the first attempt
  (the simulator reports `off` until the first attempt is made, which is immediate in practice).
- After QA: a test pins the back-off scaling by `SIM_SPEED` (QA observation 1); 155 passed.
