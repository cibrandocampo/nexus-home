# Installable platform (PWA)

## Context

The platform (`platform/`, FastAPI + React SPA in one image) runs on the user's Synology NAS behind the
Synology reverse proxy at **https://nexus.naseira.es** since 2026-12-21. The user opens it on the phone to
open the garage door and switch its light. Today it is a plain web page:

- no web app manifest, no service worker, no icons (not even a favicon); `frontend/public/` only holds
  `boot.css`;
- the header and the sign-in page show the brand mark as an amber square with the letter "N"
  (`components/BrandMark.jsx`);
- when the backend cannot be reached, the pages keep showing the **last state they received** (TanStack
  Query keeps its data on error), so a door can look "closed" when nobody knows; failed polls may raise
  error toasts; on a cold start with the backend down, the failed session refresh sets the session to
  `anonymous` (`auth/AuthContext.jsx`) and sends the user to the sign-in page, as if signed out.

The user wants the platform **installable as an app** (home screen, standalone window), in the style of their
other project, nudge (`/home/cibran/workspace/nudge/frontend`: `vite-plugin-pwa` with `injectManifest`, its
own `src/sw.js`, icons generated from one SVG by `pwa-assets.config.js`). Push notifications will come soon,
but not in this plan.

## Decisions confirmed with the user

| Topic | Decision | Why |
|-------|----------|-----|
| Goal (2026-12-21) | Installable PWA | Opened like an app from the phone |
| Offline (2026-12-21) | **No offline mode.** Platform unreachable → a connection problem message over a greyed, unusable app (refined 2026-12-22, below) | A home controller without its backend makes no sense; an old state of a door must never pass for the current one |
| A board that does not answer (2026-12-21) | **As today**: the `device_unreachable` / `device_error` toast and the device shown offline on its card; the connection layer is only for the platform itself | One board missing a command (a known WiFi-module limit) must not blank the app |
| Updates (2026-12-21) | A new release is applied **at once**: when the new worker activates, the open app reloads by itself | The user prefers always running the latest version over waiting |
| Notifications (2026-12-21) | Not built now; the design leaves room for them (planned, not executed) | They come in a near-future iteration |
| Logo (2026-12-21) | The house in one round stroke (rounded eaves, soft peak) with the **amber dot as its chimney**, on nudge's dark rounded square (proposal "1", see Design) | nudge's style with the dot; a house for a home hub |
| Header mark (2026-12-21) | The new logo replaces the amber "N" in the header and the sign-in page, and is the favicon | App, icon and tab look the same |
| Detecting the outage (2026-12-22) | A failed or slow request does not decide by itself: it starts asking `/api/health`, and the health answer decides | A short network drop (WiFi to mobile data at the garage) must not blank the app |
| Connection screen (2026-12-22) | A **grey layer over the whole app** that blocks every touch, with a clear "no connection" message; the page underneath stays as it was (typed input, forms, login step kept). `/api/health` is asked **every 2 s**; as soon as it answers ok the layer goes away and the data refreshes | Nothing can be changed while the platform is unreachable, and nothing typed is lost |

Decided by Claude (defaults, said to the user):

