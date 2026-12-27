# T078 — Web: users and ways to sign in

**Plan**: docs/plans/sign-in-and-accounts.md · **Depends on**: T077

## Context
Nudge's `UsersPage.jsx`, `UserFormPage.jsx` and `AccessPage.jsx` give the logic; the table, dialogs and look are the platform's.

## Objective
An administrator handles requests, accounts and the access table from Settings.

## Steps
1. **Users**: on top, when somebody waits, "Waiting (n)": who, method, since when, Approve and Reject (Reject asks first: it deletes the request). Below, today's table with
   the method and the state (unfinished, deactivated). Filters: `state` replaces `active`; the table asks for the other three states, so people waiting only show on top.
2. **Dialogs**: create without a password (a password account explains that an email with a link is sent; `link_sent` false → a warning that says how to send it again); edit adds the email
   and warns that changing the method ends the sessions; "Send link to choose a password" replaces "Set password". Every code of T076 has its text.
3. **Ways to sign in** (`/settings/access`, admins, linked from Settings): nudge's table — a checkbox for signing in and one for each kind of registration, which exclude each other
   and need the first; password only has the first. Turning a method off says how many accounts use it (`accounts` of `GET /api/settings/access`) and asks. Until T082 it has no SSO row. It fits 320 px: one block per method.
4. **People waiting**: the count on the Users row of Settings, and a mark on the Settings tab whose accessible name says how many. Asked only by administrators.
5. Texts in `en`, `es`, `gl`.

## DoD
1. `make lint-frontend build-frontend` clean; `make test-frontend` green within its thresholds.
2. Tests: approve, reject and both failing because somebody else did it first; each dialog and error; the access table's combinations and its confirmation; the mark for administrators and
   not for users.
