# T026 — One device page, dashboard card header and refresh buttons

**Plan**: docs/plans/navigation-and-push.md (phase A) · **Depends on**: T023, T025

## Context
A device has two pages today: `DevicePage` (`/devices/:id`: state, controls, an "about" list, any user)
and `DeviceSettingsPage` (after T025 at `/devices/:id/settings`: board settings form, `FirmwareSection`,
connection/token and restart, admins). The user wants one page for everyone, the admin parts inline and
only for admins, always-visible device information, and a clear "Actualizar" button (T023's
`POST /api/devices/{id}/refresh`). On the dashboard, the card only links to the device from its name,
which went unnoticed.

## Objective
`/devices/:id` is the only device page; `/devices/:id/settings` and `DeviceSettingsPage` are gone (the
old `/admin/devices/:id` redirect now targets `/devices/:id`); the dashboard card header opens it; the
device page, the dashboard and (in T027) the list can refresh boards on demand.

## Step 1 — Sections of `DevicePage` (top to bottom)
1. Header: name (`h1`), `OnlineStatus`, and an **Actualizar** button (`RefreshCw` icon + label,
   `loading` while the request runs; on success the answer replaces both query caches like `useCommand`
   does in `devices/devicesApi.js`; errors use the existing error toast/`DeviceErrorAlert`).
2. Controls: door and light (unchanged).
3. **Información** (everyone), a `dl` with, when present: online / last seen; uptime; firmware version
   (with `UpdateBadge` for admins); modem firmware; IP (`state.wifi.ip`) and the registered host when
   different; MAC (`device.mac`); network (`state.wifi.ssid` — absent until firmware 2.1.0, row hidden
   then); signal: a quality word from `state.wifi.rssi` (≥ −55 excellent, ≥ −67 good, ≥ −80 weak, below
   poor) plus the dBm, with a 4-bar icon; device id; reset reason (`device.reset_reason`). Put the RSSI
   mapping in `devices/format.js` with unit tests.
4. Recent history link (unchanged).
5. Only when `user.role === 'admin'`, the parts of `DeviceSettingsPage`, moved (not rewritten): **Ajustes**
   (settings form; `useDeviceSettings` gets `enabled: isAdmin`, so a user never calls the admin-only
   `GET /devices/{id}/settings`), **Firmware** (`FirmwareSection`), **Conexión y token**, **Reiniciar**
   last, styled as a danger zone. Each section has an `id` (`#firmware`, `#settings`) so links can jump
   to it.

Delete `pages/admin/DeviceSettingsPage.jsx` and its route; move its tests into `DevicePage.test.jsx`
(admin sees the sections, user does not and makes no settings request). Its back links
(`DeviceSettingsPage.jsx` "back" / "open") disappear with it. `FirmwareSection` links that pointed to the
settings page now point to `/devices/:id#firmware`. The redirect `/admin/devices/:id` → `/devices/:id`.

## Step 2 — Dashboard card (`devices/DeviceCard.jsx`)
The header row (name, `OnlineStatus`, a `ChevronRight` icon) is one `Link` to `/devices/:id` with the
device name as its accessible name; the controls below stay separate (no interactive element inside the
link). The admin update badge links to `/devices/:id#firmware`. Hover/focus styles on the header.

## Step 3 — Refresh all on the dashboard
`HomePage`: an "Actualizar todo" button next to the title that calls the refresh endpoint for every
device in parallel (one request per device; failures shown once, summarised: "2 of 3 updated").
A `useRefresh(device)` and `useRefreshAll(devices)` in `devices/devicesApi.js` hold the logic (T027
reuses them).

## Step 4 — i18n and tests
Keys in `en`, `es`, `gl` (`device.refresh`, `device.refreshAll`, `device.refreshed`, `device.fields.{mac,
network,signal,resetReason}`, `device.signal.{excellent,good,weak,poor}`, section titles). Tests:
sections per role, settings query disabled for users, refresh button (loading, success updates caches,
error), info rows hidden when absent, RSSI words at the boundaries, card header link and its accessible
name, refresh-all summary.

## E2E kept green
This commit must leave `make e2e` passing (memory rule: E2E on any UI change). Update the specs this task breaks: `devices.spec.js` and `helpers.js` (device settings flows now on `/devices/:id`), in `platform/e2e/tests/`.

## DoD
1. From `platform/`: `make lint-frontend test-frontend build-frontend lint-e2e e2e` pass.
2. `git grep -n "DeviceSettingsPage\|/devices/:id/settings" platform/frontend/src` prints nothing.
3. Dev stack in the browser: as the admin, `/devices/<sim-garage-a id>` shows the information (with
   signal) and every admin section; "Actualizar" refreshes; as a `user`-role account (create one in
   Settings → Usuarios or with the API), the same page shows the information and controls and no admin
   section, and the network tab shows no request to `/settings`.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | `make lint-frontend test-frontend build-frontend lint-e2e e2e` | `docs/tasks/evidence/T026/frontend-e2e.txt` | pass |
