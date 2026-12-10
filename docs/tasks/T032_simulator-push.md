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
