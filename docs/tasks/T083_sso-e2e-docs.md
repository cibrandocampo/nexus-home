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

## Execution evidence
**Date**: 2026-12-27
**Files**: as listed, plus `platform/e2e/docker-compose.yml` (`OIDC_URL` for the specs) and the `dev-workflow` skill. The other skills were updated with T081 and T082.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-e2e`; `make e2e`; the SSO specs twice | `e2e.txt` | green |
| 2 | Phase 1 image → this one (register, approve, enter, link with a code) → `alembic downgrade c3f8a15e2d94` → phase 1 → this one again → `alembic downgrade b8d3e61f0a47` → the published 1.5.0 | `upgrade.txt` | 17 checks pass; SSO people enter with a code in both |

### Decisions
- The changelog speaks of 1.5.0, the last published version: there codes are always on, so its way back does not need `restore_access`. The guide covers the case of nobody being able to sign in.
- One more spec than the plan: without registration, a person of the NAS without an account is refused.

**NEEDS USER**: DoD 3, the real NAS.

## QA — APPROVED (round 1)

**Date**: 2026-12-27

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint` (backend, frontend, simulator and fake NAS, e2e) | `docs/tasks/evidence/T083/qa/lint.txt` | PASS |
| 2 | `make e2e` on its own project and network: 80 of 80 | `docs/tasks/evidence/T083/qa/e2e.txt` | PASS |
| 3 | The SSO specs three times on a new stack: 24 of 24 | `docs/tasks/evidence/T083/qa/sso-repeat.txt` | PASS |
| 4 | The PWA spec fails with a worker that answers `/api` page loads with the cached app | `docs/tasks/evidence/T083/qa/mutation.txt` | PASS |
| 5 | Step 4 repeated with the image built from this tree: phase 1 → this → phase 1 → this → 1.5.0, 17 checks | `docs/tasks/evidence/T083/qa/upgrade.txt` | PASS |
| 6 | Full suites: backend 1615 (100 %), frontend 680, simulator 186, garage host tests | `docs/tasks/evidence/T083/qa/{backend,frontend,simulator,garage}.txt` | PASS |
| 7 | Garage firmware builds | `docs/tasks/evidence/T083/qa/firmware-build.txt` | PASS |
| 8 | The guide against the production image: refusal to start, the command that prints 200, `restore_access` on an SSO administrator | `docs/tasks/evidence/T083/qa/{guide,sso-repeat}.txt` | PASS |
| 9 | The guide's messages, labels and rules against the code | read | PASS |
| 10 | DoD 3: SSO Server registration, and the real NAS on a computer and in the installed app | — | NEEDS USER |

### Observations
- `CHANGELOG.md`, going back to 1.5.0: an administrator who uses the NAS needs a mail server there to get a code. Without one, and with no administrator
  that uses a password, nobody gets in, and 1.5.0 has no `restore_access`. One sentence would do: run it before the downgrade.
- `docs/deployment.md`, step 7 still says that without email "only people who already have a password can sign in"; `configuration.md` now adds those who use the NAS.
- `pwa/sso.spec.js` also passes with the worker's `/api` denylist removed, because the worker then only forwards the page load. `install.spec.js` is the one meant to cover it (not mutated here).
- The SSO Server menus in the guide match nudge's guide; only DoD 3 can confirm them.

**After QA**: `CHANGELOG.md` says to run `restore_access` before going back when every administrator uses the NAS and there is no mail server; `deployment.md` counts the people of the NAS.
