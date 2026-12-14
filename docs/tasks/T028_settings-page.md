# T028 — Settings page: platform status and users

**Plan**: docs/plans/navigation-and-push.md (phase A) · **Depends on**: T024, T025

## Context
The Ajustes tab (`/settings`, minimal since T025) shows the platform's status to every user and, for
admins, gives access to user management (`/settings/users`, the moved `UsersPage`). The data comes from
T024's `GET /api/system/status`.

## Objective
`/settings` shows the status block for users and admins, the admin details and a "Usuarios" entry for
admins.

## Step 1 — Status block
A `useSystemStatus()` query (`refetchInterval` 30 s, refetch on open). A card "Estado de la plataforma"
with a `dl`:
- Versión (`version`) and en marcha desde (`started_at`, relative + absolute in the user's time zone,
  with the helpers in `devices/format.js`);
- Dispositivos: "2 de 2 online"; seguimiento: "consulta cada 2 s" (`poll_interval_s`) — phase B adds
  push;
- Firmware: last check (relative time), result (OK / the error code translated:
  `github_unreachable`, `sync_failed`, anything else "error"), latest version (`firmware.latest.garage`, T024), or
  "Never checked".
- Admins, a second group "Servicios": email configured (yes/no), scan ranges, `DEVICE_BASE_URL` (or
  "Not set — firmware updates unavailable").

## Step 2 — Users
Admins see a card "Usuarios" with a short text and a link button to `/settings/users`. `UsersPage` gets
a back link to `/settings`.

## Step 3 — i18n and tests
Keys in `en`, `es`, `gl`. Tests: user sees the status without "Servicios" or "Usuarios"; admin sees all;
firmware states (never, ok, each error); `none` role cannot reach `/settings` (guard).

## E2E kept green
This commit must leave `make e2e` passing (memory rule: E2E on any UI change). Update the specs this task breaks: `admin.spec.js` and `helpers.js` (users under `/settings/users`), in `platform/e2e/tests/`.

## DoD
1. From `platform/`: `make lint-frontend test-frontend build-frontend lint-e2e e2e` pass.
2. Dev stack: user and admin screenshots of `/settings` match Step 1/2.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | `make lint-frontend test-frontend build-frontend lint-e2e e2e` | `docs/tasks/evidence/T028/frontend-e2e.txt` | pass |
| 2 | Page per role | screenshots | `docs/tasks/evidence/T028/{user,admin}.png` | as DoD 2 |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/pages/SettingsPage.{jsx,module.css,test.jsx}` | Create / modify |
| `platform/frontend/src/system/systemApi.js` | Create |
| `platform/frontend/src/pages/UsersPage.jsx` | Modify (back link) |
| `platform/frontend/src/i18n/{en,es,gl}.json` | Modify |
| `platform/e2e/tests/*` (the specs listed above) | Modify |

## Execution evidence
**Date**: 2026-12-14
**Files**:
- `platform/frontend/src/system/systemApi.js` — `useSystemStatus()` (30 s interval, refetch on every visit).
- `platform/frontend/src/pages/SettingsPage.{jsx,module.css}` — "Platform status" for every user
  (version, running since, devices online, polling, last firmware check and result, latest release per
  device type); admins: "Services" (email, scanned networks, firmware download address) and "Users"
  with "Manage users" to `/settings/users`.
- `platform/frontend/src/devices/format.{js,test.js}` — `formatAgo` (Intl.RelativeTimeFormat, largest unit).
- `platform/frontend/src/pages/UsersPage.jsx` — "Back to settings".
- `platform/frontend/src/test/server.js` — `systemStatus()` and a default handler for `/api/system/status`.
- `platform/frontend/src/pages/SettingsPage.test.jsx` — per role, unconfigured services, never checked,
  each check error, loading + Spanish, `none` role guard, the users page's back link.
- `platform/frontend/src/i18n/{en,es,gl}.json` — `settings.*`, `users.backToSettings`.
- `platform/e2e/tests/admin.spec.js` — admin: Settings → status, services, Manage users, back.
  `devices.spec.js` — user: status without services or users. `helpers.js` already used `/settings/users` (T025).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend test-frontend build-frontend lint-e2e` | `evidence/T028/frontend.txt`: 290 tests, coverage 99.91/97.53/100/100, build ok | PASS |
| 1 | `make e2e` | `evidence/T028/e2e.txt`: 24 passed | PASS |
| 2 | Page per role (dev stack) | `evidence/T028/settings.txt` (script `settings.mjs`), `admin.png`, `user.png`, `user-phone.png` | PASS |

### Decisions
- Times read "Dec 14, 2026, 3:01 PM (41 minutes ago)": the absolute time in the user's zone and the
  relative one from `Intl.RelativeTimeFormat` (translated by the browser, no new keys).
- Firmware check errors: `github_unreachable` and `sync_failed` translated, anything else (or none) "Error".
- "Latest release" gets one row per device type in `firmware.latest`, named with `firmware.types.*`.
- Email "Not configured" says only that: whether codes still reach anyone depends on the deployment.
- `started_at` null (only before the lifespan runs) hides its row rather than showing a placeholder.

## QA — APPROVED (round 1)

**Date**: 2026-12-14

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend lint-e2e` (eslint, prettier) | `docs/tasks/evidence/T028/qa/lint.txt` | PASS |
| 2 | `make test-frontend`: 290 passed; SettingsPage.jsx, systemApi.js, format.js 100 % all columns; UsersPage.jsx line 198 branch is pre-existing (was 195) | `docs/tasks/evidence/T028/qa/test-frontend.txt` | PASS |
| 3 | `make build-frontend` | `docs/tasks/evidence/T028/qa/build-frontend.txt` | PASS |
| 4 | `make e2e`: 24 passed, including the new admin settings spec and the user check in devices.spec.js | `docs/tasks/evidence/T028/qa/e2e.txt` | PASS |
| 5 | Full suites: `make coverage-backend` (747 passed, 99 %), `make test-simulator` (116 passed), garage firmware host tests | `docs/tasks/evidence/T028/qa/{backend,simulator,firmware-host}.txt` | PASS |
| 6 | Dev stack, admin: status + Services + Users; Manage users goes to `/settings/users`, Back goes to `/settings`; API returns `admin` | `docs/tasks/evidence/T028/qa/settings.txt`, `admin.png` (script `settings-qa.mjs`) | PASS |
| 7 | Dev stack, user (qa-t027-user): status only, no Services, no Manage users; API returns `admin: null`; `/settings/users` shows "Page not found"; phone layout wraps cleanly | `docs/tasks/evidence/T028/qa/settings.txt`, `user.png`, `user-phone.png` | PASS |

### Observations (non-blocking)
- `SettingsPage.jsx`: if `/api/system/status` fails, the page keeps the Loader and the global query
  handler shows a toast. With `refetchInterval` 30 s, a lasting failure brings a new toast every 30 s.
  This follows the project convention (`queryClient.js`), but an inline error state with
  `meta: { handlesErrors: true }` would be clearer. The error path also has no test.
- The `platform-architecture` frontend layout table does not list `system/` (it does not list `devices/`
  either). Add both in T029's docs pass.
- `user.png` shows the bottom bar while its indicator is still moving (the screenshot was taken during
  the animation). This is cosmetic and only affects the evidence.
