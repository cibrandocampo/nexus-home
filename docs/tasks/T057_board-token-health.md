# T057 — Firmware and simulator: token on every endpoint, /health

**Plan**: docs/plans/board-time.md · **Depends on**: T055, T056

## Context
User decision (2026-12-24): every endpoint needs the token, GET or not, and only `/health` works without it. The simulator's
contract test reads `http.cpp`, `api.cpp` and the README, so firmware, README and simulator change together.

## Objective
A 3.0.0 board answers nothing but its identity without the token, and takes the time from any request that has it.

## Step 1 — `http.cpp` `handle()`, in this order
1. `/`: the page, as today. Unknown prefix: 404, as today.
2. `GET /api/v1/health`: `{"status": "ok", "id": "garage-ddeeff"}`, in every mode. Other methods 405.
3. Setup mode: as today, no token.
4. **One token check for everything else**, replacing the ones per endpoint. No token stored: 401 with code `no_token`,
   except `POST /settings`, which stays open so the platform can give it its first token (keep the `Origin` check).
   `authorized()` returns true for an empty stored token today: that must go. Wrong or missing: 401 `unauthorized`.
5. With a valid token and a `Nexus-Time` header that `clk::parse` takes: `clk::offer()`, before building any answer. A
   malformed header is ignored.
6. The rest as today: method, `Origin`, endpoint. The order of errors changes: without a token even a wrong method is 401.
`FW_VERSION` becomes `3.0.0`. `req` keeps its size here: T055 leaves 4 bytes of RAM free until T058 removes the copy of the log.

## Step 2 — Simulator
Same order in `sim/app.py`; `device.authorized` without the empty-token exception. A minimal clock in `sim/garage.py`
with the same `offer` rules as T055, starting without a date (not visible yet). `SIM_VERSION` default `3.0.0`. Update the
tests that relied on open reads or on the old order of errors (`test_contract.produce`, `conftest`).

## Step 3 — Everything that reads a board without a token
- `platform/{dev,e2e}/docker-compose.yml`: simulator health checks use `/api/v1/health`.
- `tools/update.sh`: the token on every `curl` (2.2.0 accepts it too). `test/api_smoke.sh`: token on every read, plus checks that
  `/health` answers without it and `/state`, `/info`, `/log` do not.
- `grep -rn "api/v1/" platform/e2e/tests` for direct reads in the specs.

## Step 4 — README
API table, a "Health" section with the JSON example, "Security" (today: "GET requests are always open"), the error table with
`no_token`, and the `Nexus-Time` header with the `offer` rules in plain words. `firmware-patterns` skill: the same contract for new
devices.

## Constraints (from the refutation; they win over the steps above)
- **Simulator clock**: its dates use `alive_s` (real seconds), never `ticks`, which run at `SIM_SPEED` (10 in e2e) and would put dates in the
  future. Test at speed 10.
- **e2e specs that change** (`platform/e2e/tests/devices.spec.js`): the installed version (2.0.6 → 3.0.0, two places), the newer build
  (`2.9.0-e2e` → `3.9.0-e2e`, or it would be an older version), and the scan's "Add …" buttons, now named by id.
- `test/api_smoke.sh` also checks a malformed `Nexus-Time` (ignored, 200) and a wrong method without a token (401).

## DoD
1. In `devices/garage-iot-controller`: `make build` passes (host tests included, and the link).
2. From `platform/`: `make lint test` and `make e2e` pass.
3. No host test compiles `http.cpp`: its checks run on the bench in T064, and the simulator tests cover the same rules.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Firmware | `make build` | `docs/tasks/evidence/T057/build.txt` | tests pass, links |
| 2 | Platform and simulator | `make lint test` | `docs/tasks/evidence/T057/qa.txt` | pass, contract included |
| 3 | End to end | `make e2e` | `docs/tasks/evidence/T057/e2e.txt` | pass |

## Files
| File | Action |
|------|--------|
| `devices/garage-iot-controller/firmware/{http.cpp,config.h}`, `README.md`, `tools/update.sh`, `test/api_smoke.sh` | Modify |
| `platform/simulator/sim/{app,device,garage}.py`, `platform/simulator/tests/` | Modify |
| `platform/dev/docker-compose.yml`, `platform/e2e/docker-compose.yml` | Modify |
| `platform/e2e/tests/devices.spec.js` | Modify |
| `.claude/skills/firmware-patterns/SKILL.md` | Modify |