| Topic | Decision | Why |
|-------|----------|-----|
| Tooling | `vite-plugin-pwa` **2.0.x** (Vite 8 support; `workbox-build` and `workbox-window` ^7.4.1 as its peer dependencies), `injectManifest` with our own `src/sw.js` on Workbox 7.4 (`workbox-core`, `-precaching`, `-routing`, `-strategies`). Icons with `@vite-pwa/assets-generator` **2.0.x** run by `npx` in a throwaway container (not a dependency: no `sharp` in the image build), from a committed `pwa-assets.config.js` that **imports nothing** (a plain object with the preset written out: the generator resolves a config's imports from the config's folder, where an `npx` package is not) | nudge's setup, on current versions; `injectManifest` keeps the worker ours, where push goes later |
| What the worker caches | Only the built app (HTML, JS, CSS, icons) by precache. `/api/*` is never cached nor answered by the worker; no runtime caching | No device state can come from a cache; the app can still open and say "connection problem" with the platform down |
| What starts a health check | `fetch` rejects, **or** an answer of 502, 503 or 504 whose body is not the app's JSON error envelope (the proxy's own error page), **or** an app JSON 500/503 (a database outage), **or** a request still pending after 5 s (it is not aborted), **or** the browser's `offline` event. The app's own 502s with `{"error": {...}}` stay normal errors and never start a check; queries and mutations use `networkMode: 'always'` so TanStack never pauses them silently | The backend uses 502 itself (`device_unreachable`, `device_error`, `device_save_failed`, `github_unreachable`) and 503 (`database_unavailable` on `/api/health`); Synology's proxy answers 502 HTML when the container is down; the slowest request (network scan, ~12 s) only causes one health check that answers ok |
| What the health check decides | A `200` from `GET /api/health` (no authentication) within 3 s → connected; anything else (rejected, timeout, any other status, including 503 `database_unavailable`) → down | One definite signal; the app cannot work without its database either |
| Manifest colours | `theme_color` / `background_color` from the app's light theme values; `display: standalone`, `start_url: /`, `scope: /`, `id: /` | A manifest has no dark variant (nudge does the same) |
| iOS | `apple-touch-icon` and the standalone metas; the install docs say the installed app has its own sign-in (iOS keeps its cookies apart from Safari) | How iOS installs and stores sessions |

## Design

```
 phone ──https──> Synology proxy ──> app container (FastAPI)
   │                                   ├─ /                 index.html          (no-cache)
   │                                   ├─ /assets/*         hashed files        (immutable)
   │                                   ├─ /sw.js, /manifest.webmanifest, /icons/*  (no-cache)
   │                                   └─ /api/*            always network, never the worker
   └─ service worker: precache of the app; page loads network first, the precached shell when the
      network fails, times out or the proxy answers 502/503/504
```

### Manifest and icons

- `frontend/public/icons/source.svg` is the logo (below). `pwa-assets.config.js` (committed) is a plain
  object with no import, the `minimal2023Preset` written out: `transparent: { sizes: [64, 192, 512],
  favicons: [[48, 'favicon.ico']] }`, `maskable: { sizes: [512], resizeOptions: { background: '#1a1a2e' } }`,
  `apple: { sizes: [180], resizeOptions: { background: '#1a1a2e' } }`, so the padding is the icon's own dark
  colour, never a white frame (checked by the refuter: the six files come out right, the dot inside the
  maskable safe zone). The generator writes `pwa-64x64.png`,
  `pwa-192x192.png`, `pwa-512x512.png`, `maskable-icon-512x512.png`, `apple-touch-icon-180x180.png` and
  `favicon.ico`; the files are committed (the image build does not run the generator). A make target
  (`make icons`) runs `npx -y @vite-pwa/assets-generator@2.0.x` in a throwaway Node container; the exact
  command is in the target and the docs.
- The manifest is generated by the plugin (`manifest.webmanifest`): name and short name `nexusHome`, the icons
  above (maskable with `purpose: maskable`).
- `index.html`: favicon, `apple-touch-icon`, `theme-color` metas for light and dark, and the iOS standalone
  metas.
- Logo source (512 × 512):

  ```svg
  <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
    <rect width="512" height="512" rx="96" fill="#1a1a2e"/>
    <g transform="translate(0 16)">
      <path d="M148 380 V276 Q148 248 170 230 L238 172 Q256 156 274 172 L342 230 Q364 248 364 276 V380"
            fill="none" stroke="#e2e8f0" stroke-width="72" stroke-linecap="round" stroke-linejoin="round"/>
      <circle cx="362" cy="110" r="42" fill="#FCD34D"/>
    </g>
  </svg>
  ```

- A one-colour `badge.svg` (house and dot in white, no background) is drawn now for the notifications to come.

### Brand mark

`BrandMark` shows the logo (an inline SVG at header size) next to the app's name, replacing the amber "N";
same in the sign-in layout. The amber stays reserved to the mark (the dot), as the theme already says.

