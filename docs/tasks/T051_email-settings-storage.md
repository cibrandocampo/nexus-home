# T051 — Email settings in the database: storage, import, sender

**Plan**: docs/plans/email-settings-in-web.md · **Depends on**: none

## Context
The SMTP server is read from environment variables (`platform/backend/app/core/config.py`: `email_from`,
`smtp_host`, `smtp_port`, `smtp_user`, `smtp_password`, `smtp_tls`, `smtp_timeout_seconds`) by
`app/emails/sender.py` and `app/system.py` (`email_configured`). The plan (approved 2026-12-23) moves them to a
one-row table edited from the web (later tasks). This task is the backend foundation: no endpoint, no UI.
Read the plan's Design (Storage, Upgrade path, No configuration) first; follow `platform-backend` (models,
migrations, settings) and `platform-security` (secrets).

## Objective
Email settings live in `email_settings`; the password is encrypted with `DEVICE_TOKEN_KEY`; the old variables
seed an empty table at startup; the sender and the status read the database; an unconfigured SMTP platform
answers 503 `email_not_configured` at login/start before spending anything.

## Step 1 — Crypto helper to core
- `app/core/crypto.py`: the Fernet helper of `app/devices/crypto.py` (key `DEVICE_TOKEN_KEY`): `encrypt(text) ->
  str`, `decrypt(text) -> str` raising a neutral `Unreadable` exception (no `AppError`).
- `app/devices/crypto.py` keeps `encrypt_token` / `decrypt_token` / `TOKEN_UNREADABLE` on top of it
  (`decrypt_token` turns `Unreadable` into `TOKEN_UNREADABLE`), so its 15 importers do not change.

## Step 2 — Model and migration
- `app/emails/models.py` `EmailSettings` (`email_settings`, `id` = 1 by a check constraint): `host`
  (String(253), `""` = off), `port` (int), `security` (enum `none`/`starttls`/`ssl`), `username` (String(254),
  nullable), `password_encrypted` (Text, nullable, Fernet text), `sender` (String(254)), `updated_at`,
  `updated_by` (FK users, `ondelete="SET NULL"`). Registered in `app/models.py`.
