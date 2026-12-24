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
`FW_VERSION` becomes `3.0.0`. `req` keeps its size here: T055 left 4 bytes of RAM free, and T058 grows it. (The clock did not link: the copy of the log was removed here, not in T058.)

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

## Execution evidence
**Date**: 2026-12-24
**Files**:
- `firmware/http.cpp`: `/health`, one token check, `takeTime()`; `/log` reads the entries without a copy. `config.h`: 3.0.0.
- `tools/update.sh`, `test/api_smoke.sh` (now fails at the first unexpected answer), garage `README.md`, `firmware-patterns` skill.
- Simulator: `app.py`, `device.py`, new `clock.py` with its tests, `garage.py` (`offer_time`), README.
- Compose health checks, `devices.spec.js`.
- Platform: a 401 `no_token` counts as a refused token (`client.py`, `service.py`, `fakeboard.py`).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Firmware | `evidence/T057/build.txt` | host tests pass, links |
| 2 | Platform and simulator | `evidence/T057/qa.txt` | pass |
| 3 | End to end | `evidence/T057/e2e.txt` | 51 passed |
| 4 | Bench board `garage-33ad84` (extra) | `evidence/T057/bench-smoke.txt`, `bench-log.txt` | `api_smoke.sh` all as expected |

### Decisions
- With `parse` and `offer` in use the board no longer linked (8 bytes over): the 1 KB copy of the log was removed here instead of in T058.
  `garage::recent()` stays until T058.
- The simulator already logs `clock_set`, as the board does, and the README lists it.
- The bench ran a scratch build that takes a throwaway token in `authorized()`: the board's own token was neither known nor changed. The rest is the
  code of this task.
- The board's web page cannot read the state until T059: no board should run this commit.

## QA — RETURNED (round 1)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Firmware host tests, compile and link (3.0.0) | `docs/tasks/evidence/T057/qa/build.txt` | PASS |
| 2 | All linters | `docs/tasks/evidence/T057/qa/lint.txt` | PASS |
| 3 | Backend, 921 tests, 99 % coverage | `docs/tasks/evidence/T057/qa/backend.txt` | PASS |
| 4 | Frontend with coverage | `docs/tasks/evidence/T057/qa/frontend.txt` | PASS |
| 5 | Simulator and contract, 178 tests, 99 % coverage | `docs/tasks/evidence/T057/qa/simulator.txt` | PASS |
| 6 | End to end, 51 tests | `docs/tasks/evidence/T057/qa/e2e.txt` | PASS |
| 7 | Live simulators: token, `/health`, `no_token`, first token, `Nexus-Time` | `docs/tasks/evidence/T057/qa/live.txt` | PASS |
| 8 | Mutations of the token checks and of a time without the token: caught | `docs/tasks/evidence/T057/qa/mutations.txt` | PASS |
| 9 | Constraint "never `ticks`, test at speed 10": mutation | `docs/tasks/evidence/T057/qa/mutation-ticks.txt` | FAIL |
| 10 | `no_token` handling in the backend: mutations | `docs/tasks/evidence/T057/qa/mutations-backend.txt` | FAIL |

### Blockers
- **B1**: `platform/simulator/tests/test_clock.py:114` — the test at speed 10 does not protect the constraint. With `offer(ms, self.ticks / 100)`
  in `sim/garage.py` `offer_time`, all 178 tests still pass: the only later offer is behind the board, so it is held, not applied, and
  the helper `now()` passes `alive_s` itself. Expected: a failure. A second `tell(board, 30)` before the asserts, plus
  `now(board) == S0 + 30` after it, catches it (`[0, 270] == [0]`) and passes with the current code.
- **B2**: `platform/backend/app/devices/client.py:71` — `no_token` in `_DOUBTFUL` has no test: without it the 459 `test_devices_*` tests pass.
  Expected: a test that after a 401 `no_token` the board is identified again (`/health`) before the next request with the token.

### Observations
- The code itself showed no defect: `http.cpp` and `sim/app.py` check in the same order, by reading and by the live checks.
- Garage `NOTES.md`, "Security", still says "GETs are open" and that only POST and `GET /settings` need the token. T063 owns `NOTES.md`, but its
  grep pattern ("always open") does not match that line.
- `api_smoke.sh` cannot finish against the simulator, which has no `/networks` (404, expected 405); every check before that passes.
- The bench ran with a changed `authorized()`: the stored token's comparison and `no_token` on a real board remain for T064.

### Fixes after QA round 1
- B1: the speed 10 test offers the time twice, so a clock on simulated seconds would show. B2: a 401 `no_token` is one of the failures after which
  the board is identified again. `NOTES.md` no longer says that GETs are open.

## QA — APPROVED (round 2)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Nothing but two tests and docs changed since round 1 | `docs/tasks/evidence/T057/qa/r2/now.patch` against `qa/before.patch` | PASS |
| 2 | B1: `offer()` with simulated ticks is caught by the speed 10 test | `docs/tasks/evidence/T057/qa/r2/mutation-B1.txt` | PASS |
| 3 | B2: `_DOUBTFUL` without `no_token` is caught | `docs/tasks/evidence/T057/qa/r2/mutation-B2.txt` | PASS |
| 4 | All linters | `docs/tasks/evidence/T057/qa/r2/lint.txt` | PASS |
| 5 | Simulator and contract, 178 tests | `docs/tasks/evidence/T057/qa/r2/simulator.txt` | PASS |
| 6 | Backend, 922 tests | `docs/tasks/evidence/T057/qa/r2/backend.txt` | PASS |

Firmware build, frontend and end to end: not repeated, their round 1 results stand (check 1).

### Observations
- Garage `NOTES.md`, "Security", first bullet still says the token is required "on POST and on `GET /settings`", against the corrected line below it.
- The stored token's comparison and `no_token` on a real board remain for T064.
