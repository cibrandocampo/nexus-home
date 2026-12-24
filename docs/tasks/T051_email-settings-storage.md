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

## Execution evidence
**Date**: 2026-12-23
**Files**:
- `platform/backend/app/core/crypto.py` — new: Fernet with `DEVICE_TOKEN_KEY`, neutral `Unreadable`.
- `platform/backend/app/devices/crypto.py` — same names on top of core; `decrypt_token` still raises
  `device_token_unreadable` (its 15 importers unchanged).
- `platform/backend/app/emails/models.py` + `alembic/versions/20261223_e5a91c3d7b20_email_settings.py` — the
  one-row table (check constraints `single_row`, `security_mode`, FK `updated_by` SET NULL); `app/models.py`.
- `platform/backend/app/emails/validation.py` — `validate_sender` (address with optional name; local domains such as
  `.lan`/`.test` allowed: `globally_deliverable=False, test_environment=True`; no CR/LF/NUL).
- `platform/backend/app/emails/settings.py` — `EmailConfig`, `usable`, `load`, `require` (503
  `email_not_configured`), `save` (KEEP / remove / replace), `import_from_env` (skips empty, `localhost`,
  `smtp.example.com`, an invalid `EMAIL_FROM`), `clear`, CLI `python -m app.emails.settings clear [--from-env]`.
- `platform/backend/app/emails/sender.py` — `send_email(db, …)`; memory backend: the row's sender or
  `DEFAULT_SENDER`; SMTP: `require` then `deliver`.
- `platform/backend/app/auth/router.py` — `_require_email` first in `_send_code` (before `LOGIN_EMAIL` and the code)
  and before `_sign_up`.
- `platform/backend/app/system.py` — `email_configured` = `usable(load(db))`.
- `platform/backend/app/main.py` — import at startup after `ensure_admin`; `app/core/config.py` — legacy comment.
- Tests: `tests/conftest.py` (`SMTP_HOST=""`), `tests/test_emails.py` and `tests/test_system_status.py`
  rewritten to rows, new `tests/test_email_settings.py` (33 tests).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend test-backend` | `docs/tasks/evidence/T051/backend.txt` | PASS: ruff clean, 906 passed |
| 2 | Migration up/down | `docs/tasks/evidence/T051/dev.txt` | PASS: upgrade at start, downgrade -1 and upgrade head |
| 3 | Import and delivery | `docs/tasks/evidence/T051/dev.txt` | PASS: imported on the first start (and after the table was recreated), not on the third; a code email sent with the stored row reached Mailpit |

### Decisions
- Sender validation allows special-use and local domains: a home SMTP server or a test domain is legitimate here.
- The delivery check used `send_email` in the dev backend container to a throwaway address instead of a sign-in
  request: the dev database has no code user, and no dev data is changed for it.
- `DEFAULT_SENDER` is only used by the memory backend (tests); SMTP never sends without a stored sender.

## QA — RETURNED (round 1)

**Date**: 2026-12-23

Working tree snapshot: `docs/tasks/evidence/T051/qa/tree.txt`. Note: T052 work (`app/core/errors.py`,
`app/core/ratelimit.py`, `app/emails/router.py`, `app/emails/schemas.py`) appeared in the same working tree
during this QA; the runs below include it.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend` (ruff check + format) | `docs/tasks/evidence/T051/qa/lint.txt` | PASS |
| 2 | Targeted tests (email settings, emails, system status, auth login, lifespan, provision) | `docs/tasks/evidence/T051/qa/targeted.txt` | PASS (147 passed) |
| 3 | Full backend suite with coverage (one run) | `docs/tasks/evidence/T051/qa/full-coverage.txt` | PASS (906 passed, 97% ≥ 95%) |
| 4 | Coverage of the new T051 lines | `docs/tasks/evidence/T051/qa/full-coverage.txt` | FAIL: `emails/settings.py` 166-173, 188; `emails/validation.py` 25-26 |
| 5 | Migration down/up + `alembic check` (app_test) | `docs/tasks/evidence/T051/qa/migration.txt` | PASS (no drift; constraints and FK SET NULL as specified) |
| 6 | Recovery CLI `clear --from-env` / `clear` / no command (app_test) | `docs/tasks/evidence/T051/qa/cli.txt` | PASS (row imported, then removed; usage error exit 2) |
| 7 | Dev stack: imported on an empty table, not on restart with a row | `docs/tasks/evidence/T051/qa/dev.txt` | PASS (row unchanged, no import line after the restart) |
| 8 | Real `login/start` over SMTP (app_test, lifespan import): code reaches Mailpit; unconfigured → 503 and no new code | `docs/tasks/evidence/T051/qa/dev.txt` | PASS (Mailpit 1 message, From "My App"; 503 `email_not_configured`; 1 code row) |
| 9 | Security review: password never logged/returned, 503 before `LOGIN_EMAIL` and `issue_code`, before `_sign_up`; sender CR/LF rejected; single worker so no import race | code review + tests in `tests/test_email_settings.py` | PASS |