- Alembic migration (`platform/backend/alembic/versions/`, follow the latest file's style), with downgrade.

## Step 3 — `app/emails/settings.py`
- `EmailConfig` (dataclass: host, port, security, username, password (decrypted or None), sender,
  `password_unreadable: bool`).
- `async load(db) -> EmailConfig | None`: None when no row or host empty; an unreadable password →
  `password=None, password_unreadable=True` (logged once per call, without the value).
- `async save(db, *, host, port, security, username, password: str | None | KEEP, sender, user)` (KEEP = keep the
  stored password; `""` removes; a value encrypts). Used by T052.
- `async import_from_env(db) -> bool`: if no row, `smtp_host` set, not `localhost` and not `smtp.example.com`
  (placeholder: log a warning and skip), write a row from `email_from`, `smtp_*` and log "Email settings imported
  from the environment; manage them in Settings". Returns whether it imported.
- A CLI: `python -m app.emails.settings clear [--from-env]` (removes the row; with `--from-env` imports at once),
  printing what it did. Used by the recovery doc (T054).

## Step 4 — Startup
`app/main.py` lifespan: after `ensure_admin`, `await import_from_env(db)`. `config.py`: the `email_from` and
`smtp_*` fields get a comment "legacy: only seed an empty email_settings table (app/emails/settings.py)";
`smtp_timeout_seconds` and `email_backend` stay as they are.

## Step 5 — Sender and login
- `send_email(db, to, template, lang, context)`: `email_backend == "memory"` → From = the row's sender or the
  default `nexusHome <no-reply@localhost>`, kept in `outbox` as today. SMTP → `load(db)`; None or no usable config
  → raise `EMAIL_NOT_CONFIGURED` (`AppError` 503 `email_not_configured`, "Email is not set up on this platform").
  `build_message` takes the sender as an argument.
- `auth/router.py`:
  - `_send_code`: first `config = await email_settings.load(db)` (skip in memory mode) and raise
    `EMAIL_NOT_CONFIGURED` **before** `LOGIN_EMAIL.hit` and `otp.issue_code`; then send with `db`.
  - `login_start`: for an unknown address with self-signup on, check the configuration (SMTP mode) before
    `_sign_up` (no empty account when no code can be sent). Password users keep getting `method: "password"`.
- `system.py`: `email_configured` = `load(db)` is not None (and its password readable when it has a username).

## Step 6 — Tests (rewrite, never delete)
- `tests/test_emails.py:32` (`settings.email_from`) and `:131-175` (security modes, refused connection, Mailpit
  delivery: `smtp_*` on Settings) → write an `email_settings` row instead (a fixture helper).
- `tests/test_system_status.py:122,132,150` (`SMTP_HOST` env) → rows.
- New `tests/test_email_settings.py`: crypto round trip and a wrong key (`Unreadable`, device helper still
  `device_token_unreadable`); `load` (none, host empty, unreadable password); `save` keep/remove/replace;
  `import_from_env` (no row + env → row; row present → untouched; `localhost`, `smtp.example.com`, empty → none);
  the CLI (`clear`, `clear --from-env`, run with `python -m` in a subprocess or by calling its `main`).
- Login with SMTP backend and no row → 503 `email_not_configured`, no code row, the `LOGIN_EMAIL` limit not hit
  (three attempts, then a configured one still sends), self-signup: no user created; password user → `method:
  password`.
- Migration up/down (the existing migration test pattern, if any; otherwise `alembic upgrade head` / `downgrade
  -1` in the backend container).

## Corrections from the refutation (override the steps above)
- Line numbers: `tests/test_system_status.py:122,142`; `tests/test_emails.py:107-111` also asserts the From set
  through `settings.email_from` (memory mode: now a row or the default From).
- The backend tests run in the dev backend container, which has `SMTP_HOST=mailpit` (dev and CI): every lifespan
  test would import into app_test. `tests/conftest.py` sets `SMTP_HOST=""` (with the other env defaults) so the
  empty-database assumption holds; import tests set the variables they need with `monkeypatch`.
- One helper decides "usable": `email_settings.usable(config)` = a row, a non-empty host, and a readable password
  when a username is set. `_send_code`, `send_email` and `system.py` (`email_configured`) all use it.
- Rate-limit assertions need `monkeypatch.setattr(get_settings(), "rate_limit_enabled", True)` (as
  `tests/test_ratelimit.py`), since conftest disables limits: hit login/start three times unconfigured, then the
  configured attempt still sends (`LOGIN_EMAIL` is 3 per hour).
- The import validates `EMAIL_FROM` with the same sender validator T052 uses (`app/emails/validation.py`, created
  here): an invalid one is not imported (warning logged), so an unchanged Save never fails on an imported value.

## DoD
1. From `platform/`: `make lint-backend` and `make test-backend` pass (one backend suite at a time), coverage
   thresholds kept.
2. `make migrate`-equivalent in the dev stack applies and reverts the migration (commands in `dev-workflow`).
3. Dev stack restarted: the backend log shows the import from `SMTP_HOST=mailpit` once; a second restart does not
   import again; a sign-in code still reaches Mailpit (`curl` Mailpit API).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint + tests | `make lint-backend test-backend` | `docs/tasks/evidence/T051/backend.txt` | pass |
| 2 | Migration up/down | alembic in the dev backend container | `docs/tasks/evidence/T051/migration.txt` | both succeed |
| 3 | Import and delivery | dev restart ×2, login/start, Mailpit API | `docs/tasks/evidence/T051/dev.txt` | imported once, code delivered |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/core/crypto.py` | Create |
| `platform/backend/app/devices/crypto.py` | Modify (on top of core) |
| `platform/backend/app/emails/{models,settings}.py` | Create |
| `platform/backend/app/models.py`, `app/main.py`, `app/core/config.py`, `app/emails/sender.py`, `app/auth/router.py`, `app/system.py` | Modify |
| `platform/backend/alembic/versions/<new>_email_settings.py` | Create |
| `platform/backend/tests/{test_emails,test_system_status}.py` | Modify |
| `platform/backend/tests/test_email_settings.py` | Create |
