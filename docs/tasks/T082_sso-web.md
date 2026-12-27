# T082 — Web: sign in with Synology

**Plan**: docs/plans/sign-in-and-accounts.md · **Depends on**: T081

## Context
Nudge's `LoginPage.jsx` (`SSO_NOTICES`, linking steps) and its `login.sso.*` texts in the three languages.

## Objective
A person signs in with the NAS from the sign-in screen and understands every way it can end.

## Steps
1. **Button**: a link to `/api/auth/oidc/start` (a page load, not a request), "Sign in with {{name}}", above the email form when both are on, with a separator; alone when it is the only one.
2. **Results** from `/login?sso=…`, removed from the address at once: `pending` → the waiting step; `link` → linking; `done` → the session restored on load, or the `failed` text if there is none; the
   rest, nudge's text. An unknown one reads as `failed`. `sso` from the email form: "use the button".
3. **Linking**: `link/start` once, even if React mounts twice; then code or password with nudge's texts, resend included; `expired` and `method_off` go back to the button with their text.
4. **Users and access**: the SSO row, disabled without connection data and with a link to the guide; NAS username of the accounts and requests; method read-only for SSO accounts, no link action. SSO is not offered when creating.
   Register-and-enter for SSO warns that it gives access to the doors at once.
5. **Door PIN** (`PinSetup`): SSO accounts prove it with a code. **Profile**: no password button for them.
6. Texts in `en`, `es`, `gl`.

## DoD
1. `make lint-frontend build-frontend` clean; `make test-frontend` green within its thresholds.
2. Tests: each result; the address clean after loading; linking with each proof and error; button alone, with the form, absent; the door PIN of an SSO account.
3. Seen in the browser on the dev stack against the fake NAS, at 320 px and desktop, light and dark.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T082/frontend.txt` | all green |
| 2 | Screens | browser | `docs/tasks/evidence/T082/*.png` | as DoD 3 |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/auth/sso.js` | New |
| `platform/frontend/src/pages/{LoginPage,AccessPage,UsersPage}.jsx`, `pages/admin/{UserDialogs,WaitingUsers}.jsx`, `auth/AuthContext.jsx`, `devices/PinSetup.jsx`, `i18n/*.json` | Change, with tests |

## Execution evidence
**Date**: 2026-12-27
**Files**: as listed, plus `pages/admin/methodOf.js` (how an account signs in, for the two lists and the dialog), `UserDialogs.module.css`, `LoginPage.module.css`, `test/server.js`, and the `platform-frontend` and
`platform-architecture` skills.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Lint, tests with coverage, build | `frontend.txt` | green |
| 2 | A walk in Chromium against a fake NAS on a throwaway server: `pending`, reload, NAS down, approval, `done`, link with the emailed code (one email), only SSO, no connection data. Each screen at 1280 and 320 px, light and dark; no console error, nothing wider than the screen | `*.png` | as DoD 3 |

Eight protections removed one at a time in a copy (`link/start` asked once, clean address, own results only, end of the linking, resend, SSO row disabled, method read-only, PIN by code): a test failed each time.

### Decisions
- No text for "offline" next to the button: while the platform is known to be down, its connection layer already covers the page.
- No mark of the trip in `sessionStorage`: in nudge it keeps a link from elsewhere from undoing a sign-out; here signing out ends the session on the server, and `done` without one reads as `failed`.
- The PIN of an SSO account without a mail server: the usual advice, a password for the account, is not possible, so it gets the plain text.
- The texts are nudge's without its name. The hint of register-and-enter for SSO adds that it includes the doors.

## QA — APPROVED (round 1)

**Date**: 2026-12-27

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Lint and format of the four stacks | `docs/tasks/evidence/T082/qa/lint.txt` | PASS |
| 2 | Tests of what changed: 182; the new ones three times in a row | `docs/tasks/evidence/T082/qa/{targeted,repeat}.txt` | PASS |
| 3 | Whole frontend suite, 679 tests, thresholds met; `sso.js`, `methodOf.js`, `LoginPage`, `AccessPage`, `UserDialogs`, `WaitingUsers` and `PinSetup` at 100 % | `docs/tasks/evidence/T082/qa/frontend.txt` | PASS |
| 4 | Backend (1615 tests, 100 %), simulator (186), garage host tests | `docs/tasks/evidence/T082/qa/{backend,simulator,firmware}.txt` | PASS |
| 5 | Builds: frontend, garage firmware, production image (built for check 6) | `docs/tasks/evidence/T082/qa/{build,firmware,e2e}.txt` | PASS |
| 6 | Existing end-to-end suite on a stack of its own: 72 passed | `docs/tasks/evidence/T082/qa/e2e.txt` | PASS |
| 7 | Trips in Chromium, production image and fake NAS: `pending`, reload, approval, `done`, `no_email`, `no_account`, `email_changed`, `unavailable`, `off`, cancelled, crafted results, Back; linking with a password and with a code (one email), and without its cookie; door PIN of an SSO account changed with a code; "use its button"; a trip with the service worker in control. `email_taken`, `denied` and `limited` only in the unit tests | `docs/tasks/evidence/T082/qa/walk.txt` (`walk.spec.js`) | PASS |
| 8 | Screens at 320 px and desktop, light and dark: the implementer's, and new ones of access, users and sign-in; nothing wider than the screen | `docs/tasks/evidence/T082/*.png`, `docs/tasks/evidence/T082/qa/*.png` | PASS |
| 9 | 30 changes to the code, one at a time, in a copy: 24 noticed; of the other six, four change nothing a person would see and two are O1 | `docs/tasks/evidence/T082/qa/mutations.txt` | PASS |
| 10 | Rules and texts against nudge at `ea4d78c`; scope, skills, three languages | reading | PASS |

### Observations
- **O1**: two details of `LoginPage.jsx` are right but no test notices if they are lost. `{ replace: true }` when the address is cleaned: without it `/login?sso=…` stays in the history. `setNotice(null)` in `run`:
  without it an error of the email form shows together with the old message about the button.
- **O2**: `LoginPage.jsx`, over `LINK_OVER`: the comment "Answers that lead to another step instead of explaining an error" belongs to `STEPS`, two lines below, and now reads as if it described `LINK_OVER`.
- **O3**: the "How to do it" link of the access page leads to `platform/docs/nas-login.md` on `main`, which does not exist until T083 is done and this branch is merged.

**After QA**: O1, a test for each detail (removing either makes one fail); O2, the comment is back over `STEPS`. 680 tests, lint clean. O3 is T083.
