# T063 — End to end and documentation

**Plan**: docs/plans/board-time.md · **Depends on**: T059, T062

## Context
Every part exists. This task proves them together against the simulators and brings the docs up to date.

## Objective
The end-to-end suite covers the new behaviour, including the 2026-12-23 incident, and no document describes the old one.

## Step 1 — Specs (`platform/e2e/tests/`)
- **The incident**: a board changes while the platform cannot read it (`/sim/offline`), and its clock is moved back 60 s (`/sim/clock`).
  When it is back, the new state shows and the events are there once.
- A restart (`/sim/power_cycle`): the state keeps updating, and the events of both boots are there once.
- A restart with a repeated `boot_id` (`/sim/boot_id`): the same.
- A token changed directly on the board: online, with the notice; re-entering it clears it.
- Adding the board without a token, and the one with a token, through the scan.
- Without a token, `/health` answers and `/state`, `/log`, `/info` give 401.
Use conditions with a deadline, never fixed waits (`test-discipline` skill).

## Step 2 — Docs
`platform/README.md`, `platform/simulator/README.md` (hooks), the root `README.md` if it describes this, and the `platform-architecture`,
`platform-backend`, `platform-security` (token in clear with every poll, the identity check, `token_refused`) and `firmware-patterns` skills.
Garage `NOTES.md` (decisions and reasons) and `NEXT_SESSION.md`.
`grep -rniE "always open|GETs are open|reboot_slack|no overlap" --include=*.md` outside `docs/tasks` and `docs/plans` must find nothing outdated.

## Constraints (from the refutation; they win over the steps above)
- The incident spec uses `/sim/uptime_lag` with 60 s, not only `/sim/clock`. **It must be shown to fail with the old rule**: run it once against the
  backend of `main` without PR #87's fix (commit 7562700) and keep the output as evidence, `docs/tasks/evidence/T063/old-rule.txt`.
  The old backend needs a simulator with open reads: use T056's commit for the simulator in that run, with the hook added.

## DoD
1. From `platform/`: `make qa` passes, and `make e2e` passes 3 times in a row.
2. The grep of Step 2 is clean.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | All checks | `make qa` | `docs/tasks/evidence/T063/qa.txt` | pass |
| 2 | End to end | `make e2e` × 3 | `docs/tasks/evidence/T063/e2e.txt` | 3 passes |
| 3 | Docs | as DoD 2 | `docs/tasks/evidence/T063/grep.txt` | nothing outdated |

## Files
| File | Action |
|------|--------|
| `platform/e2e/tests/{devices,push}.spec.js`, `helpers.js` | Modify |
| READMEs, `NOTES.md`, `NEXT_SESSION.md` and the skills of Step 2 | Modify |
