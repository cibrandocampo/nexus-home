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
