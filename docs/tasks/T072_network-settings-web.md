# T072 — Networks and address for the boards in the web

**Plan**: docs/plans/settings-page.md · **Depends on**: T071

## Context
The API of T069 and T070 needs its two dialogs, and an update refused for an unconfirmed address needs words.

## Objective
An admin changes the networks and the address from the page and sees whether the boards reach the new address.

## Steps
1. `networkSettingsApi.js` for `/settings/devices`: refetched every 2 s while a board is `checking`, every 30 s otherwise. A save also refreshes the
   system status and the Devices page's scan ranges.
2. **Networks dialog**: one field, comma-separated, "Not set" when empty in the row. Refusals on the field (`invalid_scan_ranges`, `scan_too_large`,
   empty).
3. **Address dialog**: one field, `http://10.1.0.10:9100` as the example. Save asks to confirm in the same dialog: which boards will be told, that they
   send their key there, and that updates wait until it works. Emptying has its own words. Refusals on the field: not an IP, not private, bad port.
4. **The row**: the address, and below it, in a `role="status"` line: checking, "n of m boards send their state", the boards that do not reach it, those
   that refuse the platform's token, those that push elsewhere (each a link to its device page, where "take over" is). Problems in the error colour, never by colour alone. Reasons of
   `push_blocked` too.
5. **Updating** (`FirmwareSection.jsx`): `device_base_url_unconfirmed` explained with a link to Settings. For a board that cannot confirm, the same
   answer opens a second confirmation that repeats the request with `unconfirmed_address: true`, saying what may happen.
6. `Tracking.jsx`: a board with `push_confirmed` false does not read "pushes here".
7. Every text naming `DEVICE_BASE_URL` or `SCAN_RANGES` names the setting instead, in the three languages. Texts for
   `scan_ranges_missing`, `invalid_device_address` (by its `reason`) and `device_base_url_unconfirmed` (`errors.test.js`).
8. Backend: the status loses its `admin` block, which nothing uses any more (`app/system.py`, `test_system_status.py`, `test_devices_provision.py`).

## DoD
1. Ruff clean and full backend suite green. eslint, prettier, build; full frontend suite green; changed files 100 % covered. No `DEVICE_BASE_URL` or `SCAN_RANGES` left in `src/i18n`.
2. Tests: each refusal on its field; the confirmation; only the edited field is sent; every state of the row; the update refused, and repeated with
   the field; a plain user sees none of it.
3. Screenshots in both schemes, 360 px and desktop, looked at.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | npm | `docs/tasks/evidence/T072/frontend.txt` | all green |
| 2 | Lint, tests | ruff, pytest | `docs/tasks/evidence/T072/backend.txt` | all green |
| 3 | Screens | Playwright | `docs/tasks/evidence/T072/*.png` | as the plan |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/pages/admin/{NetworkSettings.jsx,networkSettingsApi.js}` and test | New |
| `platform/frontend/src/pages/{SettingsPage,admin/FirmwareSection}.jsx`, `src/devices/Tracking.jsx`, tests | Change |
| `platform/frontend/src/i18n/{en,es,gl}.json` | Change |
| `platform/backend/app/system.py` and its tests | The `admin` block goes |
