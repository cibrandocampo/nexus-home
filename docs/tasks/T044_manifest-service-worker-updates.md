# T044 — Manifest, service worker, registration and immediate updates

**Plan**: docs/plans/pwa.md · **Depends on**: T042, T043

## Context
With the icons (T042) and the backend serving them and the top-level PWA files (T043), the app needs a web
app manifest and its own service worker to be installable and to open on its precached shell when the
platform cannot be reached (the connection layer comes in T046). The plan's sections "Service worker" and
"Registration and updates" are the spec; the user chose that a new release reloads an open app at once.

## Objective
`npm run build` emits `manifest.webmanifest` and `sw.js`; the worker precaches the built app (HTML, JS, CSS,
icons), answers page navigations from the network and falls back to the precached `index.html` on a network
failure, a 3 s timeout or a 502/503/504, never touches `/api/*`, activates at once and the open page reloads;
the app checks for a new worker on resume and hourly; `index.html` has the favicon, Apple and theme metas.

## Step 1 — Dependencies
In `platform/frontend` (inside the frontend container, `docker compose ... exec frontend npm i -D ...`):
`vite-plugin-pwa@^2.0`, `workbox-build@^7.4.1`, `workbox-window@^7.4.1` (dev), and `workbox-core`,
`workbox-precaching`, `workbox-routing`, `workbox-strategies` `^7.4.1` (dev: bundled into `sw.js` at build).
Do not add `@vite-pwa/assets-generator` (T042 runs it with `npx`). Lockfile updated.

## Step 2 — `vite.config.js`
`VitePWA({ strategies: 'injectManifest', srcDir: 'src', filename: 'sw.js', registerType: 'autoUpdate',
injectRegister: false, devOptions: { enabled: false }, injectManifest: { globPatterns:
['**/*.{js,css,html,png,ico,svg}'] }, manifest: {...} })` with the manifest:
`name` and `short_name` `nexusHome`, `id: '/'`, `start_url: '/'`, `scope: '/'`, `display: 'standalone'`,
`theme_color` and `background_color` `#fafafa` (the light `--mantine-color-body`, `theme.js` / `boot.css`), icons
`/icons/pwa-64x64.png`, `/icons/pwa-192x192.png`, `/icons/pwa-512x512.png` (`purpose: 'any'`) and
`/icons/maskable-icon-512x512.png` (`purpose: 'maskable'`), all `type: 'image/png'` with their `sizes`.
Check `boot.css` is not precached twice and that the largest chunk stays under Workbox's 2 MiB default.

## Step 3 — Navigation plugins (plain module, unit-tested)
`src/pwa/navigationPlugins.js` exports a factory returning the two Workbox plugins:
- `fetchDidSucceed({ response })`: throws for status 502, 503 or 504; returns the response otherwise.
- `handlerDidError()`: returns `matchPrecache('/index.html')` (the function is injected, so the module does not
  import Workbox and runs under Vitest).
Tests `src/pwa/navigationPlugins.test.js`: 502/503/504 throw, 200 and 404 pass through unchanged,
`handlerDidError` answers the precached shell.

## Step 4 — `src/sw.js`
```js
import { clientsClaim } from 'workbox-core';
import { cleanupOutdatedCaches, matchPrecache, precacheAndRoute } from 'workbox-precaching';
import { NavigationRoute, registerRoute } from 'workbox-routing';
import { NetworkOnly } from 'workbox-strategies';
import { navigationPlugins } from './pwa/navigationPlugins';
```
- `self.skipWaiting(); clientsClaim();` (the plugin adds them only with `generateSW`; without them a release
  waits for every window to close).
- `cleanupOutdatedCaches(); precacheAndRoute(self.__WB_MANIFEST, { directoryIndex: null });`
- `registerRoute(new NavigationRoute(new NetworkOnly({ networkTimeoutSeconds: 3, plugins:
  navigationPlugins(matchPrecache) }), { denylist: [/^\/api\//] }))`, registered after the precache.
- No route for `/api`, no runtime caching. A comment says the future push handlers go in this file.
- ESLint: an override for `src/sw.js` with `globals.serviceworker`. Coverage excludes `src/sw.js` (like
  `main.jsx`: it cannot run under jsdom).

## Step 5 — Registration and update checks
- `src/pwa/updates.js` (plain module, no import of the virtual module): `watchForUpdates(registration, {
  intervalMs = 3_600_000 } = {})` calls `registration.update()` when `document.visibilityState` becomes
  `visible` and every `intervalMs`; every rejection is caught and ignored (the platform may be down); returns a
  cleanup function. Tests with fake timers: an update on visibility, one per hour, a rejected `update()` raises
  nothing, cleanup stops both, a missing registration does nothing.
