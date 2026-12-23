# T052 — Email settings API: read, save, send a test

**Plan**: docs/plans/email-settings-in-web.md · **Depends on**: T051

## Context
T051 stores the settings (`app/emails/settings.py`: `load`, `save`, `EmailConfig`). This task adds the admin
endpoints the Settings page will use. Read the plan's "API" section; follow `platform-api` (routes, error
envelope, validation) and `platform-security` (admin only, secrets never returned, rate limits).

## Objective
`GET/PUT /api/settings/email` and `POST /api/settings/email/test` work for admins, never return or misdirect the
stored password, and explain test failures with a reason code.

## Step 1 — Schemas and router (`app/emails/router.py`, prefix `/settings/email`, `RequireAdmin`)
- `EmailSettingsOut`: `host`, `port`, `security`, `username`, `sender`, `password_set`, `password_unreadable`,
  `updated_at` (all empty/defaults when no row: host `""`, port 587, security `starttls`).
- `EmailSettingsIn` (`extra="forbid"`): `host` (`""` or RFC 1123 hostname — single-label names like `mailpit`
  valid — or an IPv4/IPv6 literal, ≤ 253, no scheme/port/spaces), `port` 1–65535, `security` enum, `username`
  (≤ 254, `""` → None), `password` (optional; ≤ 256; absent = keep, `""` = remove), `sender` (a valid address
  with optional display name, `email.utils.parseaddr` + the project's email validator, ≤ 254; required when host is
  set).
- Binding rule: `password` absent is allowed only if host, port, security and username (None == `""`) equal the
  saved row; otherwise 422 `password_required` (when the saved row has a password; with none stored, absent means
  "no password"). Same rule for the test.
- `GET` → out. `PUT` → `save(...)` with the user, → out. Host `""` saves "email off" (other fields kept as sent).
- Registered in `app/main.py` (`/api`).

## Step 2 — Test send
- `POST /api/settings/email/test` body = `EmailSettingsIn` (host required here). Rate limit `EMAIL_TEST_USER`
  5/min per admin (add to `core/ratelimit.py` and its `ALL`).
- Builds an `EmailConfig` from the body (stored password per the binding rule), renders template `email_test`
  (new: `app/emails/templates/email_test/{en,es,gl}.{subject.txt,body.txt,body.html}`, following an existing
  template, in the admin's language: "This is a test from nexusHome: email works."), sends to the admin's own
  address under `asyncio.timeout(20)`.
- Answers `{ "ok": true }` or 400 `email_test_failed` with `details: {reason, smtp_code?}` — `reason` among
  `connect` (OSError not TLS, timeout), `tls` (`ssl.SSLError`, aiosmtplib TLS errors, `SMTPNotSupported` for
  STARTTLS) — checked **before** connect —, `auth` (`SMTPAuthenticationError`), `sender_refused`,
  `recipient_refused`, `other`. No exception text in the answer or the log (type only).
- `AppError` gains optional `details: dict` passed into the error body by the handler (`core/errors.py`,
  `error_body`); documented in `platform-api`'s error section.

## Step 3 — Tests (`tests/test_email_settings_api.py`)
Roles (anonymous 401, user 403, admin 200); GET empty and filled (no password in any answer, `password_set`);
PUT validation (bad host with scheme/port, single-label ok, port range, bad sender, sender required with host),
keep/remove/replace password; binding: change host/port/security/username without a password → 422
`password_required`, same with it → saved; host `""` → off and `/api/system/status` says not configured. Test:
success against an in-process SMTP stub or Mailpit (the existing Mailpit test pattern) delivering to the admin;
each reason mapped with aiosmtplib errors simulated (monkeypatch `aiosmtplib.send`), timeout → `connect`; the
stored password used only under the binding rule; rate limit 429 on the 6th.

## Corrections from the refutation (override the steps above)
- **Error mapping for aiosmtplib 5.1.3** (checked in the container): classify by walking the exception and its
  `__cause__` chain. `ssl.SSLError` anywhere in the chain → `tls` (in `ssl` mode a handshake failure arrives as
  `SMTPConnectError` caused by the `SSLError`); a plain `SMTPException` whose message says STARTTLS is not
  supported → `tls` (aiosmtplib does not use `SMTPNotSupported` for it); `SMTPAuthenticationError` → `auth`;
  `SMTPSenderRefused` → `sender_refused`; `SMTPRecipientsRefused` (plural, what `send()` raises) →
  `recipient_refused`, its code from `exc.recipients[0].code`; `SMTPConnectError`, `SMTPConnectTimeoutError`,
  `SMTPTimeoutError`, `TimeoutError`, other `OSError` → `connect`; anything else → `other`. Tests include
  `SMTPConnectError` caused by `ssl.SSLError` → `tls`, and the STARTTLS message → `tls`.
- **No `details` dict**: `details` already means a list of `{loc, message}`. `AppError` gains an `extra` dict passed
  to `error_body(**extra)` (top-level keys): `email_test_failed` carries `reason` and `smtp_code`. The
  `platform-api` skill documents `extra` keys and adds `password_required` (422) and `email_test_failed` (400) and
  `email_not_configured` (503) to its status table.
- **Binding rule only when a password is saved**: with no stored password, an absent password means "none" whatever
  the host. **Host `""` (email off)** skips the binding rule and the other validations; the stored password is
  kept (a later non-empty host differs from `""` and needs it again). Tests for both.
- The test endpoint always uses real SMTP, whatever `EMAIL_BACKEND` (the reason tests monkeypatch
  `aiosmtplib.send`).
- Text fields use the NUL-refusing types of `core/types.py`; the sender validator lives in
  `app/emails/validation.py` (created by T051).
- Rate-limit test: `monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)`.

## DoD
1. From `platform/`: `make lint-backend test-backend` pass, coverage kept.
2. Dev stack (admin via `--env-file`, never printed): `curl` GET, PUT the Mailpit values back unchanged, POST
   test → `ok`, the email in Mailpit; POST test with host `nope.invalid` → `email_test_failed` `connect`.
   Leave the dev settings as they were.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint + tests | `make lint-backend test-backend` | `docs/tasks/evidence/T052/backend.txt` | pass |
| 2 | Live API | curl against the dev stack + Mailpit API | `docs/tasks/evidence/T052/api.txt` | as described |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/emails/{router,schemas}.py` | Create |
| `platform/backend/app/emails/templates/email_test/*` | Create (en, es, gl) |
| `platform/backend/app/core/{errors,ratelimit}.py`, `app/main.py` | Modify |
| `platform/backend/tests/test_email_settings_api.py` | Create |
