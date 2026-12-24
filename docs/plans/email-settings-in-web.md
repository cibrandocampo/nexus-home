# Email server settings in the web

## Context

The platform sends one kind of email today, the sign-in and sign-up codes (`app/auth/router.py` →
`app/emails/sender.py`). The SMTP server is configured with environment variables (`SMTP_HOST`, `SMTP_PORT`,
`SMTP_USER`, `SMTP_PASSWORD`, `SMTP_TLS`, `EMAIL_FROM`, read by `app/core/config.py`): changing it means editing
`.env` on the NAS and restarting the container, and Settings only says "configured / not configured"
(`app/system.py`, `email_configured` = a host other than `localhost`). The user wants it set from the web
(2026-12-23).

## Decisions confirmed with the user

| Topic | Decision | Why |
|-------|----------|-----|
| Source of truth | The database, edited in Settings by admins. The `SMTP_*` / `EMAIL_FROM` variables leave `.env.example` and the docs | One place; no restart to change it |
| Upgrade | On start, if the database has no email settings yet and the old variables are set, they are imported once | Nothing breaks on upgrade (the NAS has them in `.env`) |
| Password | Encrypted in the database with the platform's key for secrets at rest (`DEVICE_TOKEN_KEY`, already used for the device tokens); never sent back to the browser, never sent to a server other than the saved one | A database backup does not leak it |
| Subject (2026-12-24) | An optional **start of the subject**, e.g. `[nexus-home]`, put before every subject. Empty by default: the subjects stay as they are | Tell the platform's emails apart and filter them in the inbox. Not the whole subject: it carries the code and the reader's language |
| Test | A "Send test email" button: sends to the admin's own address with the values in the form, before saving, and says why it failed | See a wrong host or password at once, not at the next sign-in |

## Design

### Storage
- New table `email_settings` (one row, `id = 1`): `host`, `port`, `security` (`none` / `starttls` / `ssl`),
  `username` (nullable), `password_encrypted` (nullable, Fernet text like `devices.token_encrypted`), `sender` (the From, e.g.
  `nexusHome <no-reply@example.com>`), `subject_prefix` (≤ 50, one line, `""` = none), `updated_at`, `updated_by` (user id, nullable on user deletion).
  Alembic migration.
- Encryption: the Fernet helper of `app/devices/crypto.py` moves to `app/core/crypto.py` (devices import it from
  there) and encrypts with `DEVICE_TOKEN_KEY`, the key production already requires and the docs say to back up
  with the database. The core helper raises a neutral error on an unreadable value; devices turn it into
  `device_token_unreadable` as today, the email `load()` into "password unreadable". `docs/configuration.md` is
  updated in two places (the `DEVICE_TOKEN_KEY` row and Backups): the key also decrypts the SMTP password, and
  losing it means typing the password again. Rotating
  `SECRET_KEY` (harmless today) stays harmless. A password that does not decrypt (the key was lost) is treated as
  missing: Settings says "password must be entered again", sending fails with `email_not_configured`.
- `app/emails/settings.py`: `load(db) -> EmailConfig | None` (decrypted, used by the sender), `save(db, data,
  user)`, `import_from_env(db)`. The sender reads the configuration from the database on each send (one
  primary-key read; emails are rare). `send_email(db, to, template, lang, context)` (the caller, `auth/router.py`,
  passes its session).
