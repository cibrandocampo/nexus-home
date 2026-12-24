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

## Execution evidence
**Date**: 2026-12-24
**Files**:
- `src/devices/DeviceNotices.jsx` — new: the page's notices and the card's badges, from one list (the token first).
- `src/pages/DevicePage.jsx`, `src/devices/DeviceCard.jsx` — show them.
- `src/devices/eventLabels.js` — `clock_set` (two wordings) and `firmware_update_failed`.
- `src/pages/admin/DeviceAdmin.jsx`, `FirmwareSection.jsx`, `src/devices/DeviceErrorAlert.jsx` — see the decisions.
- `src/i18n/{en,es,gl}.json`, `src/test/devices.js` and tests.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T062/frontend.txt` | pass, 459 tests |
| 2 | `make e2e` | `docs/tasks/evidence/T062/e2e.txt` | 51 passed |
| 3 | Production image with two simulators, one with its token changed on the board, `firmware_outdated` mocked; admin at 1280 and 390 px, user at 390 px, light and dark | `docs/tasks/evidence/T062/*.png` | both notices and badges readable, no sideways scroll |

### Decisions
- The screenshots come from an end-to-end stack (the production image) instead of the dev stack: same pages, and nothing of the dev stack to undo.
- An error of data that could not be loaded no longer takes the focus: with a refused token the settings fail to load, and the page
  jumped down to that error, past the notice that explains it. The screenshots showed it.
- A notice's link pressed again jumps again: the address does not change, so the effect also depends on the navigation (`key`).

## QA — APPROVED (round 1)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Frontend lint, tests (459, coverage 99.87 / 97.54 / 100 / 100) and production build | `docs/tasks/evidence/T062/qa/{lint,test,build}-frontend.txt` | PASS |
| 2 | Regression: end to end (51), backend (954), simulator (186), firmware host tests, e2e format | `docs/tasks/evidence/T062/qa/{e2e,test-backend,test-simulator,firmware-host,lint-e2e}.txt` | PASS |
| 3 | Mutations in a scratch copy: 9 of 10 caught (see the observation) | `docs/tasks/evidence/T062/qa/mutations.txt` | PASS |
| 4 | Browser, own spec on a throwaway stack: token changed on the simulator, `firmware_outdated` mocked; admin and user, 390 and 1280 px, light and dark, en / es / gl. No sideways scroll, page stays at the top, text contrast 7.09:1 or more | `docs/tasks/evidence/T062/qa/browser.txt`, `qa/shots/*.png` | PASS |
| 5 | Same stack, admin at 390 px: the link shows the token section, a wrong token's error takes the focus, the right token clears the notice and the settings error | `docs/tasks/evidence/T062/qa/browser.txt` | PASS |

Firmware builds not run: nothing under `devices/` changed.

### Observations        (non-blocking)
- `DeviceErrorAlert.jsx:13`: no unit test checks that a failed action's error takes the focus; removing the focus altogether passes
  all 459. The gap is older than this task (the same mutation passes on the previous commit) and the behaviour works
  in the browser (check 5), but the task made the focus conditional: one `toHaveFocus()` in an action's error test would guard it.
- The filter label of `clock_set` is "Clock set or corrected" in English, only "set" in Spanish and Galician.

After the QA: a test holds that the error of a failed action takes the focus, and the `clock_set` filter label says the same in the three languages.
