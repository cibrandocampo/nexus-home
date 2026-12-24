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

## Execution evidence
**Date**: 2026-12-24
| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | eslint, prettier, full suite with coverage | `T072/frontend.txt` | 556 passed; new and changed files 100 % of lines and functions |
| 2 | ruff, full suite in 4 shards | `T072/backend.txt` | clean, 1210 passed |
| 3 | Built app with a mocked API, 360 px and 1200 px, both schemes | `T072/*.png` | looked at |

### Decisions
- The page checks the address itself before asking to confirm; what the API refuses comes back to the same field.
- "Install anyway" takes another place than "Install", so that a double click cannot accept the risk; choosing another version forgets it.
- Boards that are offline get a line too: with "1 of 2 boards", the reader wants to know about the other one.
- There was no `errors.test.js`: the texts of the codes are tested where they show, and the parity test covers the three languages.
- `usable` of the email settings, tested through the status until now, is tested directly.

## QA — RETURNED (round 1)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | eslint, prettier, build | `docs/tasks/evidence/T072/qa/frontend-static.txt` | PASS |
| 2 | ruff check and format | `docs/tasks/evidence/T072/qa/backend-lint.txt` | PASS |
| 3 | Full frontend suite, 556 passed; new and changed files 100 % of lines | `docs/tasks/evidence/T072/qa/frontend-full.txt` | PASS |
| 4 | Full backend suite, 1214 passed | `docs/tasks/evidence/T072/qa/backend-full.txt` | PASS |
| 5 | Simulator, 186 passed | `docs/tasks/evidence/T072/qa/simulator.txt` | PASS |
| 6 | End to end on the production image: 4 failures, all in the three specs T073 mends; the other 58 pass (run with those 4 excluded) | `docs/tasks/evidence/T072/qa/e2e.txt`, `e2e-rest.txt` | FAIL, deferred to T073 |
| 7 | No `DEVICE_BASE_URL` or `SCAN_RANGES` in `src/` | grep, no match | PASS |
| 8 | Fresh screenshots, both schemes, 360 px and 1200 px; also the refused update; 8 of the 32 looked at | `docs/tasks/evidence/T072/qa/shots/`, `shots-fw/` | PASS |
| 9 | Board names with markup, `$t()` and `{{}}` show as typed | `docs/tasks/evidence/T072/qa/probe-frontend.txt` | PASS |
| 10 | The dialog names the boards that will be told (step 3) | `docs/tasks/evidence/T072/qa/probe-frontend.txt`, `probe-backend.txt` | FAIL (B1) |
| 11 | The new codes in `errors.test.js` (step 7) | `docs/tasks/evidence/T072/qa/mutations.txt` | FAIL (B2) |

The firmware was not compiled or tested: nothing under `devices/` changed.

### Blockers
- **B1**: `platform/frontend/src/pages/admin/NetworkSettings.jsx:134` — expected: the confirmation names the boards that will be told and send their
  key (step 3). Found: with no address stored, or a name, `link.status` answers `off` for every online board before looking at its firmware
  or target (`platform/backend/app/devices/link.py`, `status`), and the filter only drops `polled` and `elsewhere`. So the first time an address is
  set, the dialog says "These will be told now, and will send their access token there" of a board with old firmware and of one that pushes to
  another platform. In the probe both were `off`; after the save neither got a write, and they became `polled` and `elsewhere`. An `offline`
  board is also said to be told "now" (and the existing test expects it). Either give the page what it needs to tell them apart, or word it so
  that it is true for the boards it cannot know about. Add a test for it, and one for leaving out `elsewhere`: removing that from the
  filter breaks no test.
- **B2**: `platform/frontend/src/devices/errors.test.js:9` — step 7 asks for the new codes there. The decision "There was no `errors.test.js`" is wrong: it is in
  `src/devices/`. `scan_ranges_missing`, `invalid_device_address` and `device_base_url_unconfirmed` are not in its `CODES`, and no test mentions
  `scan_ranges_missing`. Add the three and correct the decision.

### Observations        (non-blocking)
- **O1**: `networkSettingsApi.js:16` stops asking after one failed read, and with data already loaded the rows do not show the failure, unlike its
  comment says. After a single 500 the row stayed at "Waiting for G to get through…" 90 s later, with no alert and no more reads. It is the app's
  pattern (`systemApi.js`), but here the row is meant to follow what happens.
- **O2**: "shows them and saves only them, for the scan too" counts reads of the system status, not of the scan ranges: removing the
  `['devices', 'scan-ranges']` refresh breaks no test. Nor does removing the error colour of `failing` and `refused`.
- **O3**: `.claude/skills/platform-architecture/SKILL.md:38` still says admins get email, scan ranges and `DEVICE_BASE_URL` in the status. T073 at the latest.
- **O4**: the task's own screenshots do not include the refused update; QA took them and they are fine.

## Fixes after round 1

- **B1**: a board with old firmware is `polled`, and one known to push to another platform is `elsewhere`, whatever the address and also while
  offline (`link.status`), so the dialog leaves them out. Without an address the others have not been asked where they push: the dialog then adds that one
  that sends its state to another platform is left as it is. It no longer says "now". Tests for the filter, for the sentence and for the statuses.
- **B2**: the three codes are in `devices/errors.test.js`. (The decision above that says there is no such file is wrong.)
- Also: a failed read is tried again after 30 s; the test about the scan is named for what it checks.

## QA — APPROVED (round 2)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | eslint, prettier, build; ruff check and format | `docs/tasks/evidence/T072/qa/round2/frontend-static.txt`, `backend-lint.txt` | PASS |
| 2 | Full frontend suite, 558 passed; 100 % of lines | `docs/tasks/evidence/T072/qa/round2/frontend-full.txt` | PASS |
| 3 | Full backend suite, 1221 passed | `docs/tasks/evidence/T072/qa/round2/backend-full.txt` | PASS |
| 4 | B1: old firmware is `polled` with no address, so the dialog leaves it out; for an `off` board it adds that one pushing elsewhere is left as it is | `docs/tasks/evidence/T072/qa/round2/probe-backend.txt`, `probe-frontend.txt` | PASS (see O5) |
| 5 | B1 and B2: undoing the filter, the sentence or a text breaks a test each | `docs/tasks/evidence/T072/qa/round2/mutations.txt` | PASS |
| 6 | O1: after one failed read the row asks again and catches up | `docs/tasks/evidence/T072/qa/round2/probe-frontend.txt` | PASS |

Not repeated in this round: simulator, screenshots (the dialog's new sentence was read as text only) and end to end. The end-to-end suite failed in
round 1 in the three specs T073 mends: this approval relies on its run on the final tree (qa73) being green.

### Observations        (non-blocking)
- **O5**: what is left of B1: with no address stored and every board that could push offline, their status is `offline`, not `off`, so the
  sentence about other platforms does not show and an offline board that pushes elsewhere is named without it. Nothing is written on it. Deciding
  `unknown` by the address being missing or a name, instead of by an `off` board, would cover it.
- **O6**: `networkSettingsApi.js`: the comment "the rows show a failure themselves" holds only until the first read; the retry after 30 s has no test.
- O2 (refresh of the scan ranges and the error colour, untested) and O3 (`platform-architecture` skill) from round 1 still stand.
