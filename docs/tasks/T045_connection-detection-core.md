# T045 — Connection detection: suspicion, health check, recovery and toasts

**Plan**: docs/plans/pwa.md · **Depends on**: none

## Context
The plan's section "Connection problem" (rewritten after refutation rounds 3–5 and the user's decisions of
2026-12-22) is the spec; read it whole before starting. In short: a failed or slow request never decides by
itself; it starts a check of `GET /api/health`, and that answer decides `ok` or `down`. This task builds the
logic without any UI: the API client, a shared connection store, the query client settings, recovery and the
toast rules. The grey layer, the cold start and the translations of the layer come in T046.

Today: `platform/frontend/src/api/client.js` (`send`, `refreshOnce`, `refreshSession`, `api`, `toError` that
already tolerates non-JSON bodies), `api/queryClient.js` (`notifyError`, `createQueryClient` with a QueryCache
and MutationCache `onError`, `retry: false`). TanStack Query's default `networkMode: 'online'` pauses queries
and mutations offline without calling `fetch` and replays paused mutations later (measured on 5.108.8).

## Objective
Every request that fails at the network, gets a proxy 502/503/504 (no JSON envelope), an app JSON 500/503 or
stays pending over 5 s, and the browser's `offline` event, ask the store to check; the store asks `/api/health`
(plain `fetch`, 3 s timeout, one at a time) and becomes `ok` or `down`; while `down` it polls health every 2 s
and on `online` / visibility; every check that ends `ok` runs the recovery; nothing is paused or replayed;
toasts follow the plan's rules.

## Step 1 — Connection store (`src/api/connection.js`)
A tiny external store (no React import in its core; a `useConnection()` hook via `useSyncExternalStore` may
live here or in T046):
- state `'ok' | 'down'`, `getConnection()`, `subscribe(listener)`.
- `suspect()`: starts a check unless one is running (callers during a check get the same promise).
- check: `fetch('/api/health', { signal: AbortSignal.timeout(3000), credentials: 'same-origin' })` directly,
  never through `api()`; `200` → `ok`, anything else (rejection, timeout, any other status, 503
  `database_unavailable` included) → `down`.
- while `down`: a check every 2 s, and at once on `window` `online` and on `visibilitychange` to visible; no
  timer while `ok`.
- `onCheckOk(callback)`: callbacks run after **every** check that ends `ok`, with `{ wasDown }`.
- the browser's `offline` event calls `suspect()`.
- a `resetConnectionForTests()` (or equivalent) so tests start clean.

## Step 2 — API client (`src/api/client.js`)
- `ApiError` code `connection_problem` (status 0 for a rejected fetch, the HTTP status for a proxy 5xx).
- `send(path, { ..., signal })` passes `signal` to `fetch`. `refreshOnce` never takes a signal (it is shared by
  every waiting request).
- In `send` and in `refreshOnce` (both call `fetch`):
  - a 5 s timer per request calls `suspect()` if the request is still pending; cleared when it settles; the
    request is not aborted.
  - a rejected `fetch` → `suspect()` and throw `ApiError(0, 'connection_problem', ...)`, **except** when the
    request's own `signal` is aborted (TanStack cancelling: refetch, unmount, reset): rethrow the original error,
    no suspicion.
  - a 502/503/504 whose body is not the app's envelope (`{"error": {"code": ...}}`) → `suspect()` and
    `connection_problem` (read the body once: `toError` already parses; return whether the envelope was there).
  - an app JSON 500 or 503 → `suspect()` but keep its own error (`internal_error`, `database_unavailable`...).
  - the app's own 502 with an envelope (`device_unreachable`, `device_error`, `device_save_failed`,
    `github_unreachable`) → its normal error, no suspicion. 4xx → no suspicion.
- `refreshSession` keeps its behaviour (only a 401 ends the session).
- Every `queryFn` passes TanStack's signal: `queryFn: ({ signal }) => api(path, { signal })` in all query hooks
  (`grep -rn "queryFn" src --include=*.js --include=*.jsx`: 10 today). Mutations do not.

## Step 3 — Query client (`src/api/queryClient.js`)
- `defaultOptions`: `queries: { retry: false, refetchOnWindowFocus: false, networkMode: 'always' }`,
  `mutations: { networkMode: 'always' }`.
- `notifyError(error)`: returns early (no toast at all) while `getConnection() === 'down'`; for
  `connection_problem` shows `errors.connection_problem`; otherwise as today.
- QueryCache `onError`: skips `connection_problem` (and keeps `meta.handlesErrors`); MutationCache `onError`
  unchanged (it calls `notifyError`, so a failed door command shows "Connection lost, try again").
