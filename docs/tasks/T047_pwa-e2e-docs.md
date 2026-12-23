# T047 — PWA end-to-end specs, installability, docs and the user's check

**Plan**: docs/plans/pwa.md · **Depends on**: T044, T046

## Context
T042–T046 make the platform installable and handle the platform being unreachable. The e2e suite
(`platform/e2e`, Playwright 1.66.1 in `mcr.microsoft.com/playwright:v1.66.1-noble`, against the production image
at `http://server:8000`) runs on the default headless shell, where `http://server:8000` is not a secure origin
and no service worker runs. The refuter measured (round 2 and 3): the headless shell ignores
`--unsafely-treat-insecure-origin-as-secure`; the full Chromium in the image (`channel: 'chromium'`) honours it;
context-level interception sees the navigation the worker fetches; `page.route`/`context.route` catch `/api`
requests the worker does not answer (abort → "Failed to fetch", a 502 HTML body gets through);
`Page.getInstallabilityErrors` reports `in-incognito` in an ordinary context, so the installability check needs
a persistent context. Playwright cannot route the browser's fetch of an updated worker script: no update spec.

## Objective
A second Playwright project runs the PWA specs with a worker; the existing specs are unchanged and run with
service workers blocked; the platform docs explain installing the app and what happens without connection;
the CHANGELOG lists the feature; the user installs it on the phone.

## Step 1 — Playwright projects (`platform/e2e/playwright.config.js`)
- Existing project `chromium`: add `serviceWorkers: 'block'` and `testIgnore: /pwa\/.*\.spec\.js/`.
- New project `pwa`: `testMatch: /pwa\/.*\.spec\.js/`, `use: { ...devices['Desktop Chrome'], channel:
  'chromium', launchOptions: { args: ['--unsafely-treat-insecure-origin-as-secure=http://server:8000'] } }`
  (take the origin from `BASE_URL`), and `dependencies: ['chromium']`: the connection spec needs the simulator
  board `garage-e2e001` already added, which only `devices.spec.js` ("scans the network and adds both boards")
  does; the dependency runs the `chromium` project first, also with `--project pwa`. Say so in a comment.
  Workers stay 1.

