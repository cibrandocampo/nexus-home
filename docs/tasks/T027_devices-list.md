# T027 — Devices list for every user, catalogue under Devices

**Plan**: docs/plans/navigation-and-push.md (phase A) · **Depends on**: T023, T025, T026

## Context
The Dispositivos tab is now visible to every user (T025), but `DevicesPage` was built as an admin page:
a table with settings/remove menus and the LAN scan and add forms. Users must see the list and open each
device; scan, add and remove stay admin-only, and the firmware catalogue (`/devices/firmware`) is linked
from here for admins.

## Objective
`/devices` shows every device to users; admins additionally get scan, add, remove and the catalogue
link; the page has "Actualizar todo".

## Step 1 — The list
One row per device (a table on wide screens, stacked rows on narrow ones, as the page does today):
name (a link to `/devices/:id`, the whole row clickable through the link), `OnlineStatus`, firmware
version, IP (`state.wifi.ip`, or the host), signal (T026's RSSI word + bars). Sorted by name. Empty
state: users read "No devices yet"; admins also see the add/scan actions.

## Step 2 — Admin parts
Only for `user.role === 'admin'`: the scan section, the add dialog, the remove action (the existing
components and their API hooks in `devicesAdminApi.js`, unchanged), and a "Catálogo de firmware" link
to `/devices/firmware`. The row menu loses its "Settings" item (the device page has the settings now);
"Remove" stays. For users none of these render and no admin endpoint is called (`GET
/devices/scan-ranges` is admin-only: its query gets `enabled: isAdmin`).

## Step 3 — Refresh all
An "Actualizar todo" button using T026's `useRefreshAll`.

## Step 4 — i18n and tests
Keys in `en`, `es`, `gl`. Tests: user sees rows and links, no scan/add/remove and no admin request;
admin sees them; row link targets; empty states per role; refresh all.

## E2E kept green
This commit must leave `make e2e` passing (memory rule: E2E on any UI change). Update the specs this task breaks: `devices.spec.js` and `helpers.js` (add/scan/remove from `/devices`), in `platform/e2e/tests/`.

## DoD
1. From `platform/`: `make lint-frontend test-frontend build-frontend lint-e2e e2e` pass.
2. Dev stack: as a `user`, `/devices` lists both simulators with version, IP and signal, and opening a
   row lands on its page; as the admin, a scan with `{"ranges": ["<dev Docker subnet>"]}` (from `docker network inspect` of the dev stack's network; never the real LAN) finds the simulators and the catalogue link opens
   `/devices/firmware`.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | `make lint-frontend test-frontend build-frontend lint-e2e e2e` | `docs/tasks/evidence/T027/frontend-e2e.txt` | pass |
| 2 | List per role | screenshots user / admin | `docs/tasks/evidence/T027/{user,admin}.png` | as DoD 2 |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/pages/DevicesPage.{jsx,module.css,test.jsx}` | Modify |
| `platform/frontend/src/pages/admin/devicesAdminApi.js` | Modify (`enabled`) |
| `platform/frontend/src/i18n/{en,es,gl}.json` | Modify |
| `platform/e2e/tests/*` (the specs listed above) | Modify |

## Execution evidence
**Date**: 2026-12-14
**Files**:
- `platform/frontend/src/pages/DevicesPage.jsx` — the list for every role: columns Device, Status
  (`OnlineStatus`), Firmware, IP address (`state.wifi.ip`, else the host), WiFi signal (bars + word), sorted
  by name (`Intl.Collator`, numeric, case-insensitive); on narrow screens the facts go under the name
  (`hiddenFrom`/`visibleFrom="sm"`); the name's link covers the row; "Refresh all"; empty state per role;
  the row menu keeps only "Remove"; the scan-ranges query is `enabled` for admins only.
- `platform/frontend/src/pages/DevicesPage.module.css` — row-wide link, hover, menu cell above the link.
- `platform/frontend/src/devices/SignalValue.{jsx,module.css}` — moved out of `DevicePage.jsx` (now used by
  two pages), with a `brief` form (no dBm) for the list.
- `platform/frontend/src/pages/DevicePage.jsx` — uses the shared `SignalValue`.
- `platform/frontend/src/pages/admin/devicesAdminApi.js` — `useScanRanges(options)`.
- `platform/frontend/src/i18n/{en,es,gl}.json` — `adminDevices.noneUser`; `adminDevices.settings` removed
  (no longer used).
- `platform/frontend/src/pages/DevicesPage.test.jsx` — user list without admin parts or admin requests,
  user empty state, columns/sorting/fallbacks/narrow line, admin catalogue and menu, refresh all.
- `platform/e2e/tests/devices.spec.js` — the user checks the row's columns and opens the device by
  clicking the status cell (the row-wide link); `helpers.js` needed no change.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend test-frontend build-frontend lint-e2e` | `evidence/T027/frontend.txt`: 277 tests, coverage 99.91/97.44/100/100, build ok | PASS |
| 1 | `make e2e` | `evidence/T027/e2e.txt`: 23 passed | PASS |
| 2 | Dev stack per role, scan, catalogue, row click | `evidence/T027/list.txt` (script `list.mjs`), `user.png`, `user-phone.png`, `admin.png` | PASS |

### Decisions
- The dev network is `172.19.0.0/16` (65 536 addresses, over the scan limit of 1024): DoD 2 scans
  `172.19.0.0/24`, which holds both simulators (found: Garage A at .5, Garage B at .2, both "Added").
- The dev database also holds the bench board (`Garage`, 10.1.3.114, offline since 2026-12-10), registered
  earlier; it shows as offline in the screenshots and was left as it is.
- The user for DoD 2 is a throwaway `t027-user@example.com` the script creates through the admin API with
  a random password (not stored).
- The e2e row click uses `page.mouse.click` at the cell's centre: Playwright's `click()` refuses because the
  link sits on top, which is exactly what the row-wide link does.

## QA — APPROVED (round 1)

**Date**: 2026-12-14

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend lint-e2e` (ESLint, Prettier) | `docs/tasks/evidence/T027/qa/lint.txt` | PASS |
| 2 | `make test-frontend`: 23 files, 277 tests; coverage 99.91/97.44/100/100; `SignalValue.jsx` 100%, `DevicesPage.jsx` 100% lines (uncovered branches 297, 316 are scan code untouched by this task) | `docs/tasks/evidence/T027/qa/test-frontend.txt` | PASS |
| 3 | `make build-frontend` | `docs/tasks/evidence/T027/qa/build-frontend.txt` | PASS |
| 4 | `make e2e`: 23 passed (incl. `only administrators reach the device administration`, with the row columns and the status-cell click) | `docs/tasks/evidence/T027/qa/e2e.txt` | PASS |
| 5 | Full backend suite `make coverage-backend`: 747 passed, 99% | `docs/tasks/evidence/T027/qa/backend.txt` | PASS |
| 6 | Simulator suite `make test-simulator`: 116 passed, 99% | `docs/tasks/evidence/T027/qa/simulator.txt` | PASS |
| 7 | Firmware host tests (`devices/garage-iot-controller`, `make test`) | `docs/tasks/evidence/T027/qa/firmware-host.txt` | PASS |
| 8 | DoD 2, own script (`qa.mjs`) on the dev stack: user lists Garage A/B (2.0.6, 172.19.0.5/.2, Good) sorted by name, no add/menu/scan/catalogue, no `/api/devices/scan-ranges` request (direct call: 403); click on Garage B's firmware cell lands on `/devices/8`; Refresh all POSTs `/refresh` for all 3 devices; admin scan of `172.19.0.0/24` (dev network `nexus-dev_default`, 172.19.0.0/16) finds both simulators "Added"; catalogue link -> `/devices/firmware`; phone layout shows the facts under the name | `docs/tasks/evidence/T027/qa/dod2.txt`, `qa-user.png`, `qa-admin.png`, `qa-user-phone.png` | PASS |

### Observations (non-blocking)
- `SignalValue.{jsx,module.css}` and `DevicePage.jsx` are outside the task's Files table; the move is
  justified (shared by two pages) and covered by the existing DevicePage tests.
- Narrow screens: the `·` before the signal wraps with it onto its own line (`· Weak`), leaving a leading
  separator; cosmetic.
- `App.test.jsx > sends the old /admin/devices to /devices` now logs an act() warning for `DevicesPage`
  (the devices query moved to the page top); the test passes.
- QA created a throwaway `qa-t027-user@example.com` (role user, random unsaved password) in the dev database.

### Follow-up after QA
- QA noted act() warnings in `App.test.jsx`. They predate this task (77 in T026's run, 75 here), come
  from several providers (AuthProvider, AppShell, Tooltip) across the file, and fail nothing; left for a
  separate `/fix`.