### Blockers
- **B1**: `platform/backend/app/emails/validation.py:25-26` — the `EmailNotValidError` branch ("The sender's email
  address is not valid") has no test: every invalid case in `test_invalid_senders` is rejected earlier (empty,
  no `@`, CR/LF, length). Expected a case that passes `parseaddr` with an `@` but fails `validate_email`
  (e.g. `Name <a@@mail.test>` or `x@-bad.test`). Evidence: `full-coverage.txt`, `validation.py ... 25-26`.
- **B2**: `platform/backend/app/emails/settings.py:166-173` — `_main` (the real CLI path: session, `clear`,
  engine dispose) is never executed by a test: `test_the_command_line` monkeypatches `_main`. Step 6 asks for the
  CLI tested "with `python -m` in a subprocess or by calling its `main`". Expected a test that runs the real
  `_main`/`main` against the test database (it works: `cli.txt`). Line 188 (`if __name__ == "__main__":`) should
  carry `# pragma: no cover - exercised through main()` like `app/preflight.py:23`. Evidence: `full-coverage.txt`.

### Observations (non-blocking)
- `EmailConfig` is a dataclass with the default `repr`: the plaintext password would appear if a config is ever
  logged or shown in a traceback. `password: str | None = field(repr=False)` closes that.
- `system.status` calls `load()` for admins: with an unreadable password every status request logs the warning
  again (per call, as specified); consider whether the Settings page polling makes it noisy.
- `app/main.py`: ruff wrapped `import_from_env(db)` around the trailing comment (`db\n)  # an upgrade…`); a comment
  line above the call reads better.
- `test_password_keep_remove_replace` and `test_core_crypto_round_trip_and_a_changed_key` each cover more than one
  concept (test-discipline: one concept per test).
- The T052 changes now in the working tree must not go into the T051 commit.

### Round 2 (QA returned B1, B2)
- B1: `test_invalid_senders` gains `Name <a@@mail.test>` and `x@-bad-.test` (rejected by `validate_email`).
- B2: `test_the_command_runs_against_the_database` runs the real `_main(from_env=True)` (its own session) against
  the test database; `if __name__ == "__main__":` marked `# pragma: no cover - exercised through main()`.
- Observations taken: `EmailConfig.password` is `field(repr=False)` (a test checks the repr); the lifespan comment
  sits on its own line.
- The T052 work in progress was moved out of the tree for this round (restored after the commit).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-backend coverage-backend` | `docs/tasks/evidence/T051/backend-round2.txt` | PASS: 910 passed, total 99 %; `app/emails/*` and `app/core/crypto.py` 100 % |

## QA — APPROVED (round 2)

**Date**: 2026-12-23

Working tree snapshot: `docs/tasks/evidence/T051/qa/tree-r2.txt` (no T052 files: no `app/emails/router.py`,
`app/emails/schemas.py`; `app/core/errors.py` and `app/core/ratelimit.py` are the unmodified tracked files of `main`).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1: `test_invalid_senders` has `Name <a@@mail.test>` and `x@-bad-.test`, which pass `parseaddr` and the `@` check and fail `validate_email`; `validation.py` 100 % | `docs/tasks/evidence/T051/qa/r2-lint-coverage.txt` | PASS |
| 2 | B2: `test_the_command_runs_against_the_database` calls the real `_main(from_env=True)` (own session, engine dispose) and checks the imported row; `__main__` guard has the pragma; `settings.py` 100 % | `docs/tasks/evidence/T051/qa/r2-lint-coverage.txt` | PASS |
| 3 | `make lint-backend` (ruff check + format) | `docs/tasks/evidence/T051/qa/r2-lint-coverage.txt` | PASS |
| 4 | Full backend suite with coverage (single run) | `docs/tasks/evidence/T051/qa/r2-lint-coverage.txt` | PASS (910 passed, 99 %; every T051 file fully covered) |
| 5 | `EmailConfig.password` is `field(repr=False)`, tested by `test_the_config_never_shows_its_password` | code + same run | PASS |

Checks 5-9 of round 1 (migration, CLI, dev stack, real login over SMTP, security review) are not affected by the
round-2 changes (tests, a pragma, `repr=False`, a comment) and stand.

### Observations (non-blocking)
- Remaining uncovered lines are outside the T051 diff: `app/core/config.py:125-126` (`_valid_fernet_key`'s
  `except ValueError`, same in round 1, untouched since `main`) and a partial branch `app/devices/poller.py:112->114`
  (not in round 1's report: timing-dependent). Worth a `/fix` later, not a T051 blocker.
- Round-1 observation on one concept per test (`test_password_keep_remove_replace`,
  `test_core_crypto_round_trip_and_a_changed_key`) still open.
