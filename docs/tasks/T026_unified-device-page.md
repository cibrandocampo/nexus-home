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