- Recovery, wired once per query client (in `createQueryClient` or a small `installRecovery(queryClient)` called
  from `Providers`): `onCheckOk(({ wasDown }) => { queryClient.resetQueries({ predicate: (q) =>
  q.state.error?.code === 'connection_problem' }); if (wasDown) queryClient.refetchQueries({ type: 'active' });
  })`. Mutations are never retried.
- `i18n/{en,es,gl}.json`: `errors.connection_problem` — en "Connection lost. Please try again.", es "Se perdió
  la conexión. Inténtalo de nuevo.", gl "Perdeuse a conexión. Téntao de novo.".

## Step 4 — Pages never show a connection failure as their own error
`pages/DevicePage.jsx:139` renders "Device not found" on `if (error || !device)` and `pages/SettingsPage.jsx:129`
shows `DeviceErrorAlert` on `error`: both would flash while the health check runs (up to 3 s) before recovery
resets the query. Treat an error with code `connection_problem` as "not decided": keep showing the last data if
there is some, the page's loader otherwise; never the page's error. Use one small helper (e.g.
`isConnectionProblem(error)` exported from `client.js`) and check the other pages that render on a query's
`error` (`grep -rn "error" src/pages/*.jsx`) the same way.

## Step 5 — Test infrastructure
- `src/test/server.js`: a default `GET /api/health` → 200 handler (MSW runs with `onUnhandledRequest:
  'error'`, and existing tests with a network error, a 502/503 text or a JSON 500 now start a check:
  `auth/auth.test.jsx`, `api/client.test.js`, `pages/FirmwarePage.test.jsx`, `pages/SettingsPage.test.jsx`).
- `src/test/setup.js`: `resetConnectionForTests()` in `afterEach` (state `ok`, timers cleared, `onCheckOk`
  callbacks removed). The recovery registration returns an unsubscribe function.
- Update the existing tests whose expectations change (a JSON 500 now also asks health; the toast rules).

## Step 6 — Unit tests
`src/api/connection.test.js`, `src/api/client.test.js`, `src/api/queryClient.test.jsx` (MSW / mocked `fetch`,
fake timers):
- suspicion: a rejected fetch, 502/503/504 with HTML or empty body, app JSON 500 and 503, a request pending over
  5 s and the `offline` event each start one check; app 502 `device_unreachable` and 4xx do not; the refresh
  path behaves the same; the health request never starts a check; an abort by the request's own signal (e.g.
  `refetchQueries` cancelling an in-flight poll) starts no check and is rethrown as is;
- check: concurrent suspicions → one health request; `200` → `ok`; rejected, timeout, 503 → `down`; while
  `down`, health every 2 s and at once on `online`; back to `ok` on a `200`;
- network mode: with `onlineManager.setOnline(false)` a query poll and a mutation still call `fetch`; a mutation
  that failed offline is not sent again when back online;
- recovery after a short drop (check `ok`, never `down`): a query that failed with `connection_problem` is reset
  and refetched (its `error` is null, its poll runs again); after `down → ok` every active query refetches; a
  hung first load is cancelled by the reset and started again;
- toasts: no toast for a query's `connection_problem`; a mutation's `connection_problem` while `ok` shows
  `errors.connection_problem`; no toast at all while `down` (a polling query answering JSON 500 with health 503
  raises none); the app's own 502s keep their toast;
- pages (`pages/DevicePage.test.jsx`, `pages/SettingsPage.test.jsx`): one rejected device poll with health 200
  → the device stays on screen, "Device not found" is never rendered (also not during the check), and polling
  goes on; the settings status alert does not appear for a `connection_problem` and the status comes back.

## DoD
1. From `platform/`: `make lint-frontend test-frontend build-frontend` pass (coverage thresholds kept).
2. Dev stack, device page open: stop the backend container (`docker compose ... stop backend`) → in the browser
   console the store goes `down` (temporary log or a Playwright script reading it; remove any log before
   commit), no error toast appears and the page never shows "Device not found"; start it again → `ok` within
   ~2 s and the page data reloads. Note what was seen (the layer itself is T046). The Vite dev proxy answers
   `502 text/plain` with the backend down: a proxy 5xx, as in production.
