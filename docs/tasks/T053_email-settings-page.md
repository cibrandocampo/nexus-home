# T053 — The Email section in Settings

**Plan**: docs/plans/email-settings-in-web.md · **Depends on**: T052

## Context
T052 gives `GET/PUT /api/settings/email` and `POST /api/settings/email/test` (admin). Today
`platform/frontend/src/pages/SettingsPage.jsx` (`Services`) shows a line "Email: configured / not configured"
from `/api/system/status`. Follow `platform-frontend` (Mantine forms, TanStack Query, `ApiError`, i18n,
accessibility) and the plan's "Frontend" and "Recovery" sections.

## Objective
Admins edit the SMTP server in Settings, test it before saving, and never see the stored password.

## Step 1 — API module
`src/pages/admin/emailSettingsApi.js` (or next to the existing admin APIs): `useEmailSettings()` (query
`['settings','email']`), `useSaveEmailSettings()` (invalidates it and `['system','status']`),
`useTestEmailSettings()`.

## Step 2 — `EmailSection` (admins, in `SettingsPage`, replacing the email line in `Services`)
- Fields: Server (host), Port (number, 1–65535), Security (select: None / STARTTLS / SSL/TLS; choosing SSL
  proposes 465, STARTTLS 587 only if the port was the other default), User, Password (`PasswordInput`;
  placeholder "Saved" when `password_set`; a "Remove password" action when set; `password_unreadable` → an alert
  "The saved password can no longer be read: type it again"), Sender ("Name <address>").
- The binding rule mirrored: as soon as host, port, security or user differ from the loaded values, the "Saved"
  placeholder goes and the password becomes required (help text "Type the password again for a different
  server").
- Buttons: **Send test email** (sends the form; shows inline "Sent to {email}: check your inbox" or the reason
  translated — connect, tls, auth, sender_refused, recipient_refused, other — with the SMTP code when given;
  pending state up to 20 s) and **Save** (validation errors on the fields from the API's 422s, success toast).
- Empty host = email off: a short text under the field "Leave empty to turn email off".
- Warning for an admin who signs in with a code (`useAuth().user.auth_method === 'otp'`) when saving without a
  successful test of the current values: "Send a test email first: if this is wrong you will not receive your
  sign-in codes" (save stays possible).
- i18n `settings.emailServer.*` in en/es/gl.

## Step 3 — Login page
`email_not_configured` from login/start shows "Email is not set up on this platform: ask an administrator" (the
existing error mapping of `LoginPage`), i18n.

## Step 4 — Tests
`SettingsPage.test.jsx:12,91` (the yes/no line) rewritten for the section; new `EmailSection.test.jsx`: loads
values, "Saved" placeholder, changing the host makes the password required and the request carries it, keep
(no password field sent), remove, test success and each failure reason, save with 422 field errors, code-user
warning, non-admins see no section. `LoginPage` test for `email_not_configured`. MSW handlers.

## Step 5 — Browser check
Dev stack, admin signed in (credentials via `--env-file`, never printed), light and dark, desktop and 360 px:
the section filled from the imported Mailpit values; test email → success, the email in Mailpit; a wrong host →
the reason shown. Screenshots. Leave the dev settings as they were.

## Corrections from the refutation (override the steps above)
- The password becomes required on a host/port/security/user change **only when `password_set`** (Mailpit has
  none); clearing the host (email off) never requires it. Tests for both.
- Test failures read `reason` and `smtp_code` as top-level keys of the error (`ApiError`), not `details`.
- `password_required` (422, not a `validation_error`) is mapped onto the password field, translated.
- `email_not_configured` (503) and a slow test (over `SLOW_REQUEST_MS`) start a health check in `api/client.js`:
  harmless, no layer; tests must not assume no `/api/health` call.
- Remove the old `settings.email.yes/no` keys.

## Added on 2026-12-24 (user)
Field "Start of the subject" (optional, ≤ 50, placeholder `[nexus-home]`), last in the form, sent with the test too.
An empty port field must show its error on the field. Clearing the user of a server with a saved password sends
`password: ""`: without a user the password is of no use.

## DoD
1. From `platform/`: `make lint-frontend test-frontend build-frontend` pass, coverage kept.
2. Screenshots and the Mailpit delivery in `docs/tasks/evidence/T053/`.
3. `make e2e` passes (Settings labels changed).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Frontend | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T053/frontend.txt` | pass |
| 2 | Browser | Playwright on the dev stack | `docs/tasks/evidence/T053/section.md`, `*.png` | as described |
| 3 | e2e | `make e2e` | `docs/tasks/evidence/T053/e2e.txt` | pass |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/pages/admin/{emailSettingsApi.js,EmailSection.jsx,EmailSection.test.jsx}` | Create |
| `platform/frontend/src/pages/SettingsPage.jsx`, `SettingsPage.test.jsx` | Modify |
| `platform/frontend/src/pages/LoginPage.jsx` (+ test) | Modify |
| `platform/frontend/src/i18n/{en,es,gl}.json` | Modify |

## Execution evidence
**Date**: 2026-12-24
**Files**: `src/pages/admin/{EmailSection.jsx,emailSettingsApi.js,EmailSection.test.jsx}` — new; `SettingsPage.jsx`, `LoginPage.jsx`,
`api/client.js` (`ApiError.extra`), i18n, `test/server.js`.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | ESLint, 489 tests, build | `docs/tasks/evidence/T053/frontend.txt` | pass |
| 2 | Browser: light, dark, 360 px | `docs/tasks/evidence/T053/*.png` | reviewed |
| 3 | e2e | with T054 | — |

### Decisions
- QA round 1 (RETURNED, 2026-12-24): B1 with the user cleared the password still said "Saved" though it is removed →
  it says it will be removed; B2 the focus was lost after a failed test → the alert takes it. Both with tests.
- The browser check ran on the production image of the e2e stack instead of the dev stack (same Mailpit).
- Security is three visible options (`SegmentedControl`), not a select: there are only three.
- The password field is `autocomplete="new-password"`, so the browser does not fill in the admin's own.

## QA — round 2: APPROVED (2026-12-24)
489 tests; browser checks in three languages, light and dark, 360 and 1280 px; both new tests notice when their fix is removed.