- No configuration: with `EMAIL_BACKEND=memory` (backend tests, whose database is empty) the sender uses a fixed
  default From (`nexusHome <no-reply@localhost>`) and keeps the message as today. With SMTP and no usable row
  (fresh install, unreadable password), login/start answers **503 `email_not_configured`** (no bare 500). The check
  is the first thing `_send_code` does (`auth/router.py`): before the `LOGIN_EMAIL` rate-limit hit and before
  `otp.issue_code`, so attempts against an unconfigured platform neither spend the address's emails nor leave codes;
  a new self-signup address is refused before `_sign_up` (no empty account). Password users still get
  `method: "password"`, and the login page shows it translated ("Email is not set up on this platform: ask an
  administrator").
- Email can be turned off: an empty host means "not configured" (PUT accepts it; the other fields are then
  ignored), as `SMTP_HOST` empty did.

### Upgrade path (env → database)
- At startup (the lifespan, after migrations) `import_from_env`: if there is no row and `SMTP_HOST` is set and not
  `localhost`, a row is written from the old variables (`EMAIL_FROM`, `SMTP_*`), logged once ("email settings
  imported from the environment; manage them in Settings"). With a row present the variables are ignored.
  The `.env.example` placeholder host `smtp.example.com` is not imported (a warning is logged).
- `config.py` keeps reading those variables only for this import (marked legacy); they stay for good as the seed of fresh
  databases (dev, e2e, a scripted install), documented as such in `configuration.md` ("only read once, when the
  database has no email settings"); `.env.example`,
  `docs/configuration.md`, `docs/deployment.md` drop them and say "Settings → Email". The dev and e2e composes
  keep `SMTP_HOST=mailpit` etc.: their fresh databases are seeded by the same import, so Mailpit keeps working
  with no clicks.
- `EMAIL_BACKEND=memory` (tests) stays an environment switch: it is not a server setting.

### API (admin only, `platform-api` conventions)
- `GET /api/settings/email` → `{host, port, security, username, sender, subject_prefix, password_set: bool,
  password_unreadable: bool, updated_at}` (404-free: an empty form when nothing is set).
- `PUT /api/settings/email` → validates (host: empty (email off) or a hostname (RFC 1123 labels, single-label
  names such as `mailpit` allowed, no scheme or port) or an IP, ≤ 253; port 1–65535; security enum; sender a
  valid address with optional name, ≤ 254; username ≤ 254; password ≤ 256) and saves. Password field
  semantics: absent = keep the stored one, `""` = remove it, a value = replace it.
- **The stored password only goes to the stored server**: on PUT and on the test, "absent = the stored one" is
  allowed only when host, port, security and username equal the saved row (a saved username `None` and an empty
  one in the form are equal); a TLS downgrade is therefore a change and needs the password; otherwise the password is required (422
  `password_required`) and the form clears its "saved" placeholder as soon as one of those fields changes. A
  stolen admin session cannot point the saved password at another server.
- `POST /api/settings/email/test` → body = the same fields as PUT (password absent = use the stored one); sends
  a short test email (template `email_test`, en/es/gl, the admin's language) to the admin's own address with
  those values, without saving. Answers `{ok: true}` or an error `email_test_failed` with a `reason` among
  `connect` (host/port unreachable or timeout), `tls` (TLS handshake/STARTTLS), `auth` (login refused),
  `sender_refused`, `recipient_refused`, `other`, plus the SMTP reply code when there is one. TLS errors
  (`ssl.SSLError`, aiosmtplib's TLS errors, `SMTPNotSupported` for a server without STARTTLS) are checked
  before the generic `OSError` → `connect`. The whole test runs under `asyncio.timeout(20)` (aiosmtplib's
  timeout is per step); the frontend waits for it. No raw exception
  text (it can quote addresses). Rate limited per admin (5/min).
- `GET /api/system/status`: `email_configured` comes from the database (a row with a host).

### Recovery
If the settings are saved wrong and every admin signs in with a code, nobody can sign in. `deployment.md`
documents the way back: put the `SMTP_*` lines back in `.env`, `docker compose up -d` (recreates the
container with them), then `docker compose exec app python -m app.emails.settings clear --from-env` (removes the
row and imports the container's variables at once). `clear` alone turns email off. Settings also warns an admin who signs in with a code before saving untested values ("Send a test email
first: if this is wrong you will not receive your sign-in codes").

### Frontend
- Settings page, admin part: an **Email** section replacing the "configured: yes/no" line: the form (host, port,
  security select, user, password with "saved" placeholder and a "Remove password" action when one is set,
  sender, start of the subject), **Send test email** and **Save**. The test result shows inline ("Sent to you@…: check your inbox" /
  the reason translated). i18n en/es/gl. Uses the existing form patterns (Mantine form, `ApiError` mapping).

## Scope
### Included
Table, migration, encryption, import, three endpoints, sender reading the database, Settings section, tests
(backend unit + integration with Mailpit in e2e: save, test send, a sign-in code arrives), docs, CHANGELOG.
### Not included
Other email kinds, OAuth2 SMTP (Gmail XOAUTH), per-language senders, a key rotation tool.

## Affected areas
| Area | Impact |
|------|--------|
| platform/backend | `email_settings` model + migration, `emails/settings.py`, sender, `system.py`, new router, lifespan import, `config.py` legacy fields |
| platform/frontend | Settings email section, API module, i18n |
| platform/e2e | spec: configure Mailpit from the web, test email, sign-in code arrives |
| docs | `configuration.md`, `deployment.md`, `.env.example`, CHANGELOG, skills (`platform-backend` emails, `platform-security` secrets) |

## Implementation order
1. Backend: model, migration, encryption, `settings.py`, import at startup, sender from the database, status.
2. Backend: the three endpoints with tests.
3. Frontend: the Settings section.
4. e2e, docs, `.env.example`, skills, CHANGELOG.

## Testing strategy
Unit: encryption round trip and a wrong key, import rules (no row + env → row; row present → untouched;
`localhost` → nothing), validation, password keep/remove/replace, test-send error mapping (aiosmtplib errors
simulated). Integration: the endpoints with roles (non-admin 403). e2e against Mailpit: the import seeded it;
change the sender from the web, send a test, request a sign-in code, both arrive with the new sender. The spec
puts the seeded values back afterwards (one shared database, `workers: 1`).

## Risks
- Losing `DEVICE_TOKEN_KEY` makes the stored password unreadable (and the device tokens, as today): surfaced in
  Settings and as `email_not_configured`, not silent.
- The test endpoint can be used to probe hosts from the server (SSRF-like): admin only, rate limited, SMTP only,
  answer reduced to a reason code.
- Misconfiguration locks out code-login users: the warning before saving, the test button, and the console
  recovery above; the import keeps the current working setup on upgrade.

## Refutation

Round 1 (refuter): O1 the stored password could be sent to any host through the test or PUT → only with the
saved host, port and username (`password_required`). O2 a second key derived from `SECRET_KEY` → the existing
`DEVICE_TOKEN_KEY` and its Fernet helper. O3 no configuration undefined → memory default From, 503
`email_not_configured`, `send_email(db, …)`. O4 lock-out of code-only admins → console recovery + warning before
saving. O5 `cryptography` is already direct → claim removed. O6 existing tests listed. O7 TLS error mapping
and an overall 20 s timeout. O8 placeholder host not imported, empty host = off, legacy variables kept as a
seed. O9 the e2e spec restores the settings.

Round 2: O1 where the 503 is checked (before the rate limit, the code and a sign-up) → stated. O2 the tests to
rewrite listed. O3 recovery steps completed (the variables back in `.env`, recreate, `clear --from-env`). O4
`security` added to the fields that bind the stored password. O5 `configuration.md` updates listed. O6
single-label hosts valid. O7 neutral error from the core crypto helper.
