# T054 — Email settings end to end, docs and the move off .env

**Plan**: docs/plans/email-settings-in-web.md · **Depends on**: T053

## Context
T051–T053 move the SMTP settings to the database and the Settings page. The e2e stack
(`platform/e2e/docker-compose.yml`) sets `SMTP_HOST=mailpit` etc., which now seed its fresh database (T051's
import). The docs still tell operators to put `SMTP_*` in `.env`.

## Objective
An e2e spec proves the web flow against Mailpit; `.env.example`, the docs, the skills and the CHANGELOG describe
the new place and the upgrade; the recovery is documented.

## Step 1 — `e2e/tests/email-settings.spec.js` (chromium project)
Admin (`loginAsAdmin`): Settings shows the imported Mailpit server; change the sender to `nexusHome Test
<test@example.com>` (password not needed: Mailpit has none), **Send test email** → success, the email in Mailpit
(the Mailpit helpers of `tests/helpers.js`) from the new sender; save; request a sign-in code for a code user →
it arrives from the new sender. `afterEach` puts the seeded sender back through the API (shared database,
`workers: 1`). A wrong host (`nope.invalid`) → the connect reason on screen.

The spec also sets the start of the subject (`[nexus-home]`) and checks it in both emails.

## Step 2 — Docs and config
- `platform/.env.example`: remove the SMTP block; one comment "Email server: Settings → Email (an older .env's
  SMTP_* values are imported once on the first start)".
- `platform/docs/configuration.md` line 13 (the first-steps sentence naming SMTP): email is set in Settings.
- `platform/docs/configuration.md`: SMTP rows become a "Legacy seed" note (read only when `email_settings` is
  empty); the `DEVICE_TOKEN_KEY` row and Backups: the key also decrypts the SMTP password, losing it means typing
  the password again.
- `platform/docs/deployment.md`: email set in Settings after the first sign-in; the upgrade (values imported once,
  then remove them from `.env`); **Recovery** steps (put `SMTP_*` back in `.env`, `docker compose up -d`, then
  `docker compose exec app python -m app.emails.settings clear --from-env`; `clear` alone turns email off).
- `platform/CHANGELOG.md` Unreleased: Added (email settings in Settings, test email), Changed (SMTP_* no longer
  configure email; imported once).
- Skills: `platform-backend` (emails: settings from the database, `send_email(db, …)`, memory default From,
  `email_not_configured`), `platform-security` (SMTP password encrypted with `DEVICE_TOKEN_KEY`, bound to the saved
  server), `platform-api` (`details` in errors, if T052 did not already).

## DoD
1. From `platform/`: `make lint` and `make e2e` pass; the new spec runs.
2. `grep -nE "SMTP_(HOST|PORT|USER|PASSWORD|TLS)|EMAIL_FROM" platform/.env.example` returns nothing (the
   `SMTP_TIMEOUT_SECONDS` and `DEV_MAILPIT_SMTP_PORT` lines stay); `grep -rnE
   "SMTP_(HOST|PORT|USER|PASSWORD|TLS)|EMAIL_FROM" platform/docs` only in the legacy seed note and the recovery
   steps.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint + e2e | `make lint && make e2e` | `docs/tasks/evidence/T054/e2e.txt` | pass, spec ran |
| 2 | Docs | the greps above | `docs/tasks/evidence/T054/greps.txt` | as described |

## Files
| File | Action |
|------|--------|
| `platform/e2e/tests/email-settings.spec.js` | Create |
| `platform/.env.example`, `platform/docs/{configuration,deployment}.md`, `platform/CHANGELOG.md` | Modify |
| `.claude/skills/{platform-backend,platform-security,platform-api}/SKILL.md` | Modify |

## Execution evidence
**Date**: 2026-12-24
**Files**: `e2e/tests/email-settings.spec.js` — new; `e2e/tests/helpers.js` (`mailTo`); `.env.example`, `docs/{configuration,deployment}.md`,
`README.md`, `CHANGELOG.md`; skills `platform-{backend,security,architecture,api}`.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Lint + e2e | `docs/tasks/evidence/T054/e2e.txt` | pass |
| 2 | Docs | `docs/tasks/evidence/T054/greps.txt` | as described |

QA round 1 (RETURNED, 2026-12-24): B1 `clear` alone does not last while the mail lines are in `.env` → `deployment.md` says to
delete them first; B2 `.env.example` named `EMAIL_FROM` → reworded, the grep finds nothing.

## QA — round 2: APPROVED (2026-12-24)
Complete end-to-end suite (54 + 44); upgrade, recovery, turning email off and the way back to 1.3.1 followed literally.