| 2 | Old page gone | `git grep` of DoD 2 | `docs/tasks/evidence/T026/grep.txt` | empty |
| 3 | Page per role | Playwright or browser screenshots, admin and user | `docs/tasks/evidence/T026/{admin,user}.png` | as DoD 3 |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/pages/DevicePage.{jsx,module.css,test.jsx}` | Modify |
| `platform/frontend/src/pages/admin/DeviceSettingsPage.{jsx,test.jsx}` | Delete (content moved) |
| `platform/frontend/src/pages/admin/FirmwareSection.*` | Move next to `DevicePage` or keep, links updated |
| `platform/frontend/src/devices/{DeviceCard.jsx,devicesApi.js,format.js,format.test.js}` | Modify |
| `platform/frontend/src/pages/HomePage.{jsx,test.jsx}` | Modify |
| `platform/frontend/src/App.jsx` | Modify (route and redirect) |
| `platform/frontend/src/i18n/{en,es,gl}.json` | Modify |
| `platform/e2e/tests/*` (the specs listed above) | Modify |

## Execution evidence
**Date**: 2026-12-10
**Files**:
- `platform/frontend/src/pages/DevicePage.jsx` — header (name, status, **Refresh**), controls, sensors,
  **Information** (last seen, uptime, firmware with the update badge for admins, WiFi module, IP,
  registered address when different, MAC, network, signal in words and bars, model, device id, last
  restart; each row only when known), history link, then the admin sections (lazy, admins only).
- `platform/frontend/src/pages/admin/DeviceAdmin.{jsx,test.jsx}` — `DeviceSettingsPage` renamed with
  `git mv` and cut down to its sections (`SettingsForm`, dialogs and `Actions` moved unchanged):
  `#settings`, `#firmware`, `#connection` (token), `#restart` last as the danger zone; jumps to the
  section a link's hash names once the sections load. Tests moved with it, rendered at `/devices/:id`.
- `platform/frontend/src/pages/admin/devicesAdminApi.js` — `useDeviceSettings(id, options)` (`enabled`).
- `platform/frontend/src/devices/Section.jsx` — `id` and `danger`.
- `platform/frontend/src/devices/{devicesApi.js,format.js,format.test.js}` — `useRefresh`,
  `useRefreshAll`, `signalQuality` (with boundary tests).
- `platform/frontend/src/devices/{DeviceCard.jsx,DeviceCard.module.css}` — the header is one link
  (name as its accessible name, status, chevron); the update badge links to `#firmware`.
- `platform/frontend/src/devices/RefreshAllButton.jsx`, `pages/HomePage.jsx` — "Refresh all" with the
  summary toast (T027 reuses the button).
- `platform/frontend/src/App.jsx` — `/devices/:id/settings` gone; `/admin/devices/:id` → `/devices/:id`.
- `platform/frontend/src/pages/DevicesPage.jsx` — names link to `/devices/:id`, the menu's
  "Settings" to `/devices/:id#settings`.
- `platform/frontend/src/i18n/{en,es,gl}.json` — new keys; `device.about` is Information;
  `adminDevices.board` is "Restart the device"; unused `adminDevices.{settingsTitle,back,open}` removed.
- E2E `tests/devices.spec.js`; garage `README.md` and `NEXT_SESSION.md` (where updates are installed).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend test-frontend build-frontend`: 276 tests, 99.91 % / 97.41 % / 100 % / 100 % | `docs/tasks/evidence/T026/frontend.txt` | PASS |
| 1 | `make lint-e2e e2e`: 23 passed | `docs/tasks/evidence/T026/e2e.txt` | PASS |
| 2 | `git grep "DeviceSettingsPage\|/devices/:id/settings" platform/frontend/src` | `docs/tasks/evidence/T026/grep.txt` | empty, PASS |
| 3 | Dev stack, sim-garage-a: admin sees Information (with signal) and every admin section, Refresh answers 200; `user@example.com` sees Door, Light, Sensors, Information only, 0 requests to `/settings` | `docs/tasks/evidence/T026/pages.{mjs,txt}`, `admin.png`, `user.png` | PASS |

### Decisions
- The admin sections' tests stay in `pages/admin/DeviceAdmin.test.jsx`, next to the module they test,
  rendered through `/devices/:id`; the role tests (admin sees them in order, a user sees none and makes no
  settings request, hash jump) are there too. `DevicePage.test.jsx` covers the rest of the page.
- The WiFi signal sensor is no longer listed under Sensors: Information shows it in words and dBm.
- The firmware update badge on the device page is for admins only, as the task says (it used to show to
  anyone); a user's page does not ask for `/firmware`.
- `useDeviceSettings` is `enabled` for admins only inside `DeviceAdmin`, and `DeviceAdmin` is lazy and
  rendered for admins only: a user neither downloads nor asks for it.
- A failed Refresh uses the query client's error toast (as commands do); Refresh all shows one summary
  ("2 of 3 devices updated.") instead of one toast per board.
- The restart section's title became "Restart the device" (it said "Device", ambiguous as the last
  section of a device page).

## QA — RETURNED (round 1)

**Date**: 2026-12-10

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend` (eslint, prettier) | `docs/tasks/evidence/T026/qa/lint-frontend.txt` | PASS |
| 2 | `make test-frontend`: 276 passed, 3 consecutive runs; new code 100 % lines (uncovered branches in `DevicePage.jsx` 32/55, `DeviceAdmin.jsx` are pre-existing lines) | `docs/tasks/evidence/T026/qa/test-frontend.txt`, `test-frontend-run2.txt`, `test-frontend-run3.txt` | PASS |
| 3 | `make build-frontend lint-e2e` (`DeviceAdmin` in its own chunk) | `docs/tasks/evidence/T026/qa/build-lint-e2e.txt` | PASS |
| 4 | `make e2e`: 23 passed | `docs/tasks/evidence/T026/qa/e2e.txt` | PASS |
| 5 | Full suites: `coverage-backend` 747 passed (99 %), `test-simulator` 116 passed, `lint-backend`, `lint-simulator`, garage firmware host tests | `docs/tasks/evidence/T026/qa/coverage-backend.txt`, `simulator-lints.txt`, `firmware-host-tests.txt` | PASS |
| 6 | DoD 2: `git grep "DeviceSettingsPage\|/devices/:id/settings" platform/frontend/src` empty | `docs/tasks/evidence/T026/qa/grep.txt` | PASS |
| 7 | DoD 3, dev stack: admin sees Information (signal "Good (-58 dBm)" with bars) and Settings, Firmware, Access token, Restart (last, red border); Refresh answers 200; `user@example.com` sees Door, Light, Sensors, Information only, 0 requests to `/settings` | `docs/tasks/evidence/T026/qa/pages.{mjs,txt}`, `admin.png`, `user.png` | PASS |
| 8 | Dashboard (390 px): card header is one link `/devices/<id>` named "Garage", no button inside, opens the page; Refresh all answers and toasts "2 of 3 devices updated."; `/admin/devices/<id>` lands on `/devices/<id>`; `/devices/<id>#firmware` scrolls the Firmware section to the top | `docs/tasks/evidence/T026/qa/pages.txt`, `dashboard.png` | PASS |
| 9 | Review: visual system (palette) | `platform/frontend/src/devices/RefreshAllButton.jsx:22`, `dashboard.png` | FAIL |
| 10 | Review: accessibility of the card header | `platform/frontend/src/devices/DeviceCard.jsx:34-49` | FAIL |

### Blockers
- **B1**: `platform/frontend/src/devices/RefreshAllButton.jsx:22` — the partial "Refresh all" toast uses
  `color: 'yellow'`. The `platform-frontend` skill (Visual system) says palette colours are `slate`, `red`,
  `teal` (and `gray`); "Mantine's other colours (yellow, blue…) are not tuned for this palette and are not
  used". It is the only `yellow` in `src/` (`grep -rn yellow platform/frontend/src`), and the amber bar
  shows in `docs/tasks/evidence/T026/qa/dashboard.png`. Use a palette colour (e.g. `red` when some failed,
  as the error toasts do, or `gray`) and assert it if the test can see it.
- **B2**: `platform/frontend/src/devices/DeviceCard.jsx:38` — `aria-label={device.name}` on the header link
  replaces the link's content for assistive technology, so the `OnlineStatus` text inside it ("Offline,
  last seen …") is no longer announced on the dashboard; before this change it was plain text in the card.
  That is the dashboard's only online/offline cue (WCAG 1.3.1, the skill's AA bar). Keep the name as the
  accessible name and expose the status, e.g. `aria-describedby` pointing at an `id` on the status text,
  with a test that the link's description holds the status (`toHaveAccessibleDescription`).

### Observations (non-blocking)
- `platform/frontend/src/components/BottomNav.test.jsx:36` still renders `/devices/5/settings`, a route that
  no longer exists (it now shows "Page not found" under the Devices tab). Drop or replace the case.
- `DeviceAdmin.test.jsx` "shows a user none of them…" waits a real 50 ms before asserting absence, and
  "jumps to the section…" restores `Element.prototype.scrollIntoView` outside a `try/finally` (a failure
  leaks the stub into later tests); `vi.spyOn(...).mockImplementation` with `mockRestore` in an
  `afterEach` is safer.
- "refreshes every device at once" asserts the toast and the requests but not that the cards show the
  answers (`Fresh 1`), so the list-cache write of `useRefreshAll` is covered but not asserted.
- `docs/tasks/evidence/T026/pages.mjs` hits a login loop if several full page loads follow one another
  quickly in one context (seen while extending it for QA; one load at a time is fine). Not an app issue
  found in normal use, only noted for whoever reuses the script.

### Round 2 (QA blockers)
- B1: a partial "Refresh all" toast is red (some boards did not answer), not yellow: the palette is
  slate, red, teal and gray.
- B2: the card header link is named by its heading (`aria-labelledby`) and described by the online
  status (`aria-describedby`, `OnlineStatus` takes an `id`); the dashboard test checks the description
  online and offline.
- Observations acted on: `/devices/5/settings` removed from `BottomNav.test.jsx`; the `scrollIntoView`
  stub is restored in `finally`; the user-role test no longer sleeps 50 ms (it waits for the page and its
  history link: the role check leaves the admin sections out in that same render, and the admin test proves those
  sections do render); "Refresh all" test checks the cards show the answers.
- Re-run: frontend 275 tests (one parametrised case fewer), 99.91 % / 97.41 % / 100 % / 100 %; e2e
  23 passed (`frontend.txt`, `e2e.txt`).

## QA — APPROVED (round 2)

**Date**: 2026-12-10

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Round-1 B1: the partial "Refresh all" toast is `red` (`RefreshAllButton.jsx:22`); no `yellow` left in `src/`; in the dev stack, with one refresh forced to 502, the toast reads "2 of 3 devices updated." and its bar is `var(--mantine-color-red-filled)` | `docs/tasks/evidence/T026/qa/r2/pages.txt`, `r2/grep.txt`, `r2/dashboard.png` | PASS |
| 2 | Round-1 B2: the header link is `aria-labelledby` its heading and `aria-describedby` the status; Chromium's accessibility tree gives name "Garage" / description "Offline, last seen Dec 10, 2026, 4:55 PM", "Garage A" / "Online", "Garage B" / "Online"; no button inside any header; `HomePage.test.jsx` asserts the description online and offline | `docs/tasks/evidence/T026/qa/r2/pages.txt`, `r2/qa.txt` | PASS |
| 3 | `make qa`: lint-backend, lint-frontend (eslint, prettier), lint-simulator, lint-e2e; coverage-backend 747 passed (99 %); test-frontend 275 passed, 99.91 % / 97.41 % / 100 % / 100 %; test-simulator 116 passed | `docs/tasks/evidence/T026/qa/r2/qa.txt` | PASS |
| 4 | `make build-frontend` (`DeviceAdmin` in its own chunk) | `docs/tasks/evidence/T026/qa/r2/build-frontend.txt` | PASS |
| 5 | `make e2e`: 23 passed | `docs/tasks/evidence/T026/qa/r2/e2e.txt` | PASS |
| 6 | Garage firmware host tests | `docs/tasks/evidence/T026/qa/r2/firmware-host-tests.txt` | PASS |
| 7 | DoD 2: `git grep "DeviceSettingsPage\|/devices/:id/settings" platform/frontend/src` empty; `/devices/5/settings` gone from `BottomNav.test.jsx` | `docs/tasks/evidence/T026/qa/r2/grep.txt` | PASS |
| 8 | DoD 3, dev stack: admin sees Information (signal "Good (-56 dBm)") and Settings, Firmware, Access token, Restart; Refresh answers 200; `user@example.com` sees Door, Light, Sensors, Information only, 0 requests to `/settings` | `docs/tasks/evidence/T026/qa/r2/pages.{mjs,txt}`, `admin.png`, `user.png` | PASS |
| 9 | Round-1 observations: `scrollIntoView` stub restored in `finally`; user-role test no longer sleeps; "Refresh all" test asserts the cards show the answers (`Fresh 1`, `Fresh 2`) | `platform/frontend/src/pages/admin/DeviceAdmin.test.jsx:300-340`, `HomePage.test.jsx` | PASS |

### Observations (non-blocking)
- `DeviceAdmin.test.jsx:314` says the history link "comes after where the admin sections would be", but
  `DevicePage.jsx:186-191` renders the history link before the admin block. The test is still sound (the
  admin block is gated synchronously on the role, so its absence is final at first render), only the
  comment and the matching line in "Round 2" are wrong.
- The unit test for the partial "Refresh all" checks the text, not the toast colour; the colour is
  verified in the browser (row 1).