- `main.jsx`: `import { registerSW } from 'virtual:pwa-register'; registerSW({ immediate: true,
  onRegisteredSW: (_url, registration) => watchForUpdates(registration) });` — only `main.jsx` imports the
  virtual module (Vitest never loads it). With `autoUpdate` the plugin's client reloads the page when a new
  worker activates (not on the first install).

## Step 6 — `index.html`
`<link rel="icon" href="/favicon.ico" sizes="48x48">`, `<link rel="icon" href="/icons/source.svg"
type="image/svg+xml">`, `<link rel="apple-touch-icon" href="/icons/apple-touch-icon-180x180.png">`, `<meta
name="theme-color" content="#fafafa" media="(prefers-color-scheme: light)">` and `content="#14161d"` for dark,
`<meta name="apple-mobile-web-app-capable" content="yes">`, `<meta name="mobile-web-app-capable"
content="yes">`, `<meta name="apple-mobile-web-app-title" content="nexusHome">`,
`<meta name="apple-mobile-web-app-status-bar-style" content="default">`. The plugin injects the manifest link
at build. No inline script (CSP `script-src 'self'`).

## DoD
1. From `platform/`: `make lint-frontend test-frontend build-frontend` pass (coverage thresholds kept).
2. The build output contains `dist/sw.js` and `dist/manifest.webmanifest`; the manifest has the fields above;
   `dist/sw.js` contains the precache list with the icons and `index.html`, and no `/api` route
   (`grep` evidence).
3. `make e2e` passes (it rebuilds the server image; existing specs unchanged, the PWA specs come in T047).
4. On the production image: `make build`, then `DOCKER_NEXUS_VERSION=local make up` (the production stack with
   its Postgres, `.env` from `.env.example`), and a throwaway script in the e2e Playwright image on the host
   network (`docker run --rm --network host -v <scratch>:/s mcr.microsoft.com/playwright:v1.66.1-noble ...`)
   against `http://localhost:<port>` (a secure origin): fetch and parse `/manifest.webmanifest` (fields above),
   wait for `navigator.serviceWorker.ready` and a controlling worker after a reload, stop the app container
   (`docker stop` on the app container), reload: the app shell is served (the root element and the app's script, not
   Chromium's error page). Screenshots before and after stopping; `make down` afterwards (stop the dev
   stack first if their ports clash; the container is `${PROJECT_NAME:-nexus}-app`).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T044/frontend.txt` | pass |
| 2 | Build artefacts | inside the frontend container (`docker compose ... exec frontend sh -c "cat dist/manifest.webmanifest; grep -o 'icons/[a-z0-9-]*\.png' dist/sw.js; grep -c /api dist/sw.js"`) | `docs/tasks/evidence/T044/dist.txt` | manifest right, icons precached, `/api` only in the denylist |
| 3 | End-to-end | `make e2e` | `docs/tasks/evidence/T044/e2e.txt` | pass |
| 4 | Worker on the image | Playwright script on the host network, app container stopped then reload | `docs/tasks/evidence/T044/worker-*.png`, `worker.txt` | manifest ok, worker active, shell served offline |

## Files
| File | Action |
|------|--------|
| `platform/frontend/package.json`, `package-lock.json` | Modify |
| `platform/frontend/vite.config.js` | Modify |
| `platform/frontend/eslint.config.js` | Modify |
| `platform/frontend/src/sw.js` | Create |
| `platform/frontend/src/pwa/{navigationPlugins.js,navigationPlugins.test.js,updates.js,updates.test.js}` | Create |
| `platform/frontend/src/main.jsx` | Modify |
| `platform/frontend/index.html` | Modify |

## Execution evidence

**Date**: 2026-12-22

**Files**:
- `platform/frontend/package.json`, `package-lock.json` — dev: `vite-plugin-pwa` ^2.0.0, `workbox-build`,
  `workbox-window`, `workbox-core`, `-precaching`, `-routing`, `-strategies` ^7.4.1; `npm audit fix`
  (non-breaking) moved `cross-spawn` off its critical advisory.
- `platform/frontend/vite.config.js` — `VitePWA` (injectManifest, `src/sw.js`, autoUpdate, no injected
  register, dev off, png/ico/svg precached, the manifest); coverage excludes `src/sw.js`.
- `platform/frontend/src/sw.js` — new: skipWaiting + clientsClaim, outdated caches cleaned, precache with
  `directoryIndex: null`, navigation route `NetworkOnly` (3 s) with the plugins, `/api/` denied.
- `platform/frontend/src/pwa/navigationPlugins.js` (+ test) — 502/503/504 → error, `handlerDidError` → the
  precached `index.html`.
- `platform/frontend/src/pwa/updates.js` (+ test) — `registration.update()` on visibility and hourly, failures
  ignored, cleanup.
- `platform/frontend/src/main.jsx` — `registerSW` with `onRegisteredSW` → `watchForUpdates`.
- `platform/frontend/index.html` — favicon, SVG icon, apple-touch-icon, theme-color light/dark, iOS metas.
- `platform/frontend/eslint.config.js` — service-worker globals for `src/sw.js`.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T044/frontend.txt` | PASS: 330 tests, statements 99.91 %, build ok, precache 43 entries (1179 KiB) |
| 2 | Build artefacts (in the frontend container) | `docs/tasks/evidence/T044/dist.txt` | PASS: manifest fields and icons, manifest link injected, icons + index.html precached, `denylist:[/^\/api\//]`, timeout 3, `directoryIndex:null` |
| 3 | `make e2e` | `docs/tasks/evidence/T044/e2e.txt` | PASS: 33 passed |
| 4 | Worker on the production image | `docs/tasks/evidence/T044/worker.txt`, `worker-online.png`, `worker-offline.png` | PASS: manifest and 4 icons `image/png`; worker controls the page after a reload; app container stopped → reload 200 from the worker, the app's root and script (today's sign-in page and toast: T045/T046 replace them with the layer) |

