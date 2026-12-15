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

## Execution evidence
**Date**: 2026-12-10
**Files**:
- `platform/backend/app/firmware/models.py` — `FirmwareSync` (one row, id 1: `checked_at`, `ok`, `error`).
- `platform/backend/alembic/versions/20261210_1804c5f3d8b8_firmware_sync_status.py` — the table.
- `platform/backend/app/firmware/service.py` — `run_sync` records every attempt it runs (the scheduler
  and `POST /api/firmware/sync` both go through it): `ok`, or the error's code (`github_unreachable`), or
  `sync_failed` for anything without a code (never the exception text); a refused concurrent sync
  (`sync_in_progress`) records nothing. `last_sync()`.
- `platform/backend/app/system.py` — `GET /api/system/status` and `mark_started()`.
- `platform/backend/app/main.py` — the router, `mark_started()` in the lifespan.
- `platform/backend/tests/test_system_status.py` (7 tests + parametrised), `tests/test_firmware_catalogue.py`
  (5 tests on the recorded check), `tests/test_devices_refresh.py` (one test for the cancelled shared
  read: the T023 branch left uncovered).
- `.claude/skills/platform-architecture/SKILL.md` — `system.py` in the module table.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend coverage-backend`: 746 passed, 99 % (only `core/config.py` 121-122 missed, as before) | `docs/tasks/evidence/T024/backend.txt` | PASS |
| 2 | `make db-migrate` on the dev database (884d289e7b97 → 1804c5f3d8b8); status as the dev `user@example.com` (no `admin` block), as the admin (with it), anonymous 401 | `docs/tasks/evidence/T024/status.txt` | PASS |

### Decisions
- `latest_version` is not stored with the check: `firmware.latest` (device type → newest stable
  release) is computed from the catalogue on each request with the existing `latest_release()`, so it
  also follows releases removed or added outside a sync. The task's single `latest_version` became a
  map by device type (one type today, `garage`); T028 reads `latest.garage`.
- Error codes are the ones the sync really raises: `github_unreachable` (GitHub down, 5xx, not JSON,
  not a list — the rate-limited answer included) and `sync_failed`; the task's
  `github_rate_limited` / `bad_answer` do not exist in the code and were not invented.
- `admin` is `null` for users (not omitted), so the shape is stable.

## QA — RETURNED (round 1)

**Date**: 2026-12-10

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend` (ruff check + format) | `docs/tasks/evidence/T024/qa/lint-backend.txt` | PASS |
| 2 | Targeted tests: `test_system_status`, `test_firmware_catalogue`, `test_devices_refresh` (78 passed) | `docs/tasks/evidence/T024/qa/targeted.txt` | PASS |
| 3 | `make coverage-backend`: 747 passed, 99 %, every new line covered (only `core/config.py` 121-122 missed) | `docs/tasks/evidence/T024/qa/coverage-backend.txt` | PASS |
| 4 | Full suites: frontend (243 passed), simulator (116 passed), garage firmware host tests | `docs/tasks/evidence/T024/qa/test-frontend.txt`, `test-simulator.txt`, `firmware-host-tests.txt` | PASS |
| 5 | `make db-migrate` on dev; downgrade -1 / upgrade head round trip | `docs/tasks/evidence/T024/qa/migrate.txt` | PASS |
| 6 | `alembic check`: models and migrations agree | `docs/tasks/evidence/T024/qa/alembic-check.txt` | PASS |
| 7 | DoD 2: status as `user` (`admin: null`), as admin (with `admin` block), anonymous 401 | `docs/tasks/evidence/T024/qa/status.txt` | PASS |
| 8 | Manual `POST /api/firmware/sync` on dev (admin 200, user 403) is recorded and shown in the status | `docs/tasks/evidence/T024/qa/manual-sync.txt` | PASS |
| 9 | Scope / docs review | — | FAIL (B1, B2) |

### Blockers
- **B1**: `docs/plans/navigation-and-push.md:116` still defines `firmware: {checked_at, ok, error, latest_version}`,
  but the endpoint answers `firmware.latest` (a map by device type) — see the response in
  `docs/tasks/evidence/T024/qa/status.txt`. The interface changed (Decisions, first bullet) and T028 was
  updated, but the plan, which later tasks and reviewers read as the contract, was not. Update the plan line
  to `latest: {<type>: version|null}` (and, while there, the admin fields: the plan lists them flat, the
  endpoint nests them under `admin`, `null` for users).