3. `make e2e` passes (every query hook changed; `make e2e` rebuilds the server image).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T045/frontend.txt` | pass, thresholds kept |
| 2 | Backend stopped and back (dev stack) | stop/start the backend container with the device page open | `docs/tasks/evidence/T045/outage.md` | `down` then `ok`, data reloads, no toast spam |
| 3 | End-to-end | `make e2e` | `docs/tasks/evidence/T045/e2e.txt` | pass |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/api/{connection.js,connection.test.js}` | Create |
| `platform/frontend/src/api/{client.js,client.test.js,queryClient.js,queryClient.test.jsx}` | Modify |
| `platform/frontend/src/Providers.jsx` | Modify (only if recovery is installed there) |
| `platform/frontend/src/test/{server.js,setup.js}` | Modify (health handler, reset after each test) |
| `platform/frontend/src/pages/{DevicePage,SettingsPage}.jsx` (+ tests) and other pages rendering on `error` | Modify |
| existing tests whose expectations change (`auth/auth.test.jsx`, `pages/FirmwarePage.test.jsx`...) | Modify |
| every file with a `queryFn` (`src/**/*Api.js` and others found by grep) | Modify (pass `signal`) |
| `platform/frontend/src/i18n/{en,es,gl}.json` | Modify |

## Execution evidence

**Date**: 2026-12-22

**Files**:
- `platform/frontend/src/api/connection.js` (+ test) — new store: `ok`/`down`, `suspect()` (one check at a
  time, its promise gives the result), health by plain `fetch` with a 3 s abort, a check every 2 s after the
  previous one while down, at once on `online` / visible, `offline` is a suspicion, `onCheckOk` callbacks with
  `{ wasDown }`, `useConnection`, `resetConnectionForTests` (a generation drops checks started before a reset).
- `platform/frontend/src/api/client.js` (+ test) — every `fetch` through `request()`: 5 s slow timer,
  rejected fetch → `connection_problem` (status 0) unless aborted by its own signal; `toError`: proxy
  502/503/504 without the envelope → `connection_problem`, app JSON 500/503 → suspicion, own error kept;
  `send` takes `signal`, `refreshOnce` never; `isConnectionProblem`, `SLOW_REQUEST_MS`.
- `platform/frontend/src/api/queryClient.js` (+ test) — `networkMode: 'always'`; `notifyError` silent while
  down, `errors.connection_problem` for mutations; QueryCache skips query connection problems;
  `installRecovery`.
- `platform/frontend/src/Providers.jsx` — installs the recovery for its query client (removed on unmount).
- The 10 `queryFn`s pass TanStack's `signal` (`devicesApi`, `historyApi`, `firmwareApi`, `systemApi`,
  `devicesAdminApi`, `usersApi`, `LoginPage`).
- `platform/frontend/src/pages/{DevicePage,SettingsPage,HistoryPage}.jsx` — a connection problem is never the
  page's error (data kept, or the loader).
