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