3. Keyboard: focus goes back to the control that opened each dialog, and stays in the page when a request disappears.
4. Seen in the browser on the dev stack at 320 px and desktop, light and dark.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T078/frontend.txt` | all green |
| 2 | Screens | browser | `docs/tasks/evidence/T078/*.png` | as DoD 4 |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/pages/AccessPage.jsx`, `pages/admin/{accessApi.js,WaitingUsers.jsx}` | New, with tests |
| `platform/frontend/src/pages/{UsersPage,SettingsPage}.jsx`, `pages/admin/{UserDialogs.jsx,usersApi.js}`, `components/BottomNav.jsx`, `App.jsx`, `i18n/*.json` | Change |

## Execution evidence
**Date**: 2026-12-27
**Files**: as in the table above, plus `pages/admin/{ConfirmDialog.jsx,ErrorAlert.jsx,errorText.js,savedMessage.js,fullName.js,WaitingUsers.module.css}`,
`pages/SettingsPage.module.css`, `components/BottomNav.module.css`, `test/server.js`, tests, and the `platform-frontend` skill.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Lint and build; 624 tests, coverage 99.86 % (the suite in 7 shards, coverage merged) | `docs/tasks/evidence/T078/frontend.txt` | PASS |
| 2 | Keyboard: focus after each dialog and after a request disappears | tests of `WaitingUsers`, `UsersPage` and `AccessPage`; end of `frontend.txt` | PASS |
| 3 | Settings, users, dialogs, ways to sign in: 320 px and desktop, light and dark; no console errors, nothing too wide | `docs/tasks/evidence/T078/*.png` | PASS |

### Decisions
- The tab's name with people waiting is an `aria-label`: with hidden text, Chromium read "Settings , 1 person…". The end-to-end suite of T079 found it.
- The count in Settings is a line of text, not a badge: a badge was cut at 320 px.
- The UI reads `state`, never `is_active` alone, which is also false for an account that is not finished.

## QA — RETURNED (round 1)

**Date**: 2026-12-27

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Frontend lint, format and build | `docs/tasks/evidence/T078/qa/{lint,build}.txt` | PASS |
| 2 | Frontend suite, one run: 624 tests, thresholds met (99.86 % statements, 98 % branches) | `docs/tasks/evidence/T078/qa/frontend.txt` | PASS |
| 3 | Mutations in a copy: 8 of 10 are caught; the two on changes in a row survive | `docs/tasks/evidence/T078/qa/mutations.txt` | FAIL (B3) |
| 4 | Real server, Chromium: settings, users, dialogs, ways to sign in; 320 px and desktop, light and dark | `docs/tasks/evidence/T078/qa/walk.txt`, `qa/shots/*.png` | PASS |
| 5 | Keyboard: focus after each dialog and when a request disappears (Chromium, `/api/users` answers simulated) | `docs/tasks/evidence/T078/qa/{probes,probes-refetch}.txt` | FAIL (B1, B2) |
| 6 | Backend suite: 1434 tests, 100 % | `docs/tasks/evidence/T078/qa/backend.txt` | PASS |
| 7 | Backend, simulator and e2e lint; simulator suite, 186 tests | `docs/tasks/evidence/T078/qa/other-platform.txt` | PASS |
| 8 | Garage firmware host tests; production image builds | `docs/tasks/evidence/T078/qa/{firmware-test,image}.txt` | PASS |

Not run: `make e2e` (rewritten in T079) and the firmware compile (nothing under `devices/` changed).

### Blockers
- **B1** (DoD 3): `platform/frontend/src/pages/admin/WaitingUsers.jsx:51-55` — the focus is lost when a request goes away because another administrator answered it
  and the 60 s poll drops it. Expected: it stays in the page (the title, as after approving). Found: (a) with the reject dialog open, Escape or Cancel calls
  `trigger.focus()` on a button that is no longer in the document, and the focus ends on `BODY` (`UsersPage` checks `isConnected`; this does not);
  (b) with the focus on a request's Approve or Reject, it ends on `BODY` too. `probes-refetch.txt`, lines 2 and 3. Needs a test for each.
- **B2**: `platform/frontend/src/pages/admin/WaitingUsers.jsx:38-40` — approving with the keyboard and failing for any reason but `user_not_found` (tried with 503
  `email_not_configured`) leaves the focus on `BODY`: the button is disabled while it loads, and the error is only a toast. The request is still there. Expected, by the
  `platform-frontend` skill: "a failed action moves focus to its error alert"; at the least, back to the button. `probes.txt`, line 1. The test "explains any other
  failure" does not look at the focus.
- **B3**: `platform/frontend/src/pages/admin/accessApi.js:21,29` — "several in a row are sent in order, and the last one asks for what the server kept" has no test. Line 29
  is the uncovered branch of `frontend.txt` (50 %); with its condition always true, or without `scope`, the 11 tests of `AccessPage` pass (`mutations.txt`).
  The code behaves well in Chromium (`probes.txt`, line 5): only a test with a slow server and two quick changes is missing.

### Observations        (non-blocking)
- `UserDialogs.jsx`, `MethodHint`: for a deactivated account moved to password it says "They get a link by email", but the API sends none (T076: it keeps its state).
- "Delete user" in the row menu looks dark red on the dark surface (`qa/shots/menu-desktop-dark.png`), not the dark danger colour. The line is older than this task, contrast
  not measured, and the scheme was switched with the menu open: worth a look with dark set from the start.
- `SettingsPage.test.jsx` keeps an empty `server.use();`.
- `platform/README.md:8` still describes the role `none`; T079 lists that file.

## Round 2 — after the QA
- **B1 fixed**: when another administrator's answer takes away the button that has the focus, the title takes it; so it does when the question is closed after
  its request went. The focus stays put if it was anywhere else.
- **B2 fixed**: an approval that fails is explained above the list, in an alert that takes the focus, and no longer in a toast.
- **B3 fixed**: a test with a slow server and two quick changes.
- Each new test fails with its line undone, in a copy: `docs/tasks/evidence/T078/mutations.txt`.
- **Observations taken**: the edit dialog promises no link to an account without access; the red entries of the menus use the danger colour of each scheme (Mantine
  fixed the light one; `DevicesPage` too); the empty `server.use()` is gone.
- Whole suite (630), lint, build and browser again: `docs/tasks/evidence/T078/frontend.txt` and the screenshots.

## QA — RETURNED (round 2)

**Date**: 2026-12-27

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1 in Chromium: the poll takes away the focused Approve or Reject, or the request under the open question; the title gets the focus, and the search keeps it | `docs/tasks/evidence/T078/qa/r2-probes.txt` (2-4) | PASS |
| 2 | B2 in Chromium: a failed approval is an alert with the focus | `docs/tasks/evidence/T078/qa/r2-probes.txt` (1) | PASS |
| 3 | B3: without `scope`, or with the condition always true, the new test fails | `docs/tasks/evidence/T078/qa/r2-mutations.txt` | PASS |
| 4 | The other new tests fail with their line undone | `docs/tasks/evidence/T078/qa/r2-mutations.txt` | PASS |
| 5 | A request disappears while its failed approval has the focus (DoD 3) | `docs/tasks/evidence/T078/qa/r2-probes.txt` (5) | FAIL (B4) |
| 6 | New branches tested | `docs/tasks/evidence/T078/qa/{r2-frontend,r2-mutations-branches}.txt` | FAIL (B5) |
| 7 | Frontend suite, one run: 630 tests, thresholds met | `docs/tasks/evidence/T078/qa/r2-frontend.txt` | PASS |
| 8 | Frontend lint, format and build, after the suite | `docs/tasks/evidence/T078/qa/r2-lint-build.txt` | PASS |
| 9 | Walk through the screens again; red menu entry in dark `#f87171` on `#1d2029` | `docs/tasks/evidence/T078/qa/r2-walk.txt`, `qa/r2-shots/*.png`, `r2-probes.txt` (6) | PASS |

Nothing changed outside `platform/frontend/src/pages` and the skill since round 1, so its results for the backend, simulator, firmware host tests and image stand; they were not repeated.

### Blockers
- **B4** (DoD 3, comes with the fix of B2): `platform/frontend/src/pages/admin/WaitingUsers.jsx:72-80` — the alert of a failed approval has the focus, but only the `<ul>` is
  watched (`onFocus`/`onBlur`). When that request was the last one and the poll drops it, the whole section goes, alert included, and the focus ends on `BODY`.
  Expected: the title. Watching the focus on the section instead of the list looks enough (not tried). Needs a test.
- **B5**: `platform/frontend/src/pages/admin/WaitingUsers.jsx:28,78` — the two uncovered branches of `r2-frontend.txt`. Each condition can be removed alone and the 12 tests pass
  (`r2-mutations-branches.txt`); only removing both fails. Line 78 is the case its comment describes: the window loses the focus, the request goes meanwhile. Expected: a test for it
  (a blur with the button still the active element, then the request goes: the title has the focus), and one for line 28, or that check removed if line 78 already covers it.

### Observations        (non-blocking)
- The alert of a failed approval does not say whose it was, and stays when that request goes and others remain.

## Round 3 — after the QA
- **B4 fixed**: why an approval failed is said inside its request, on a line of its own, so it also says whose it is and goes with it. The focus on it is followed like that
  of the buttons: when the request goes, the title takes it (test, and in Chromium with the clock moved a minute: end of `frontend.txt`).
- **B5 fixed**: the blur handler is gone. One condition is left, whether the focus is nowhere, and its two sides have a test (`mutations.txt`, round 3).
- Whole suite (631), lint, build and browser again: `docs/tasks/evidence/T078/frontend.txt` and the screenshots.

## QA — APPROVED (round 3)

**Date**: 2026-12-27

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B4 in Chromium: the request of a failed approval goes, being the last one or not; the title gets the focus and the alert goes with it. If another request goes, the focus stays on the alert | `docs/tasks/evidence/T078/qa/r3-probes.txt` (1-4) | PASS |
| 2 | B5: the blur handler is gone; the condition left fails a test when removed either way; `WaitingUsers.jsx` at 100 %, branches included | `docs/tasks/evidence/T078/qa/{r3-mutations,r3-frontend}.txt` | PASS |
| 3 | B1 and B2 again in Chromium, and the window losing the focus (events simulated) | `docs/tasks/evidence/T078/qa/r3-probes.txt` (1, 5-8) | PASS |
| 4 | Frontend suite, one run: 631 tests, thresholds met (99.86 % statements, 98.08 % branches) | `docs/tasks/evidence/T078/qa/r3-frontend.txt` | PASS |
| 5 | Frontend lint, format and build, after the suite | `docs/tasks/evidence/T078/qa/r3-lint-build.txt` | PASS |
| 6 | Walk through the screens, the failed approval too, at 320 px and desktop, light and dark; the only console error is the simulated 503 | `docs/tasks/evidence/T078/qa/r3-walk.txt`, `qa/r3-shots/*.png` | PASS |

Only `WaitingUsers.{jsx,module.css,test.jsx}` changed since round 2. The backend, simulator, firmware host tests and image were not repeated: their results of round 1 stand.
`make e2e` was not run in any round: its specs are rewritten in T079.

### Observations        (non-blocking)
- `WaitingUsers.jsx:26`: without the check that what had the focus is gone, the 13 tests still pass (`r3-mutations.txt`), though the title could then take the focus when
  the list loads. The current code does not do it (`r3-walk.txt`: `users | focus: BODY`); a test that the focus is not moved on loading would guard it.