## Step 2 — Specs (`platform/e2e/tests/pwa/`)
Use the helpers in `tests/helpers.js` (`loginAsAdmin`...) and the simulator hooks as `devices.spec.js` does.
- `install.spec.js`:
  - the page links `manifest.webmanifest`; it parses with name `nexusHome`, `display: standalone`, the four
    icons; each icon answers `image/png` with its size;
  - the worker registers and controls the page (`navigator.serviceWorker.controller` set after a reload);
  - with the worker in control, `page.goto('/api/nope')` gets the JSON 404 envelope, never the precached shell,
    also while navigations are routed to 502 (the plan's risk "a precached page answering for an API URL");
  - installability: `chromium.launchPersistentContext` (temporary profile dir) with `channel: 'chromium'` (the
    headless shell ignores the secure-origin flag) and the same args, open the app,
    wait for the worker, CDP `Page.getInstallabilityErrors` → `[]`; write the result to
    `artifacts/installability.json` as evidence.
- `connection.spec.js` (each case signed in on a device page with the simulator `garage-e2e001`):
  - `/api/**` aborted via `context.route` → the layer (`role=alertdialog`, the title) appears over the page and a
    click on the door button does nothing (no request sent); unroute → the layer goes and the door state shows;
  - the same with `/api/**` answering 502 `text/html` "Bad Gateway";
  - one aborted request (route only the next device poll once) with `/api/health` fine → the layer never
    appears (wait past the check);
  - `context.setOffline(true)` → the layer; `setOffline(false)` → gone, state reloaded; a door tap made right
    before going offline is not replayed after coming back (simulator `/sim/status` command count unchanged);
  - an app 502: the simulator's `offline` hook, then a door command → the `device_unreachable` toast, never the
    layer;
  - page load with navigations answering 502 HTML (context route on `request.isNavigationRequest()`) → the app
    is served (from the precache), not the "Bad Gateway" page; with `/api/**` also aborted → the layer appears
    and the sign-in page never does (the cold start end to end).
- `make lint-e2e` must pass (Prettier on the e2e folder).

## Step 3 — Docs
- `platform/docs/install-app.md` (new, user docs): install on Android (Chrome menu → Install app) and iOS
  (Safari → Share → Add to Home Screen; the installed app has its own sign-in, separate from Safari; the refresh
  session lasts 30 days of inactivity); what happens without connection (the grey layer, nothing can be changed,
  it comes back by itself, a command sent during a short drop says "Connection lost"); a new release reloads an
  open app by itself; regenerating icons with `make icons`.
- `platform/README.md`: one line in "What it does" linking the new page.
- `platform/CHANGELOG.md`, `## Unreleased` → `### Added`: installable app (manifest, icons, service worker,
  immediate updates), the connection layer, the new logo; `### Changed`: the header mark.
- Skills that describe what changed: `platform-frontend` (the connection store, the layer, `networkMode:
  'always'`, `signal` in `queryFn`, the `pwa/` modules and `sw.js`), `platform-ci`/`dev-workflow` only if a
  target or job changed (the `pwa` e2e project).

## DoD
1. From `platform/`: `make lint-e2e` and `make e2e` pass, both projects listed in the report.
2. `artifacts/installability.json` holds `[]`.
3. `make lint` passes (docs-only files untouched by linters are fine).
4. **User (hardware/phone, not Claude)**: after the release is deployed to https://nexus.naseira.es, install the
   app on the phone, open it standalone, see the layer with the app container stopped and the app back when it
   starts, and see a later release reload the open app. Recorded in the task when the user reports it.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | e2e both projects | `make lint-e2e && make e2e` | `docs/tasks/evidence/T047/e2e.txt` | pass, `pwa` and `chromium` projects ran |
| 2 | Installability | `cat e2e/artifacts/installability.json` | `docs/tasks/evidence/T047/installability.json` | `[]` |
| 3 | Lint | `make lint` | `docs/tasks/evidence/T047/lint.txt` | pass |
| 4 | Phone (user) | user's report | `docs/tasks/evidence/T047/phone.md` | installed, layer seen, update seen |

## Files
| File | Action |
|------|--------|
| `platform/e2e/playwright.config.js` | Modify |
| `platform/e2e/tests/pwa/{install.spec.js,connection.spec.js}` | Create |
| `platform/docs/install-app.md` | Create |
| `platform/README.md`, `platform/CHANGELOG.md` | Modify |
| `.claude/skills/platform-frontend/SKILL.md` (and others only if changed) | Modify |

## Execution evidence
**Date**: 2026-12-22
**Files**:
- `platform/e2e/playwright.config.js` — project `chromium` blocks service workers and ignores `tests/pwa/`; new
  project `pwa` (`tests/pwa/`, full Chromium, the secure-origin flag for `BASE_URL`'s origin, `dependencies:
  ['chromium']`); `PWA_BROWSER` exported for the persistent context of the installability check.
- `platform/e2e/tests/pwa/install.spec.js` — manifest (name, standalone, four icons, each `image/png` at its
  size read from the PNG header); the worker controls the page; `/api/nope` gets the JSON 404 and, with
  navigations routed to a 502 page, that page — never the cached app; installability in a persistent profile
  via CDP → `artifacts/installability.json`.
- `platform/e2e/tests/pwa/connection.spec.js` — on the device page of E2E Garage: every `/api` request aborted,
  then answered 502 HTML → the layer, the door button unreachable (no request sent), gone after unroute with
  the door state; one aborted device poll (asserted to happen) with health fine → no layer; a door command
  held in flight, then `setOffline(true)` → the layer, back online → gone and the board's door-command count
  unchanged (not resent); the simulator's `offline` hook and a light command → "The device did not answer",
  no layer; navigations answering 502 → the cached app; with `/api` aborted too → the layer, the sign-in page
  never seen, then signed in again after unroute.
- `platform/docs/install-app.md` — new: install on Android, iOS, desktop; separate iOS session (30 days without
  use); without connection; updates; icons.
- `platform/README.md`, `platform/CHANGELOG.md` (Unreleased: Added / Changed).
- `.claude/skills/platform-frontend/SKILL.md` (the installed app, `sw.js`, `pwa/`), `.claude/skills/dev-workflow/SKILL.md`
  (the two e2e projects).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-e2e` and `make e2e` (twice) | `docs/tasks/evidence/T047/e2e-run1.txt`, `e2e.txt` | PASS both: 43 passed, 33 `[chromium]` + 10 `[pwa]` |
| 2 | Installability | `docs/tasks/evidence/T047/installability.json` | PASS: `[]` |
| 3 | `make lint` | `docs/tasks/evidence/T047/lint.txt` | PASS |
| 4 | Phone (user) | `docs/tasks/evidence/T047/phone.md` | PASS (user, 2026-12-23, platform-v1.2.0 on the NAS: "works correctly") |

### Decisions
- The layer is found by `role=dialog` (a native modal dialog, T046), not `alertdialog` as the task wrote.
- The "app 502" case uses a light command (the door would need a confirmation and the simulator's door state
  after it); the message is the same `device_unreachable` one.
- `docs/install-app.md` says a new release reloads the open app at once (a half-filled form is lost): that is
  the immediate update the plan chose.

## QA — APPROVED (round 1)

**Date**: 2026-12-22

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-e2e` | `docs/tasks/evidence/T047/qa/lint-e2e.txt` | PASS |
| 2 | `make e2e`: 43 passed, 33 `[chromium]` + 10 `[pwa]` (6 connection, 4 install), exit 0 | `docs/tasks/evidence/T047/qa/e2e.txt` | PASS |
| 3 | Installability (file removed before the run, regenerated by it) | `docs/tasks/evidence/T047/qa/installability.json` | PASS: `[]` |
| 4 | `make lint` (backend, frontend, simulator, e2e) | `docs/tasks/evidence/T047/qa/lint.txt` | PASS |
| 5 | Full platform unit suites `make test`: backend 871 passed (99 %), frontend 390 passed, simulator 158 passed (99 %) | `docs/tasks/evidence/T047/qa/test.txt` | PASS |
| 6 | Firmware host tests (garage-iot-controller, untouched) | `docs/tasks/evidence/T047/qa/firmware-test.txt` | PASS |
| 7 | Docs checked against the code: retry 2 s (`RETRY_MS`), update check hourly (`UPDATE_EVERY_MS`), 30-day sliding session (`refresh_token_days`, renewed on rotation), toast texts (`en.json`), `make icons` | review | PASS |
| 8 | Phone install, layer and update on https://nexus.naseira.es (DoD 4) | `docs/tasks/evidence/T047/phone.md` | PASS (user, 2026-12-23) |

### Observations (non-blocking)
- The layer is matched as `role=dialog` (native modal `<dialog>` from T046), not `alertdialog` as Step 2 wrote; recorded as a decision, consistent with the component.
- The "app 502" case uses a light command instead of a door command; same `device_unreachable` message. Recorded as a decision.
- The `/api/nope` 502 case routes only `/api/` navigations to 502 (not every navigation); it still proves the worker never answers an API address with the cached shell.
- Negative assertions ("never shows the layer", "never the sign-in page", "not resent") use short fixed waits (1–3 s), as `push.spec.js` already does; acceptable for proving an absence.
- No CI workflow change was needed: `make e2e` runs both projects.
