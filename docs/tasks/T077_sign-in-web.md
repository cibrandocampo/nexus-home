# T077 — Web: sign in, wait, set up and activate

**Plan**: docs/plans/sign-in-and-accounts.md · **Depends on**: T076

## Context
Nudge's `LoginPage.jsx`, `SetupForm.jsx` and `ActivatePage.jsx` give the logic; the look is the platform's (`platform-frontend`, `frontend-design` and
`modern-web-guidance` skills first). No SSO yet (T082).

## Objective
The sign-in screen follows what the server allows, and a person can wait, set up the first administrator or choose a password.

## Steps
1. **`LoginPage`**: `email_form` false → no form and "There is no way to sign in…" (nudge's `login.noMethod`); if the configuration cannot be read, the form shows.
   Title by `allow_self_signup`. New texts: `method_off`, `not_activated`; `account_disabled` goes. `approval_pending`, from the email or the code →
   step "Waiting for approval" with Back.
2. **Setup**: `setup_required` → a form with first name, last name, email (filled in), new password twice. Errors on their field; `invalid_credentials` goes back to the email step.
   Then home, without the welcome step.
3. **`/activate`** (public, lazy): reads the token after `#`, removes it from the address, asks for the password twice and signs in. `invalid_link` and `method_off` explain
   what to do. With somebody already signed in, the new session replaces theirs and their cached data goes.
4. **Role `none`**: out of `routes.jsx`, `BottomNav`, `ProfilePage`, `UserDialogs`, `UsersPage` and the texts; `WaitingPage` and `/waiting` go. Until T078 the users page only has to load: creating a password account
   and "Set password" no longer work against the API of T076, knowingly.
5. Texts in `en`, `es`, `gl`.

## DoD
1. `make lint-frontend build-frontend` clean; `make test-frontend` green within its thresholds.
2. Tests: each combination of `/auth/config`; every error code; waiting from both steps; setup with each error; activation with a good, used and missing token,
   and with another person signed in; the token is not in the address after loading.
3. No `none` role left: `grep -rnE "roles\.none|'/waiting'|role.*'none'" frontend/src` finds nothing.
4. Seen in the browser on the dev stack at 320 px and desktop, light and dark: setup, waiting, activation from the Mailpit email (the account created with `curl`).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T077/frontend.txt` | all green |
| 2 | Screens | browser | `docs/tasks/evidence/T077/*.png` | as DoD 4 |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/pages/{ActivatePage,SetupForm}.jsx` | New, with tests |
| `platform/frontend/src/pages/{LoginPage,ProfilePage,UsersPage}.jsx`, `pages/admin/UserDialogs.jsx`, `auth/{AuthContext,routes}.jsx`, `components/BottomNav.jsx`, `App.jsx`, `i18n/*.json` | Change |
| `platform/frontend/src/pages/WaitingPage.jsx` | Delete |

## Execution evidence
**Date**: 2026-12-27
**Files**: as in the table above, plus `components/{NewPasswordFields.jsx,newPasswordRules.js}` and `pages/emailShape.js` (shared by the setup, `/activate` and the
profile), `components/AuthLayout.jsx`, `test/server.js`, tests, and the `platform-frontend` skill.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Lint and build; 585 tests, coverage 99.8 % (the suite in 7 shards, coverage merged) | `docs/tasks/evidence/T077/frontend.txt` | PASS |
| 2 | No role `none` left | `docs/tasks/evidence/T077/frontend.txt` (grep) | PASS |
| 3 | Setup, waiting, activation from the Mailpit email, used link, no method: 320 px and desktop, light and dark; no console errors, nothing too wide | `docs/tasks/evidence/T077/*.png`, end of `frontend.txt` | PASS |

### Decisions
- A refused refresh moves to `/login` only somebody who was signed in: a cold start without a session took people away from `/activate`.
- After a log out the page is not remembered for whoever signs in next, who may be somebody else. The end-to-end suite of T079 found it: the change
  above had uncovered it. A session that expires still comes back to its page.
- The sign-in heading stays mounted while the configuration loads, so that it is read once.

## QA — RETURNED (round 1)

**Date**: 2026-12-27

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Frontend lint, format and build | `docs/tasks/evidence/T077/qa/lint-build.txt` | PASS |
| 2 | Frontend suite, 3 runs: 585 tests each, thresholds met | `docs/tasks/evidence/T077/qa/tests{1,2,3}.txt` | PASS |
| 3 | New and changed lines covered | `docs/tasks/evidence/T077/qa/{tests3,mutation-218}.txt` | FAIL (B1) |
| 4 | No role `none` left (the grep of DoD 3) | run by hand, no output, exit 1 | PASS |
| 5 | Setup, waiting, activation from Mailpit, used link, no method; 320 px and desktop, light and dark | `docs/tasks/evidence/T077/qa/walk.txt`, `qa/shots/*.png` | PASS |
| 6 | Backend suite, 1434 tests, 100 % | `docs/tasks/evidence/T077/qa/backend.txt` | PASS |
| 7 | Backend, simulator and e2e lint; simulator suite, 186 tests | `docs/tasks/evidence/T077/qa/other-platform.txt` | PASS |
| 8 | Firmware host tests | `docs/tasks/evidence/T077/qa/firmware-test.txt` | PASS |

Not run: the firmware compile (nothing under `devices/` changed), the production image build and `make e2e` (its specs are rewritten in T079).

### Blockers
- **B1**: `platform/frontend/src/pages/LoginPage.jsx:218` — "Use another email" on the code step was changed here to `onClick={() => back()}` and no test
  runs it (the only uncovered line of the file). Expected: a test that goes back from the code step, finds the email kept and no alert. Found: with the line put
  back to `onClick={back}`, now a bug because `back` takes a reason, the 44 tests of `LoginPage` and `SetupForm` still pass, while the person sees
  `login.errors.[object Object]`. The current code behaves well; only the test is missing. "goes back to the email step" covers the password step only.

### Observations        (non-blocking)
- "A session that expires still comes back to its page" (Decisions, and the skill) is true (`qa/probe-expired.txt`) but has no test; it depends on the order
  of the guard's redirect and `navigate('/login')` in `endSession`, so one is worth adding.
- `platform-frontend` skill, lines 76 and 149, still mentions "Grant access" on a waiting account, which this task removes; T078 may bring its replacement.
- `platform/e2e/tests/{helpers,devices.spec}.js` still look for "Waiting for access" and "Grant access": expected until T079.

## Round 2 — after the QA
- **B1 fixed**: "goes back to the email step" now runs from the password and from the code, and expects no error. With `onClick={back}` in a copy, both fail.
- **Observation taken**: a test covers a session that expires and comes back to its page.
- "Grant access" in the skill describes the users page until T078 changes both.
- Whole suite, lint and build again: `docs/tasks/evidence/T077/frontend.txt`.

## QA — APPROVED (round 2)

**Date**: 2026-12-27

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1: with line 218 back to `onClick={back}` in a copy, "goes back to the email step from otp" fails on `login.errors.[object Object]` | `docs/tasks/evidence/T077/qa/r2-mutation.txt` | PASS |
| 2 | The expired-session test fails when the guard stops keeping the page | `docs/tasks/evidence/T077/qa/r2-mutation.txt` | PASS |
| 3 | Frontend suite, 3 runs: 587 tests each; `LoginPage.jsx` 100 % | `docs/tasks/evidence/T077/qa/r2-tests{1,2,3}.txt` | PASS |
| 4 | Frontend lint, format and build | `docs/tasks/evidence/T077/qa/r2-lint-build.txt` | PASS |
| 5 | Production image builds (not run in round 1) | `docs/tasks/evidence/T077/qa/r2-image.txt` | PASS |

Since round 1 only two test files and the task documents changed, so its results for the screens, backend, simulator and firmware host tests stand; they were not repeated.

### Observations        (non-blocking)
- `make e2e` was not run: its helpers still look for the texts removed here, until T079.
- The `platform-frontend` skill still mentions "Grant access"; T078 has to change it.