### Service worker (`src/sw.js`)

- `self.skipWaiting()` and `clientsClaim()` (`workbox-core`): required with `injectManifest` for an
  automatic update (the plugin adds them only with `generateSW`; nudge's worker lacks them, so its new
  releases wait for every window to close).
- `cleanupOutdatedCaches()`, then `precacheAndRoute(self.__WB_MANIFEST, { directoryIndex: null })`: the
  precache does not answer `/` by itself, so the start page goes through the navigation route below.
- Navigation route (registered after the precache), page navigations only, `denylist: [/^\/api\//]`:
  `NetworkOnly` with `networkTimeoutSeconds: 3` and two plugins kept in a plain module (unit-tested):
  `fetchDidSucceed` throws on a 502, 503 or 504, and `handlerDidError` answers `matchPrecache('/index.html')`.
  So the current precached shell answers whenever the network fails, hangs or the proxy reports the app down,
  and the app starts and shows its connection layer (below) instead of the proxy's error page. Nothing is
  cached at run time (not `NetworkFirst`: it looks in its own runtime cache, never in the precache, and would
  keep old pages whose scripts a later release removes). Normal loads get the server's `index.html`, so a new
  release is seen at once.
- `injectManifest.globPatterns` covers `js`, `css`, `html`, `png`, `ico`, `svg`, so the icons are precached.
- No route for `/api`: those requests go straight to the network.
- Push: nothing now; the future plan adds `push` and `notificationclick` handlers to this file.

### Registration and updates

- `main.jsx` registers through `virtual:pwa-register` (`registerType: 'autoUpdate'`, `injectRegister: false`,
  no inline script: the CSP keeps `script-src 'self'`). Only `main.jsx` imports the virtual module, so Vitest
  is unaffected. `devOptions` stay off: the Vite dev server works as today.
- When a new worker activates, the plugin's client reloads the open page (the user's choice: at once).
- A resumed standalone app does not navigate, so the browser would not look for a new worker: the
  registration calls `registration.update()` when the app becomes visible again and every hour while open.
  Those calls fail while the platform is down: their rejections are caught and ignored. The wiring lives in a
  plain module that receives the registration (`onRegisteredSW`) and does not import the virtual module, so it
  is unit-tested.

### Backend

- `spa.py` serves top-level build files with `no-cache` (covers `/sw.js` and `/manifest.webmanifest`); the
  icons live in `/icons/`, a sub-folder that today falls back to `index.html` (Workbox would precache HTML as
  the icons). `/icons/*` is served from the build (exact files, `no-cache`, still never outside the folder).
- Types come from the image's Python (3.15: `.webmanifest` → `application/manifest+json`, `.js` →
  `text/javascript`, `.ico`, `.png`, `.svg`): tests pin them.
- CSP unchanged: `default-src 'self'` covers `manifest-src`, `worker-src` falls back to `script-src 'self'`.
  A test pins it.

### Connection problem

- **Requests always go to the network**: the query client sets `networkMode: 'always'` for queries and
  mutations. With TanStack's default (`'online'`), a phone that drops its network pauses every query and
  mutation without calling `fetch` (no suspicion, the last door state stays on screen), and replays a paused
  door command when the network returns. With `'always'`, a rejected `fetch` reaches the path below and
  nothing is ever queued. The browser's `offline` event is also a suspicion.
- **Suspicion**, in `api/client.js`, for every request (`send` and the refresh in `refreshOnce`, which
  calls `fetch` itself): a rejected `fetch`; a 502, 503 or 504 whose body is not the app's JSON error envelope;
  an app JSON 500 or 503 (a database outage answers `internal_error` 500 on ordinary endpoints); or a request
  still pending after 5 s (left running). A rejected `fetch` or a proxy 5xx raises a distinct error (code
  `connection_problem`); an app JSON 500/503 keeps its own error. Each suspicion asks a small shared
  connection store to **check**; it does not change the store by itself. A fetch **aborted by its own
  signal** (TanStack cancelling a query: `refetchQueries`/`invalidateQueries`, an unmount mid-poll, a reset)
  is not a suspicion: it is rethrown as is and its 5 s timer cleared.
