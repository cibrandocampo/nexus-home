# T069 — Networks and address for the boards: storage, import, API

**Plan**: docs/plans/settings-page.md · **Depends on**: —

## Context
`SCAN_RANGES` and `DEVICE_BASE_URL` can only be changed in `.env`, with a restart. They move to the database, edited by admins. This task
stores them and moves every reader; T070 takes a new address to the boards safely.

## Objective
Both values live in one database row, imported once from `.env`, read by everything that uses them and editable through the API.

## Step 1 — Storage
Migration after `d2b7f04e9c61`, model in `app/devices/models.py`:
- `device_network`, one row (`id = 1` check): `scan_ranges` (Text, comma-separated), `device_base_url` (String 48, `""` = not set),
  `address_revision` (BigInteger, 0), `updated_at`, `updated_by` (users, SET NULL).
- `devices.hub_evaluated` and `devices.hub_confirmed` (BigInteger, not null, 0). Written by T070.

## Step 2 — `app/devices/network.py`
Same shape as `app/emails/settings.py`: `load(db)` (a frozen dataclass; no row = both empty, revision 0), `lock_row(db)` (advisory lock of
its own), `save(db, *, scan_ranges=…, device_base_url=…, user_id)` writing only what it is given, `import_from_env(db)` called from `main.py`'s
lifespan **before** the poller starts. Saving a different address sets `address_revision = max(now in Unix seconds, previous + 1)`; saving
the same one again too (it is how an admin asks the boards to try again).

Import, only into an empty table: ranges that do not parse, or above 1024 addresses, become empty with a warning; an address with a name or
outside the private networks is kept; one with an impossible port (0, above 65535) is dropped with a warning. Revision 0.

## Step 3 — Readers
None reads the two settings from `get_settings()` any more except the import: `scan.configured_ranges`, `push.push_url`, `push.push_blocked`,
`push.push_ready`, `provision._apply`, `updates.start`, `system.status`, `GET /api/devices/scan-ranges`. They take the session of their
caller and read before any board is contacted. A scan with no ranges given and none stored: 409 `scan_ranges_missing`.
`address_problem` is `push_blocked` or `device_base_url_not_private`: such an imported address keeps working as today (a warning, not a stop).

## Step 4 — API
`GET` and `PATCH /api/settings/devices`, admins, as in the plan. Out: `scan_ranges`, `device_base_url` (null when empty), `address_problem`,
`updated_at`; T070 adds `boards`. In: both optional, at least one present (422); `scan_ranges` a list of 1 or more; `device_base_url`
normalised (`10.1.0.10:9100` → `http://10.1.0.10:9100`, spaces and a final `/` dropped), private IPv4 only, port 1–65535, `""` = not set.
Refusals: `invalid_scan_ranges`, `scan_too_large`, and 422 `invalid_device_address` with `reason` `not_ipv4`, `not_private` or `port`. Log who saved, never needed in more detail.

## DoD
1. Ruff clean, full backend suite green, changed files 100 % covered.
2. Tests: import (each case above; a second start does not import); each reader sees a change with no restart; users get 403; a PATCH of one
   field keeps the other, also with two at once; the table of accepted and refused addresses; the revision grows when two saves fall in the
   same second.
3. The five test files that use `monkeypatch.setenv` for these values use a fixture that writes the row; `conftest.py` blanks both variables.
4. Migration up, down to `d2b7f04e9c61`, up; `alembic check` clean.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and tests | ruff, pytest | `docs/tasks/evidence/T069/backend.txt` | all green |
| 2 | Migration | alembic | `docs/tasks/evidence/T069/migration.txt` | both ways |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/devices/{network,models,scan,push,provision,router}.py`, `app/firmware/updates.py`, `app/system.py`, `app/main.py` | Add, change |
| `platform/backend/app/devices/network_router.py` | New: the settings endpoints |
| `platform/backend/alembic/versions/` | New migration |
| `platform/backend/tests/` | New `test_device_network.py`; the five files and `conftest.py` |
| `.claude/skills/platform-api/SKILL.md` | The new endpoints and codes |

## Execution evidence
**Date**: 2026-12-24
| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | ruff check, ruff format, full suite in 4 shards | `T069/backend.txt` | clean, 1171 passed |
| 2 | up, `alembic check`, down to `d2b7f04e9c61`, up, check | `T069/migration.txt` | both ways |
| 3 | Coverage of the changed files | `T069/coverage.txt` | see file |

### Decisions
- The API requires the port, as decided with the user; an imported address without one keeps working.
- A refused address answers `invalid_device_address` with a `reason`: `validation_error` carries nothing the web could translate.
- The unit tests set the values with the `network` fixture (revision 0).

## QA — APPROVED (round 1)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | ruff check and format | `docs/tasks/evidence/T069/qa/lint.txt` | PASS |
| 2 | Targeted tests (216); the new file three times (45 each) | `docs/tasks/evidence/T069/qa/targeted.txt`, `repeat.txt` | PASS |
| 3 | Full backend suite, 1171 passed; every new line covered (see O1) | `docs/tasks/evidence/T069/qa/full-coverage.txt` | PASS |
| 4 | Firmware host tests, simulator, frontend (517) | `docs/tasks/evidence/T069/qa/firmware.txt`, `simulator.txt`, `frontend.txt` | PASS |
| 5 | Migration up, down to `d2b7f04e9c61`, up; `alembic check` | `docs/tasks/evidence/T069/qa/migration.txt`, `live-upgrade.txt` | PASS |
| 6 | Production image builds; end to end, 62 passed | `docs/tasks/evidence/T069/qa/e2e.txt` | PASS |
| 7 | Real app with 11 `.env` combinations; a second start imports nothing | `docs/tasks/evidence/T069/qa/live-matrix.txt` | PASS |
| 8 | Real 1.4.0 database upgraded: values imported, revision 0, nothing written on the simulated board; back to 1.4.0 and forward | `docs/tasks/evidence/T069/qa/live-upgrade.txt` | PASS |
| 9 | Scan, status, take-over and update see each change with no restart; refusals; 20 pairs of concurrent PATCHes, none lost | `docs/tasks/evidence/T069/qa/live-upgrade.txt` | PASS |
| 10 | No reader of the two settings but the import; no `setenv` of them outside the import tests | `docs/tasks/evidence/T069/qa/greps.txt` | PASS |

The firmware was not compiled: nothing under `devices/` changed.

### Observations        (non-blocking)
- **O1**: `app/core/config.py` is at 98 %, not the 100 % of DoD 1: the `except ValueError` of `_valid_fernet_key` (lines 125-126). The task only
  changed comments there. The malformed keys in `test_production.py` do not reach it on Python 3.15; a 9-character key does. The task's
  `coverage.txt` does not list this file.
- **O2**: a malformed `DEVICE_BASE_URL` in `.env` (`10.1.1.20:8000`, without `http://`) still stops the app from starting, also once the row exists
  and the variable is no longer used. Same as 1.4.0; worth a line in T073's docs, or a lenient import.
- **O3**: the import takes more than 16 ranges, but `PATCH` and a scan request take 16 at most: such a list cannot be saved again unchanged.
- **O4**: `HTTP://10.1.0.10:9100` is refused as `not_ipv4`; a phone keyboard may capitalise the scheme. T072 could disable it in the field.
