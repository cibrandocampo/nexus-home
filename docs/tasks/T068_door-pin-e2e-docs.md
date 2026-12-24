# T068 — Door PIN: end to end and docs

**Plan**: docs/plans/door-open-pin.md · **Depends on**: T067

## Objective
The feature proven on the production image with the simulated board, and documented.

## Steps
1. `platform/e2e/tests/door-pin.spec.js`: create the PIN from the door, open; five wrong ones block it; change it with a password and, with
   another account, with an emailed code. Its own accounts, and the door left closed: later specs use the same
   board. The file goes after `devices.spec.js`, which adds the board, in the same shard.
2. The existing specs that open the door (`devices.spec.js`, `pwa/connection.spec.js`) type a PIN; for the shared administrator the helper
   works whether it exists or not.
3. `CHANGELOG.md` Unreleased: the PIN, that everybody creates theirs after updating, and the downgrade target. `platform-security`: what the
   PIN is and is not. `platform/README.md` (door confirmation) and
   `platform/docs/install-app.md` (what a cut door command says).
4. For the user, in the PR: on a phone, the number pad, and that the browser does not offer to save the PIN. Release 1.4.0 and the NAS
   come after the merge, with their OK.

## DoD
1. Complete end-to-end suite green (`playwright test --shard=1/2` and `2/2` on two copies of the stack), twice for the new spec.
2. Downgrade from this version to `a4e19c70d3f2` (1.3.1) as the changelog says, on a database with a PIN.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | End to end | Playwright, production image | `docs/tasks/evidence/T068/e2e.txt` | all green |
| 2 | Way back | alembic downgrade | `docs/tasks/evidence/T068/downgrade.txt` | no error |

## Files
| File | Action |
|------|--------|
| `platform/e2e/tests/` | New spec, helpers, two specs changed |
| `platform/CHANGELOG.md`, `platform/README.md`, `.claude/skills/platform-security/SKILL.md` | Change |

## Execution evidence
**Date**: 2026-12-24
**Files**: `e2e/tests/door-pin.spec.js` — new; `helpers.js`, `devices.spec.js`, `pwa/connection.spec.js`; `CHANGELOG.md`, `README.md`,
`docs/install-app.md`; skills `platform-frontend` and `platform-security`.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Complete suite in two shards; the new spec ran in both | `docs/tasks/evidence/T068/e2e.txt` | pass |
| 2 | Way back to 1.3.1 with a PIN stored, and forward | `docs/tasks/evidence/T068/downgrade.txt` | pass |

## QA — round 1: APPROVED (2026-12-24)
Whole suite (58 + 48); a real 1.3.1 updated, a PIN created, and back.

**For the user**: on a phone, the number pad, and that the browser does not offer to save the PIN.
