# T062 — Platform pages: outdated firmware, refused token, clock events

**Plan**: docs/plans/board-time.md · **Depends on**: T060, T061

## Context
`DeviceOut` has `token_refused` (T056) and `firmware_outdated` (T060), which nobody sees yet, and the history can hold `clock_set` events.
Read the `platform-frontend` skill first.

## Objective
The user sees why a board is not being tracked, and what to do.

## Step 1 — Notices (`DevicePage.jsx`, `DeviceCard.jsx`)
- `firmware_outdated`: "Firmware update needed", explaining that the state is shown but no history is kept until the update. Admins get
  a link to the firmware section of the device.
- `token_refused`: the device is online but refuses the stored token, and what is shown may be old. Admins get a link to
  re-enter it; others are told to ask an administrator.
- On the card, a short badge. Both at once: the token first (it blocks the update).

## Step 2 — History (`eventLabels.js`)
`clock_set` in the `device` group; title "Clock set", or "Clock corrected by {{time}}" when `value` is above 0. `firmware_update_failed` is missing from
the groups today: add it if it has no other place.

## Step 3 — i18n
en, es and gl for all of it, in the tone of the existing texts.

## Step 4 — Tests
Each notice for admin and non-admin, both together, neither; labels; accessibility as the other pages' tests do.

## Constraints (from the refutation; they win over the steps above)
- For the browser check, mock the device answer with `firmware_outdated` true: a `boot_id` cleared with psql comes back with the next read.

## DoD
1. From `platform/`: `make lint-frontend test-frontend build-frontend` pass.
2. Dev stack: a simulator with its token changed behind the platform's back, and a mocked outdated device, seen in
   the browser at phone and desktop width, light and dark.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | as DoD 1 | `docs/tasks/evidence/T062/frontend.txt` | pass |
| 2 | Browser | as DoD 2 | `docs/tasks/evidence/T062/*.png` | both notices readable |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/pages/DevicePage.jsx`, `src/devices/{DeviceCard.jsx,eventLabels.js}` and tests | Modify |
| `platform/frontend/src/i18n/{en,es,gl}.json`, `src/test/devices.js` | Modify |
