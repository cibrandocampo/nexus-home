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
