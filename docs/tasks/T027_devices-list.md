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
