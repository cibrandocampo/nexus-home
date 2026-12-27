# T083 — SSO: end to end, guide and docs

**Plan**: docs/plans/sign-in-and-accounts.md · **Depends on**: T082

## Objective
The sign-in with the NAS is proven on the production image and documented. It closes the second PR.

## Steps
1. **`sso.spec.js`**, after nudge's: a new person waits, is approved and enters; register-and-enter; linking with a password (a wrong one first) and then only the NAS; linking with a code; NAS down; cancelled at the NAS; an SSO
   account changes its door PIN with a code. Each one puts back the table and the fake NAS. In `pwa/`: the trip with the service worker in control.
2. **`docs/nas-login.md`**: nudge's guide for this platform: SSO Server, redirect URI `https://<app>/api/auth/oidc/callback` with no final slash, `.env`, who can register, people who already have an account, day to day, what to
   check if something fails, `restore_access`.
3. `docs/configuration.md`, `docs/deployment.md`, `.env.example`, `README.md`, `CHANGELOG.md` Unreleased (with going back: SSO accounts become code ones; `restore_access` if codes were off), `platform-*` and `dev-workflow` skills.
4. Migration rehearsal on throwaway containers: phase 1 → this image with an SSO account → `alembic downgrade` → phase 1 image starts and that person enters with a code.

## DoD
1. `make lint-e2e` clean and `make e2e` green; `sso.spec.js` twice.
2. Step 4 with its output in the evidence.
3. NEEDS USER: register the application in SSO Server and, with the real NAS over https: register, approve, enter and link, on a computer and in the installed app on a phone.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | End to end | `make e2e` | `docs/tasks/evidence/T083/e2e.txt` | all green |
| 2 | Migration and back | docker | `docs/tasks/evidence/T083/upgrade.txt` | as step 4 |

## Files
| File | Action |
|------|--------|
| `platform/e2e/tests/{sso.spec.js,pwa/sso.spec.js}`, `platform/docs/nas-login.md` | New |
| `platform/e2e/tests/helpers.js`, `platform/{CHANGELOG,README}.md`, `platform/docs/`, `platform/.env.example`, `.claude/skills/` | Change |
