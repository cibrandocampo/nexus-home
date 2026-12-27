---
name: platform-architecture
description: Architecture of the nexusHome platform (`platform/`) (FastAPI + PostgreSQL API, React SPA, one production image) and the checks to run before implementing a feature or fix. Use at the start of any feature or fix, before writing code.
---

# Architecture

Paths are relative to `platform/`; run `make` targets from there.

## The system

```
Browser ── React SPA (frontend/) ──fetch /api──► FastAPI app (backend/app) ──► PostgreSQL
                                                     │
                                                     └─ SMTP (Mailpit in dev/e2e)
```

- **One process, one image.** In production the FastAPI app also serves the built SPA (`app/spa.py`):
  `/api/*` is the API, `/assets/*` the hashed bundle, top-level build files (`sw.js`, `manifest.webmanifest`,
  favicon) and `/icons/*` the exact file (a miss is a JSON 404), every other GET falls back to `index.html`.
  In development Vite serves the SPA on :15173 and proxies `/api` to the backend on :18000.
- **One instance.** Rate limits (`core/ratelimit.py`), the clean-up task (`core/scheduler.py`), the device
  poller and its event bus (`devices/poller.py`, `devices/bus.py`) live
  in the process. Running several replicas needs a shared store first — raise it with the user.
- **Behind a reverse proxy** for HTTPS (Synology DSM). The app trusts forwarded addresses only from
  `TRUSTED_PROXIES`.

## Backend layout (`backend/app/`)

| Module | Holds |
|---|---|
| `main.py` | `create_app()`: settings check, logging, middleware (errors, security headers), routers, SPA |
| `core/` | cross-cutting: `config` (settings), `db` (engine, sessions, `Base`), `errors` (envelope, `AppError`), `security` (passwords, JWT), `ratelimit`, `scheduler`, `headers`, `logging`, `types` |
| `auth/` | `/api/auth`: login by code or password, `oidc` (`/api/auth/oidc`: the trip to the NAS and linking accounts), `service` (what every way in shares), refresh/logout, own profile; `sessions` (tokens), `otp`, `deps` (`current_user`, `require_role`), disposable domains |
| `oidc_core/` | the OpenID Connect protocol, shared with nudge: no framework, nothing of `app` |
| `users/` | `models.User`, `/api/users` admin API, `accounts` (states, what each sign-in method allows, the lock that keeps an administrator able to sign in), `service` (rules shared by endpoints), `access_router` (`/api/settings/access`, admin), `password_link` (the emailed link to choose a password), `bootstrap` (first admin), `restore_access` (a command: a link for an administrator who cannot get in) |
| `devices/` | `models.Device`, `/api/devices` (list/read for users; add/remove for admins), `client` (a board's `/api/v1`: one request at a time per host, raw UTF-8 bodies, `DeviceError`), `crypto` (device tokens at rest, Fernet with `DEVICE_TOKEN_KEY`), `drivers` (per device type: settings fields, firmware prefix), `scan` (discovery), `state` (the only writer of a board's state and boots: `boot_id`, `rev` and order of arrival, never clocks), `poller` (state polling, online/offline, restarts; `refresh` for `POST /api/devices/{id}/refresh`: a read now, shared by concurrent callers, limited like commands), `bus` (in-process events), `history` (collects the boards' logs: each entry once by `boot_id` and `seq`, with the date the board gave it), `events` (history queries; `/api/events` and `/api/devices/{id}/events`), `commands` (`POST /api/devices/{id}/entities/{entity}/{command}`, the `DeviceCommand` audit, who caused which event), `settings` (admin: the driver's settings, restart, token rotation and reveal, host or token by hand), `service`, `updating` (devices under a firmware update: the poller pauses, `client_for` answers 409); `network`, `network_router` (`/api/settings/devices`, admin: the networks to scan and the address for the boards, stored in `device_network`; `SCAN_RANGES` and `DEVICE_BASE_URL` only fill it once) |
| `firmware/` | `models.FirmwareFile` (a release or an upload, its content in `data`, never loaded with the row; `test` for pre-releases and uploads), `ota` (the board's .ota format), `versions` (semver order, hash), `sync` (GitHub releases `<type>-v<version>`: SHA256SUMS and .ota checked, ETag), `service`, `/api/firmware` (admins: list, sync, upload, remove an upload); `updates` (`/api/devices/{pk}/firmware`: Home Assistant's `update` entity, and installs: one background task per update, `FirmwareUpdate` records, `UpdateStarted`/`UpdateFinished` on the bus), `download` (ticketed file for the board), `limits` (upload body cap); `core/scheduler.py` checks GitHub every `FIRMWARE_CHECK_HOURS` |
| `system.py` | `/api/system/status` (user+): version, start time, device counts, the firmware catalogue's last GitHub check (`firmware.models.FirmwareSync`, written by `firmware.service.run_sync` for the scheduler and admins alike), and how many boards push or fail to. No configuration: that is `/api/settings/*` (admins) |
| `emails/` | Jinja2 templates per language (`templates/<name>/<lang>.*`), `sender`; `settings` (the stored mail server), `router` (`/api/settings/email`, admin: read, save, test) |
| `models.py` | imports every model module for Alembic |

