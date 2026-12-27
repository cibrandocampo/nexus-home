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
