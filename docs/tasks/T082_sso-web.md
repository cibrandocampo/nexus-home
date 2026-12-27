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