- `platform/frontend/src/i18n/{en,es,gl}.json` — `errors.connection_problem`.
- `platform/frontend/src/test/{server.js,setup.js}` — default `GET /api/health` 200; store reset after each test.
- Tests: `pages/DevicePage.test.jsx` (one failed poll: device kept, "Device not found" never rendered, polling
  goes on; a first load with a proxy 502 waits), `pages/SettingsPage.test.jsx` (no alert, status comes back);
  `App.test.jsx` — the redirect test waits for the location spy (a race already there: the spy records the
  address in an effect that can land after the heading; seen once in a full run).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend test-frontend build-frontend` (twice) | `docs/tasks/evidence/T045/frontend.txt` (`frontend-run1.txt`, `frontend-run2.txt`) | PASS both: 370 tests, statements 99.85 %, branches 97.39 %, build ok |
| 2 | Backend stopped and back (dev stack, Playwright) | `docs/tasks/evidence/T045/outage.md`, `outage-down.png`, `outage-back.png` | PASS: health 502 → down, checks while down, 200 after the start → ok, no health requests while ok, no toast, never "Device not found" |
| 3 | `make e2e` | `docs/tasks/evidence/T045/e2e.txt` | PASS: 33 passed |

### Decisions
- Recovery splits failed queries: on screen with data → refetched (the data stays, no loader flash); without
  data or not on screen → reset. Coming back from `down`, a first load still fetching is reset too (cancelled
  and started again); after a short drop with the platform fine it is left alone, so a slow but healthy
  request (the network scan) is never cut.
- While down, the next check starts 2 s after the previous one ends; a hanging health request is cut at 3 s,
  so a proxy that hangs (seen with Vite's dev proxy) gives a check every ~5 s.
- `useConnection` is exported here (store side) and first used by T046's layer: its line is uncovered until then.

## QA — RETURNED (round 1)

**Date**: 2026-12-22

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Frontend lint and format | `docs/tasks/evidence/T045/qa/lint.txt` | PASS |
| 2 | Frontend tests and coverage (370 tests; statements 99.85 %, branches 97.39 %, thresholds kept) | `docs/tasks/evidence/T045/qa/test-frontend.txt` | PASS |
| 3 | Frontend build | `docs/tasks/evidence/T045/qa/build-frontend.txt` | PASS |
| 4 | Backend tests with coverage (871 passed, 99 %) | `docs/tasks/evidence/T045/qa/coverage-backend.txt` | PASS |
| 5 | Simulator tests (158 passed) | `docs/tasks/evidence/T045/qa/test-simulator.txt` | PASS |
| 6 | Backend, simulator and e2e linters | `docs/tasks/evidence/T045/qa/lint-other.txt` | PASS |
| 7 | Firmware host tests (garage) | `docs/tasks/evidence/T045/qa/fw-garage-iot-controller.txt` | PASS |
| 8 | All 10 `queryFn`s pass TanStack's `signal` | `grep -rn queryFn src` (reviewed) | PASS |
| 9 | DoD 2: backend stopped and started with the device page open (Playwright, dev stack) | `docs/tasks/evidence/T045/qa/outage-run.txt` (`outage-check.mjs`) | PASS: proxy 502 on `/api/devices/9` → health 502 → checks while down; 200 about 2 s after the backend answered → device, firmware and status reloaded; no health request while ok; no toast; never "Device not found"; door region always on screen |
| 10 | `make e2e` (33 passed) | `docs/tasks/evidence/T045/qa/e2e.txt` | PASS |
| 11 | Step 4: no screen shows a connection problem as its own error | `docs/tasks/evidence/T045/qa/admin-sections-probe.txt` (`admin-sections-probe.mjs`) | FAIL (B1) |

### Blockers
- **B1**: `platform/frontend/src/pages/admin/DeviceAdmin.jsx:378` (`{settings.error && <DeviceErrorAlert error={settings.error} />}`)
  and `platform/frontend/src/pages/admin/FirmwareSection.jsx:160` (`{firmware.error && <DeviceErrorAlert error={firmware.error} />}`)
  render a query's `error` without the `isConnectionProblem` check that Step 4 asks for on every screen that
  renders on a query's error (only `DevicePage`, `SettingsPage` and `HistoryPage` got it; the grep in Step 4
  was limited to `src/pages/*.jsx` and missed `src/pages/admin/`). Expected: a `connection_problem` keeps the
  section's last data or its loader, never an alert. Found: the admin device page shows a red "Connection lost.
  Please try again." alert in "Stored settings" for the whole health check (`admin-sections-probe.txt`:
  settings request aborted at 18:41:44.732, alert recorded, health 200 at 18:41:46.087), and
  `DeviceErrorAlert` focuses itself when it appears, so a background poll failure (the firmware section polls
  every minute) moves the keyboard focus. Also the firmware poll stops on error
  (`refetchInterval` returns `false`) — recovery restarts it, which is fine once the alert is gone. Add a
  test per section (one failed load/poll with health 200: no alert ever rendered, data comes back).

### Observations (non-blocking)
- The first failing request of an outage still raises its own toast when it is an app JSON 500/503 (e.g.
  `internal_error`): `notifyError` runs before the health check has set the store `down`. The plan's rule is
  "no toast while down", so this is within spec; the unit test awaits `suspect()` first and does not cover
  that first request. Worth a sentence in T046 if one toast before the layer is unwanted.
- `HistoryPage.jsx:151` gained the connection check but no test exercises a `connection_problem` there
  (branch coverage counts the operand as evaluated); add one with the B1 tests.
- Recovery deviates from the plan's literal "reset every `connection_problem` query" (refetches active
  queries that still have data, resets the rest, and resets hung first loads only after `down`); the reason
  (no loader flash, never cut a slow healthy scan) is documented under Decisions and covered by tests. Update
  the plan's "Recovery" bullet to match when the task is committed.
- Health checks use an `AbortController` + `setTimeout` rather than `AbortSignal.timeout(3000)`: equivalent,
  and works with fake timers.
- `useConnection` (connection.js:25) is uncovered until T046 uses it, as stated in the task.

### Fixes after QA round 1 (B1)
- `platform/frontend/src/pages/admin/DeviceAdmin.jsx` (stored settings), `pages/admin/FirmwareSection.jsx`
  (firmware) and `pages/FirmwarePage.jsx` (the catalogue, which returned nothing on any error): a
  `connection_problem` keeps the data or the loader, never the section's alert (whose focus would also jump).
  `grep -rnE "\b[a-zA-Z]+\.(error|isError)\b" src --include=*.jsx` lists no other query error rendered.
- Tests now prove it: `src/test/watch.js` (records whether a text or an alert ever appeared, between checks
  too), `slowHealth()` / `healthWhile()` in `src/test/server.js` (a health check that takes a while, as on a
  phone; or one that answers only once a lazy section is on screen and records what it shows during the
  check). With MSW's instant health the recovery came before React painted the error, so the first tests passed
  on the unfixed pages too. New or reworked: stored settings, firmware section (a poll failing on a section
  already shown), firmware catalogue (a loader during the check), history page; the device and settings page
  tests got the slow health.
- Red/green: `docs/tasks/evidence/T045/b1-red.txt` — the 7 connection tests on the six pages with the fixes
  stashed: 7 failed (the firmware section test in its final form failed alone: alert true); `b1-green.txt` /
  the full run: all pass.
- Plan (`docs/plans/pwa.md`, "Recovery") updated to the recovery as built (refetch with data on screen, reset
  otherwise, hung loads only after `down`) and the sections it covers.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend test-frontend build-frontend` (twice) | `docs/tasks/evidence/T045/frontend.txt` (`frontend-r2-run1.txt`, `frontend-r2-run2.txt`) | PASS both: 374 tests, statements 99.85 %, branches 97.42 % |
| 3 | `make e2e` | `docs/tasks/evidence/T045/e2e.txt` | PASS: 33 passed |

## QA — APPROVED (round 2)

**Date**: 2026-12-22

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1: stored settings and firmware sections guard `connection_problem` (`DeviceAdmin.jsx:379-384`, `FirmwareSection.jsx:161-166`); the other query errors rendered in `src/**/*.jsx` are mutations or guarded (grep reviewed) | diff and grep reviewed | PASS |
| 2 | B1 red: the two new section tests against the HEAD (unfixed) `DeviceAdmin.jsx` / `FirmwareSection.jsx`, in a copy inside the frontend container | `docs/tasks/evidence/T045/qa/r2-b1-red.txt` | PASS (2 failed, as expected) |
| 3 | B1 green: same copy with the fixed files | `docs/tasks/evidence/T045/qa/r2-b1-green.txt` | PASS (2 passed) |
| 4 | B1 on the dev stack: admin device page, second settings load aborted, health 200 after 1.5 s (`admin-sections-probe.mjs`) | `docs/tasks/evidence/T045/qa/r2-admin-sections-probe.txt` | PASS: no "Connection lost" alert; the only alert is the app's own `device_unreachable` 502 from the settings retry |
| 5 | Frontend lint and format | `docs/tasks/evidence/T045/qa/r2-lint.txt` | PASS |
| 6 | Frontend tests and coverage (374 passed; statements 99.85 %, branches 97.42 %) | `docs/tasks/evidence/T045/qa/r2-test-frontend.txt` | PASS |
| 7 | Frontend build | `docs/tasks/evidence/T045/qa/r2-build-frontend.txt` | PASS |
| 8 | Backend tests with coverage (871 passed, 99 %) | `docs/tasks/evidence/T045/qa/r2-coverage-backend.txt` | PASS |
| 9 | Simulator tests (158 passed) | `docs/tasks/evidence/T045/qa/r2-test-simulator.txt` | PASS |
| 10 | Backend and simulator linters | `docs/tasks/evidence/T045/qa/r2-lint-other.txt` | PASS |
| 11 | Firmware host tests (garage) | `docs/tasks/evidence/T045/qa/r2-fw-garage.txt` | PASS |
| 12 | `make e2e` (33 passed) | `docs/tasks/evidence/T045/qa/r2-e2e.txt` | PASS |
| 13 | DoD 2 (backend stopped and started, device page) | round 1 `docs/tasks/evidence/T045/qa/outage-run.txt`; the round 2 changes touch only admin sections, the catalogue and tests | PASS (not re-run) |
| 14 | Plan "Recovery" bullet updated to the recovery as built (round 1 observation) | `git diff docs/plans/pwa.md` | PASS |

### Observations (non-blocking)
- `HistoryPage` now has its connection test (round 1 observation closed).
- Still open from round 1, for T046: the first app JSON 500/503 of an outage raises its own toast before the
  check sets the store `down`; `useConnection` (`connection.js:25`) stays uncovered until T046 uses it.
- `FirmwarePage.jsx:164` branch uncovered (`?? []`): it was already uncovered before this task.