- **B2**: `.claude/skills/platform-api/SKILL.md` is listed under **Files** as `Modify` but is untouched, and
  the Decisions do not say why. `/api/system/status` is a singular, non-resource path that the skill's
  Routes rules ("plural nouns", "one router per package") do not cover (`/api/health` neither). Either add
  the rule for platform-wide status paths (`/api/health`, `/api/system/status`: singular, read-only, outside
  the per-package resources) to the Routes section, or record in Decisions why the skill needs no change.

### Observations (non-blocking)
- `app/firmware/service.py` `run_sync`: `getattr(exc, "code", None)` also picks up SQLAlchemy's error-link
  codes (`OperationalError.code == "e3q8"`, `IntegrityError.code == "gkpj"`, checked in the container), so a
  database failure during a sync would be recorded as `e3q8` instead of `sync_failed`. Not exception text,
  and T028 maps unknown codes to "error", but `exc.code if isinstance(exc, AppError) else "sync_failed"`
  would keep the recorded codes to the documented set.
- If `_record_sync` itself fails inside the `except` path, its exception replaces the sync's one; the
  scheduler still logs and survives. Acceptable.
- `app/system.py` `DevicesStatus.push`: the trailing comment made ruff format wrap the type in
  parentheses; a comment on the line above reads better.
- `tests/test_system_status.py`: `device()` imports `Device` inside the function; a module-level import
  would match the other test modules. `test_a_user_sees_the_platform…` leaves `system._started_at` set
  (harmless).
- `tests/test_devices_refresh.py` gains a T023 coverage test (no production change); documented in the
  execution evidence, accepted.
- Files table listed `scheduler.py`, `firmware/{sync,router}.py` as Modify; not needed since both callers go
  through `service.run_sync` (verified: `core/scheduler.py:99`, `firmware/router.py:34`). Fine.

### Round 2 (QA blockers)
- B1: the plan's status shape now reads `firmware: {checked_at, ok, error, latest}` (`latest` by device
  type) and the admin fields nested under `admin` (`null` for users).
- B2: `.claude/skills/platform-api/SKILL.md` — the route rule now says a singleton takes a singular path
  (`/api/health`, `/api/system/status`).
- QA observation acted on: only an `AppError`'s code is recorded; any other exception (SQLAlchemy's carry
  codes like `e3q8`) is `sync_failed`. The unexpected-failure test now raises an exception with a
  foreign `code` attribute.

## QA — APPROVED (round 2)

**Date**: 2026-12-10

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Round 1 B1: the plan's status shape now has `firmware: {checked_at, ok, error, latest}` (by device type) and the admin fields nested under `admin` (`null` for users), matching the live answer | `docs/plans/navigation-and-push.md:113-120`, `docs/tasks/evidence/T024/qa/r2-status.txt` | PASS |
| 2 | Round 1 B2: `.claude/skills/platform-api/SKILL.md` Routes adds the singleton rule (`/api/health`, `/api/system/status`) | `.claude/skills/platform-api/SKILL.md:15-16` | PASS |
| 3 | Observation acted on: `run_sync` records only an `AppError`'s code, otherwise `sync_failed`; the test raises an exception with a foreign `code` (`e3q8`) and expects `sync_failed` | `app/firmware/service.py:54-63`, `tests/test_firmware_catalogue.py` | PASS |
| 4 | `make lint-backend` | `docs/tasks/evidence/T024/qa/r2-lint-backend.txt` | PASS |
| 5 | `make coverage-backend`: 747 passed, 99 %, only `core/config.py` 121-122 missed (as before) | `docs/tasks/evidence/T024/qa/r2-coverage-backend.txt` | PASS |
| 6 | Frontend suite on a clean `HEAD` export (T024 touches no frontend file): 243 passed, coverage 99.7 % | `docs/tasks/evidence/T024/qa/r2-test-frontend-head.txt` | PASS |
| 7 | Simulator suite (coverage 99 %) and garage firmware host tests | `docs/tasks/evidence/T024/qa/r2-test-simulator.txt`, `r2-firmware-host-tests.txt` | PASS |
| 8 | DoD 2 on the dev stack: user 200 with `admin: null`, admin 200 with the `admin` block (no secrets), anonymous 401 | `docs/tasks/evidence/T024/qa/r2-status.txt` | PASS |

### Observations (non-blocking)
- `make test-frontend` in the shared working tree fails (`Failed to resolve import "./pages/admin/UsersPage"`,
  two i18n tests) because T025's in-progress frontend changes are uncommitted in the same tree
  (`docs/tasks/evidence/T024/qa/r2-test-frontend.txt`). That isn't T024 (no frontend file in its diff), and
  the suite passes on `HEAD`'s frontend. T025's QA has to see it green. When committing T024, stage
  only T024's files.
- Migration round trip and `alembic check` were verified in round 1. Nothing in the migration or model changed since.
