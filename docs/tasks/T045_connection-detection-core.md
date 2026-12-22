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
