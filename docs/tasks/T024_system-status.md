# T024 — Firmware sync status and `GET /api/system/status`

**Plan**: docs/plans/navigation-and-push.md (phase A) · **Depends on**: none

## Context
The new Ajustes tab shows a platform status block to every user (and more to admins). The data mostly
exists in memory or in settings; the one thing not kept anywhere is the last GitHub firmware check:
`sync_firmware()` in `app/core/scheduler.py` runs every `FIRMWARE_CHECK_HOURS` and only logs a warning
when GitHub fails. The status must survive restarts, so it goes to the database.

## Objective
The firmware sync records its last attempt; `GET /api/system/status` answers the status block, with the
admin-only fields only for admins.

## Step 1 — Record the firmware sync
- A small table `system_status` (one row per key) or a single-row table `firmware_sync_status` with:
  `checked_at` (timestamptz), `ok` (bool), `error` (short code or null, e.g. `github_unreachable`,
  `github_rate_limited`, `bad_answer`; never the exception text), `latest_version` (newest stable
  release of the garage type after the sync, or null). Alembic migration
  (`make db-revision m="firmware sync status"`, then edit as the existing migrations do).
- Write it at the end of every sync attempt: the scheduled one (`scheduler.sync_firmware`) and the
  admin-triggered one (`POST /api/firmware/sync` in `app/firmware/router.py`, if that is how the manual
  sync is exposed — read the module first). A failure keeps the previous `latest_version`.

## Step 2 — Process start time
`app/main.py` lifespan stores the start time (UTC) once (e.g. `app.state.started_at` or a module
variable in a new `app/system.py`).

## Step 3 — The endpoint
New module `app/system.py` (router `prefix="/system"`, included like the other routers), `GET
/api/system/status`, `RequireUser`:

```json
{
  "version": "<APP_VERSION>",
  "started_at": "<iso>",
  "devices": {"total": 2, "online": 2, "push": 0},
  "poll_interval_s": 2.0,
  "firmware": {"checked_at": "<iso>|null", "ok": true, "error": null, "latest_version": "2.0.6"}
}
```

`devices.push` is 0 in phase A (phase B fills it); keep the key so the frontend does not change later.
Admins also get `"admin": {"email_configured": bool, "scan_ranges": ["10.1.2.0/23"],
"device_base_url": "http://…"|null}`. `email_configured` is true when `SMTP_HOST` is set to something
other than the default `localhost` **or** the app runs the dev Mailpit — use: `smtp_host` not empty and
not `localhost`. No database field (it could never say "error": authentication already needs the
database). Never expose secrets.

## Step 4 — Tests (`tests/test_system_status.py`)
Roles (anonymous 401, `none` 403, user without `admin`, admin with it); device counts with online and
offline devices; firmware block before any sync (nulls), after a good sync, after a failed one (error
code, `latest_version` kept); the scheduler and the manual sync both write it; `started_at` set.

## DoD
1. From `platform/`: `make lint-backend coverage-backend` pass, coverage ≥ the threshold.
2. `make db-migrate` applies the migration on the dev database; `curl` as a user and as the admin shows
   the two shapes.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and tests | `make lint-backend coverage-backend` | `docs/tasks/evidence/T024/backend.txt` | pass |
| 2 | Status per role | `curl` user / admin on the dev stack | `docs/tasks/evidence/T024/status.txt` | `admin` block only for the admin |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/system.py` | Create |
| `platform/backend/app/main.py` | Modify (router, start time) |
| `platform/backend/app/core/scheduler.py`, `app/firmware/{sync,router,models}.py` | Modify |
| `platform/backend/alembic/versions/<date>_firmware_sync_status.py` | Create |
| `platform/backend/tests/test_system_status.py` | Create |
| `.claude/skills/platform-api/SKILL.md` | Modify |