### Decisions
- DoD 4 ran on a throwaway compose (the local image + a tmpfs Postgres, test values, `127.0.0.1:18900`) instead
  of `DOCKER_NEXUS_VERSION=local make up`, which reads the developer's `.env` and writes `./data`: same image, no
  local files touched.
- `npm audit` keeps 4 moderate advisories in `glob` 11 / `minimatch` 10 under `workbox-build` (dev only, used at
  build time to list our own `dist/`; the only fix downgrades workbox-build). CI's `npm audit --omit=dev
  --audit-level=high` finds 0.

## QA — APPROVED (round 1)

**Date**: 2026-12-22

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend test-frontend build-frontend` (eslint 0 warnings, 330 tests, statements 99.91 %, `src/pwa` 100 %, build + `sw.js` 43 entries / 1179 KiB, largest chunk 402 KB) | `docs/tasks/evidence/T044/qa/frontend.txt` | PASS |
| 2 | Build artefacts: manifest fields and 4 icons, manifest link injected, favicon/Apple/theme metas, no inline script; precache holds `index.html`, the icons, `boot.css` once; `/api` only in `denylist:[/^\/api\//]`; `networkTimeoutSeconds:3`, `directoryIndex:null`, `skipWaiting()`, `clients.claim()` | `docs/tasks/evidence/T044/qa/dist.txt` | PASS |
| 3 | `make e2e`: 33 passed | `docs/tasks/evidence/T044/qa/e2e.txt` | PASS |
| 4 | `make build`, then the local image on a throwaway compose (tmpfs Postgres, 127.0.0.1:18901) with Playwright 1.66.1 on the host network: manifest `application/manifest+json` with every field, icons 200 `image/png`, `sw.js` `no-cache`; worker ready and controlling after a reload; one `workbox-precache-v2` cache and 0 `/api` entries; app container stopped → reload 200 `fromServiceWorker`, `#root` rendered with the app's script, no Chromium error page; deep link `/devices` offline also served the shell | `docs/tasks/evidence/T044/qa/build.txt`, `worker.txt`, `worker-online.png`, `worker-offline.png` | PASS |
| 5 | Full platform suites (`make qa`): all linters, backend 871 passed (99 %), frontend 330, simulator 158 | `docs/tasks/evidence/T044/qa/qa-full.txt` | PASS |
| 6 | Firmware host tests (`make test`, garage) | `docs/tasks/evidence/T044/qa/firmware-test.txt` | PASS |
| 7 | Review: every step done and every listed file touched; `sw.js` matches the plan (skipWaiting + clientsClaim, cleanup, precache, navigation route after it, no `/api` route, no runtime caching, push comment); only `main.jsx` imports the virtual module; ESLint override and coverage exclusion as specified; tests one concept each, no skips | `git diff` | PASS |

### Observations (non-blocking)
- The four manifest icons appear twice in the precache list (`globPatterns` plus the plugin's default
  `includeManifestIcons`), with the same revision, so Workbox accepts them and fetches each once; the build
  log's "43 entries" counts them twice. `injectManifest`-side `includeManifestIcons: false` would tidy it.
- The `sw.js` sub-build prints vite-plugin-pwa 2.0.0's own `inlineDynamicImports` deprecation warning
  (upstream, harmless).
- `npm audit fix` (cross-spawn) is outside the listed steps but recorded in the execution evidence and
  dev-only.
- Docs (README / configuration) are not updated here; T047 owns them.

### After QA
- QA's observation applied: `includeManifestIcons: false` (the glob already precaches the icons). Rebuilt:
  precache 39 entries (was 43, the four manifest icons listed twice), `icons/pwa-192x192.png` once in
  `dist/sw.js`; `make lint-frontend build-frontend` pass.