A feature is a package like `auth/` or `users/`: `models.py`, `schemas.py` (Pydantic in/out),
`router.py` (HTTP only: parse, call, answer), `service.py` when rules are shared or non-trivial. No
repositories or use-case classes: SQLAlchemy sessions are used directly in services. Add layers only
when a real need appears, and ask first.

## Frontend layout (`frontend/src/`)

| Path | Holds |
|---|---|
| `App.jsx` | routes and their guards (`AnonymousOnly`, `RequireSession`, `RequireRole`); lazy pages |
| `api/` | `client.js` (fetch wrapper, token, refresh), `queryClient.js` (TanStack Query, error toasts) |
| `auth/` | `AuthContext` (session state and actions), `useAuth`, route guards, `sso` (results of the trip to the NAS) |
| `pages/` | one component per route (`admin/` for the parts only admins use), with their tests |
| `devices/` | device UI shared by pages (card, controls, status, signal), `devicesApi.js`, `historyApi.js`, formats |
| `firmware/` | `firmwareApi.js`, update badge, version and result helpers |
| `system/` | `systemApi.js` (`GET /system/status`, the Settings page) |
| `components/` | shell (`AppLayout`, `AuthLayout`, `BottomNav`), menus, brand |
| `i18n/` | `en.json`, `es.json`, `gl.json` (same keys), detection |
| `theme.js`, `styles/base.css` | Mantine theme and the few global rules (see platform-frontend) |

## Auth model (summary — details in the platform-security skill)

Access token (JWT, 15 min) in memory, sent as `Authorization: Bearer`; refresh token (opaque, rotated)
in an HttpOnly SameSite=Strict cookie on `/api/auth`. Roles: `user` and `admin` (an account
that waits for approval has no session), checked with `require_role(...)` on the server and `RequireRole` in the UI (UI checks are
convenience only).

## Before implementing — checklist

- [ ] I know which package the code belongs to; routers only do HTTP, rules live in services.
- [ ] I searched for an existing helper (`core/`, `users/service.py`, `api/client.js`, components).
- [ ] Concurrency: any read-modify-write on a user or token takes the row lock in the existing order
      (user row first, then tokens) — see platform-backend.
- [ ] Every new endpoint has a role check, an error code in the envelope and a test per error.
- [ ] Every new UI string exists in the three languages.
- [ ] Nothing here assumes more than one app instance, or I raised it.
- [ ] No abstraction without a second real use (YAGNI); functions over 30 lines get split.

## Red flags — stop and discuss

Business rules in a router or a React component; a new global state store; a background job outside
`core/scheduler.py` and `devices/poller.py`; a second database or cache; storing tokens in `localStorage`; disabling a security
header or CSP rule to make something work.

Document significant decisions in the plan or task file.