- **Check**: the store asks `GET /api/health` with a plain `fetch` (outside the suspicion path, so the check
  never raises a suspicion of its own) and a 3 s timeout; one check at a time, suspicions during a check join
  it. A `200` → `ok`; anything else (rejected, timeout, 503 `database_unavailable`, any other status) → `down`.
- **Recovery runs on every check that ends `ok`**, not only on `down → ok`, on the queries whose error is
  `connection_problem`: one on screen that still has data is **refetched** (the data stays, no loader flash);
  one without data, or not on screen, is **reset** (started again when on screen). Polls that stop on error
  (`useDevice`, `useSystemStatus`, the firmware's) start again. Coming back from `down`, every other active
  query is refetched, and a first load still hanging from before is reset too: requests take TanStack's
  `signal` (passed to `fetch` in `send()` only, never into the shared refresh in `refreshOnce`, which other
  requests wait on), so the reset cancels it and really starts it again instead of waiting for the old
  request. After a short drop with the platform fine a slow request is left alone (the network scan takes
  ~12 s). Pages and sections never show a `connection_problem` as their own error: they keep their data, or
  their loader, until the recovery answers (`DevicePage`, `HistoryPage`, `SettingsPage`, the device's stored
  settings and firmware sections, the firmware catalogue). After a short drop with the platform fine, the
  only visible effect is that the data reloads.
- **Layer**: while the store is `down`, a grey layer covers the whole app with a clear message: "No connection
  to nexusHome", a short hint (the network, the NAS), the logo, on a solid card that stays readable over any
  page. It is a **native modal `<dialog>`** (`showModal()`, mounted once next to the routes): the browser puts
  it in the **top layer**, above Mantine's modals, menus, dropdowns and toasts whatever their z-index, makes
  **the rest of the document inert** (no clicks, no keyboard focus, hidden from screen readers; an open
  modal's focus trap cannot hold focus) and keeps focus in it; Esc and the back gesture are refused
  (`cancel` prevented, reopened if a browser closes it anyway). The page underneath **stays mounted** (forms,
  typed input, the login step and an open modal are kept) and shows through a grey, blurred backdrop, enough to
  stay recognisable and not to be read as current. `inert` does not stop keys heard on `window`, where
  Mantine's modals close on Esc: a capture listener added when the layer's module loads (before any modal, so
  it runs first) stops every key from reaching the app while `down`. The layer's own state lives in the
  store, so it also covers the sign-in page and the cold start. Translated in en, es and gl. (Implemented as a
  native dialog instead of the planned portal at `getDefaultZIndex('max')` with hand-set `inert` on every
  child of `body`: the top layer and the browser's inertness give the same, without tracking Mantine's portal
  nodes; T046.)
- **Retry**: while `down`, the store asks `/api/health` every 2 s, and at once on the browser's `online` event
  and when the app becomes visible. A `200` sets the store to `ok` and runs the recovery.
- **Commands are never retried**: a command that failed with `connection_problem` is not sent again; the user
  sees the door's fresh state and decides.
- **Cold start**: when the first session refresh fails with an error that starts a check (`connection_problem`,
  an app JSON 500 or 503), `AuthProvider` keeps its status `loading` (not `anonymous`) until that check ends,
  so `RequireSession` never redirects to the sign-in page while the platform is unreachable. Check `down` →
  still `loading` under the layer, and the refresh runs again when the store returns to `ok`. Check `ok` →
  a `connection_problem` refresh runs again **once** (a one-off drop); if that retry fails again while health
  still answers `200`, or any other error came first, the status becomes `anonymous` as today (a retry whose
  check ends `down` waits under the layer, paced by the 2 s health polls). 401 and 429 lead to `anonymous` at once, as today.
  So `loading` never outlives a check without the layer on screen, and the retry cannot loop.
- **Toasts**:
  - **While the store is `down`, no error toast at all** (`notifyError` returns early): the layer says it, and
    a database outage would otherwise raise an `internal_error` toast every 2 s per polling query.
  - **Queries**: the QueryCache `onError` skips `connection_problem` (the layer, or the reload after a check
    that ends `ok`, covers it). The skip lives there, not in the shared `notifyError`.
  - **Mutations and direct callers** (the MutationCache handler: door, light, refresh, saves; the
    `.catch(notifyError)` calls in `ProfilePage`, `LanguageMenu`, `ColorSchemeMenu`): `notifyError` shows
    `errors.connection_problem` ("Connection lost, try again", en/es/gl) for a `connection_problem` while the
    store is not `down`: the command may not have reached the platform and the user must know.
  - Every other error keeps its toast as today, including the app's own 502s.

## Scope

### Included

- Manifest, icons from the new logo, favicon, iOS metas, the asset generator config.
- Service worker: precache, navigation fallback (network failure, timeout, 502/503/504), immediate updates,
  update checks on resume; no `/api` handling.
- The new logo in the header and the sign-in page.
- The connection problem: suspicion, health check, grey layer over the kept page, retry every 2 s, recovery
  with query reset, cold start, no toast for it.
- Backend: `/icons/*`, types and cache headers, tests.
- Docs: platform user docs (install on Android and iOS, its own sign-in on iOS, what happens without
  connection, that a release reloads an open app), CHANGELOG.

### Not included

- Push notifications (Web Push, VAPID keys, subscriptions, sending from the backend): a later plan; this one
  leaves the worker and a badge icon ready.
- Any offline use: no cached data, no queued commands.
- An install button or prompt inside the app (the browser's own install is used).

## Affected areas

| Area | Impact |
|------|--------|
| `platform/frontend` | `vite-plugin-pwa`, `workbox-*`, `src/sw.js`, `pwa-assets.config.js`, `public/icons/*`, `index.html`, `main.jsx`, `BrandMark`, API client, connection store and layer, `AuthContext`, query client, i18n, tests; ESLint gets service-worker globals for `sw.js`; coverage excludes `sw.js` (like `main.jsx`, it cannot run under jsdom), its testable pieces live in plain modules |
| `platform/backend` | `spa.py` (`/icons/*`), tests for types, cache headers and CSP |
| `platform/e2e` | A second Playwright project for the PWA specs: `channel: 'chromium'` (the full Chromium already in the image; the default headless shell ignores the flag) with `--unsafely-treat-insecure-origin-as-secure=http://server:8000`, so the worker runs; the installability spec uses a persistent context in that project. The existing specs stay on the headless shell with `serviceWorkers: 'block'`, unchanged |
| `platform` docs | User docs (install, connection problem, updates), CHANGELOG |
| `devices/` | None |
| CI | None expected (the image build already runs `npm run build`; the e2e job runs the new specs) |

## Implementation order

> **Implemented** (2026-12-22, T042–T047, `feat/pwa`). Deviations: the connection layer is a native modal
> `<dialog>` (top layer, the browser's inertness) instead of a portal at `getDefaultZIndex('max')` with hand-set
> `inert`, plus a `window` key guard (Mantine closes its modals on an Esc heard there), its message on a solid
> card over a see-through grey backdrop; the recovery refetches a failed query that still shows data and resets
> the others (see "Recovery"); pages and admin sections keep their data or loader on a connection problem. The
> phone check (install, layer, update) is the user's, after the release is deployed.

1. Logo and icons: `source.svg`, `badge.svg`, `pwa-assets.config.js`, generated icons and favicon (generator in
   Docker); `BrandMark` with the logo.
2. Backend: `/icons/*`, types, cache headers, CSP test.
3. Manifest, service worker, registration and updates; `index.html` metas; lint and coverage settings.
4. Connection problem: suspicion (including the refresh), health check, store, layer, retry, recovery, cold
   start, toasts.
5. End-to-end specs (their own Chromium project), installability check, docs, CHANGELOG; installation on the user's phone.

## Testing strategy

- **Frontend unit tests** (Vitest):
  - suspicion: a rejected `fetch`, 502/503/504 with an HTML or empty body, an app JSON 500/503, a request
    pending over 5 s and the `offline` event each start one check; **502 with
    `{"error":{"code":"device_unreachable"}}` does not** (normal error, its toast); 4xx do not; the refresh
    path behaves the same; the health request itself never starts a check; `refetchQueries` cancelling an
    in-flight poll (an abort by its own signal) starts no check;
  - network mode: with the browser offline a query poll and a door mutation still call `fetch` (nothing
    paused), and a mutation that failed offline is not sent again when the browser comes back online;
  - the check: one failed request with `/api/health` answering `200` → the layer never shows; health
    rejected, timing out or answering 503 `database_unavailable` → `down`; concurrent suspicions make one check;
  - recovery after a short drop (check `ok`, never `down`): one rejected device poll, health `200` → the device
    stays on screen, never "Device not found", and polling goes on; the settings status alert does not linger;
    a hung first load is cancelled and started again;
  - the layer: shown while `down`, covers the page, the content underneath `inert` and still mounted (a typed
    value survives an outage); with a Mantine `Modal` open, the modal is covered and inert too; retries
    `/api/health` every 2 s; goes away on a `200`, not on a 503;
  - cold start: network down → the layer, never the sign-in page, and the session comes back after recovery;
    first refresh with a JSON 500 or 503 and health 503 → the layer, still `loading`; with health `200` →
    `anonymous`; 401 and 429 → `anonymous` at once; a refresh that keeps failing with a proxy 502 while health
    answers `200` is retried once, then `anonymous` (no loop);
  - toasts: no toast for a query's `connection_problem`; a mutation's (door command) `connection_problem` with
    the store not `down` shows "Connection lost, try again"; no toast at all while `down` (a polling query
    answering JSON 500 with health 503 raises none); the app's own 502s keep theirs;
  - `BrandMark` renders the logo.
- **Backend tests**: `/sw.js`, `/manifest.webmanifest` and `/icons/<file>` served with their types and
  `no-cache`; an unknown `/icons/x.png` is a 404 (not `index.html`); paths outside the folder refused; other
  paths fall back as before; CSP unchanged.
- **End-to-end** (Playwright on the production image, in the PWA project: full Chromium with the e2e origin
  treated as secure):
  - the manifest is linked and valid; its icons load as PNG;
  - the worker registers and controls the page;
  - with `/api` failing (aborted, and answering 502 HTML) the grey layer appears over the page and blocks
    clicks, and goes away when the API answers again;
  - one aborted request with `/api/health` still fine: no layer;
  - `context.setOffline(true)` on a device page: the layer appears; back online, it goes away and the door
    state reloads; a door tap made just before going offline is not replayed;
  - an app 502 (`device_unreachable` on a command to a simulator that does not answer) shows the toast, not
    the layer;
  - a page load while the server answers 502 for navigations (intercepted at the context level, which sees
    requests made by the worker; measured by the refuter on the pinned Playwright image) gets the app, not the
    proxy page; with `/api` also failing, the layer appears and the sign-in page never does (the cold start
    end to end);
  - no update spec: the e2e server serves one read-only build, and Playwright cannot route the browser's
    fetch of an updated worker script (its documented limitation). Updates are covered by unit tests and the
    user's check (below).
- **Unit tests of the worker pieces and the update wiring**: the navigation plugins (502/503/504 → precached
  shell, 200 kept as is), `update()` on visibility and hourly with rejections swallowed.
- **Installability**: Chrome's `Page.getInstallabilityErrors` (CDP) returns `[]` from a persistent context in the
  PWA project (an ordinary context always reports `in-incognito`); icons of 144 px or more required. Evidence
  on file. (Lighthouse no longer has a PWA audit, and since Chrome 108/112 a worker is not needed to install:
  here it serves the connection layer and the future push.)
- **The user**: install from https://nexus.naseira.es on the phone, open it standalone, see the connection
  layer with the app container stopped, and see a release arrive.

## Risks

- **An update reloads the page in the middle of an action** (user's choice: at once). A command already sent
  reaches the board; at worst its answer is not shown. Releases are rare and announced.
- **The proxy's error pages**: classified by body (not the app's JSON envelope), not by status alone.
- **A precached page answering for an API URL**: the navigation route is for navigations only, with `/api/`
  denied; a test checks `/api/...` never gets `index.html`.
- **iOS**: install only from Share → Add to Home Screen; separate sign-in from Safari; checked by the user if
  they use an iPhone.
- **Push later**: the same worker file and scope `/` take the push handlers; nothing to migrate.

## Refutation

Round 1 (refuter: REFUTED). Every objection was applied to the plan:

| # | Objection | Resolution |
|---|-----------|------------|
| O1 critical | 502/503/504 as "connection problem" would catch the app's own 502s (`device_unreachable`…) | Only a rejected `fetch` or a 5xx **without** the app's JSON envelope; recovery on a `200` from `/api/health`; unit tests pin both cases. User confirmed a board failure stays a toast |
| O2 high | `autoUpdate` with `injectManifest` needs `skipWaiting`/`clientsClaim`; the plugin reloads at once; a resumed app never checks | Both added (`workbox-core`); the user chose the immediate reload; `registration.update()` on visibility and hourly |
| O3 high | Proxy 502 shows Synology's page; no timeout; `precacheAndRoute` answers `/` from cache; no denylist | Navigation fallback also on 502/503/504, `networkTimeoutSeconds: 3`, `directoryIndex: null`, `denylist: [/^\/api\//]` |
| O4 high | e2e origin `http://server:8000` is not secure: no worker; `page.route` misses worker requests; no update test | Chromium flag for a secure origin; context-level interception; an update spec |
| O5 medium | Lighthouse has no PWA audit any more | CDP `Page.getInstallabilityErrors`; worker justified by the connection screen and push |
| O6 medium | Wrong preset; white padding; versions | `minimal2023Preset` with the dark background, committed config; plugin and generator 2.0.x; generator via `npx` in Docker |
| O7 medium | Cold start and session recovery unspecified | Status stays `loading`, refresh retried on recovery, classification inside `refreshOnce` |
| O8 low | Coverage, ESLint globals, virtual module, `sharp` | Coverage excludes `sw.js`; ESLint service-worker globals; virtual module only in `main.jsx`; generator not a dependency |
| O9 low | iOS separate cookies | In the install docs; the refresh session lasts 30 days of inactivity (`REFRESH_TOKEN_DAYS`) |

Round 2 (refuter: REFUTED, measured in Docker with the e2e Playwright image). Applied:

| # | Objection | Resolution |
|---|-----------|------------|
| R2-O1 high | `NetworkFirst` falls back to its runtime cache, not the precache, and caches pages (old HTML with removed scripts); its timeout does nothing without a cached copy | `NetworkOnly` with a 3 s timeout, `fetchDidSucceed` throwing on 502/503/504 and `handlerDidError` → `matchPrecache('/index.html')`; nothing cached at run time; plugins unit-tested |
| R2-O2 high | The headless shell ignores the secure-origin flag (no worker) | A PWA Playwright project with `channel: 'chromium'` and the flag; the other specs unchanged, workers blocked |
| R2-O3 medium | `getInstallabilityErrors` reports `in-incognito` in an ordinary context | A persistent context in the PWA project; icons of 144 px or more |
| R2-O4 medium | No working way to test an update end to end | No e2e update spec; unit tests of the update wiring and the user's check on the phone |
| R2-O5 low-medium | Non-connection errors of the first refresh could leave the app loading forever | Only `connection_problem` keeps `loading`; every other error leads to `anonymous` as today; unit test |
| R2-O6 low | The screen would not show on a cold start (no layout mounted) | Mounted above `<Routes>` inside `AuthProvider` |
| R2-O7 low | `update()` rejections; icons not precached by default; Vitest and the virtual module | Rejections caught; `globPatterns` with png, ico, svg; update wiring in a plain module |

Round 3 (refuter: REFUTED, measured in Docker). Applied, O2 with the user's answer (2026-12-22):

| # | Objection | Resolution |
|---|-----------|------------|
| R3-O1 medium-high | `npx` generator cannot resolve the config's `import` from `@vite-pwa/assets-generator/config` (`MODULE_NOT_FOUND`) | Config is a plain object with the preset written out (measured: six correct files); `make icons` holds the exact command |
| R3-O2 medium | One failed request would blank the app and unmount forms, the login step and in-flight commands; on recovery `DevicePage` shows "Device not found" and `SettingsPage` an error alert | User: a failure only starts asking `/api/health`, which decides; a grey layer over the kept page blocks interaction; health every 2 s; on recovery `connection_problem` queries are reset, the rest refetched; unit tests for a single failure and for the device page after recovery |
| R3-O3 low | The navigation-502 e2e spec expected the connection screen while `/api` still works | Asserts the app, not the proxy page; a second case also fails `/api` and asserts the layer and no sign-in page |

Round 4 (refuter: REFUTED, read from the installed TanStack Query 5.108.8 and Mantine 9 packages). Applied;
its one question (a lost command after a short drop: toast or silence) decided by Claude: a toast.

| # | Objection | Resolution |
|---|-----------|------------|
| R4-O1 high | TanStack's default `networkMode: 'online'` pauses queries and mutations offline without calling `fetch`: no suspicion, stale door state shown, a paused door command replayed later | `networkMode: 'always'` for queries and mutations; `offline` event is a suspicion; unit test (nothing paused, nothing replayed) and an e2e spec with `context.setOffline(true)` |
| R4-O2 high | After a short drop (check `ok`, never `down`) nothing is reset: "Device not found" and the stopped polls stay | Recovery runs on every check that ends `ok`; unit test for one failed device poll with health 200 |
| R4-O3 medium | Skipping every `connection_problem` toast leaves a failed door command with no feedback | Queries skip it; mutations show "Connection lost, try again" when not `down`; unit test |
| R4-O4 medium | Mantine modals, menus and dropdowns live in portals above a z-index 200 overlay and outside `#root`: still usable under the layer | Layer in its own portal at `getDefaultZIndex('max')`; every other child of `body` inert while `down`; unit test with an open `Modal` |
| R4-O5 low | A database outage answers JSON 500 on ordinary endpoints: no check, a red toast every 2 s, cold start to sign-in | App JSON 500/503 also start a check (health decides; the toast stays for a real 500); cold start waits for that check |
| R4-O6 low | Health fetch through the suspicion path could loop; `refetchQueries` does not restart a hung first load | Health uses a plain `fetch`; requests take TanStack's `signal`, so the reset cancels and restarts them |

Round 5 (refuter: REFUTED, four small points; round 4's fixes held). Applied:

| # | Objection | Resolution |
|---|-----------|------------|
| R5-O1 | With TanStack's `signal`, every query cancel (refetch, unmount, reset) aborts a `fetch` and would count as a suspicion; the signal in the shared refresh would fail every waiter | An abort by its own signal is no suspicion (rethrown, timer cleared); the signal reaches `send()` only; unit test |
| R5-O2 | A database outage still raised an `internal_error` toast every 2 s under the layer | No error toast at all while `down`; unit test |
| R5-O3 | The cold-start retry had no bound (proxy 502 on refresh, health 200) | One retry; failing again with health `200` → `anonymous`; unit test |
| R5-O4 | Skipping `connection_problem` inside the shared `notifyError` would also drop the mutation toast | The skip lives in the QueryCache `onError`; `notifyError` shows the mutation text |

Checked by the refuter and holding: the image's Python maps `.webmanifest`, `.js`, `.ico` and `.svg`
correctly; the CSP already allows the worker and the manifest; vite-plugin-pwa 2.0 supports Vite 8; the largest
chunk (~400 KB) is under Workbox's precache limit; `/api/health` needs no authentication.
