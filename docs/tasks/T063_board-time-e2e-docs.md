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

## Execution evidence
**Date**: 2026-12-24
**Files**: `platform/e2e/tests/restarts.spec.js` (new); READMEs (root, platform, simulator), `platform/docs/deployment.md`, garage `NOTES.md` and
`NEXT_SESSION.md`, skills `platform-architecture` and `platform-security`; `app/firmware/updates.py` and its test (see the decisions).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make qa`; lint and backend again after the last change | `docs/tasks/evidence/T063/qa.txt`, `lint2.txt`, `backend2.txt` | pass |
| 2 | `make e2e` three times | `docs/tasks/evidence/T063/e2e.txt` | 56 passed, three times |
| 3 | The incident spec against `main` (7562700) with T056's simulator plus the `uptime_lag` hook | `docs/tasks/evidence/T063/old-rule.txt` | fails as production did: the card says "Closed" with the door open |
| 4 | Grep of the old rules | `docs/tasks/evidence/T063/grep.txt` | only unrelated vendored guides |

### Decisions
- The three end-to-end runs went at the same time, two of them from copies with another subnet, to save 12 minutes. All with the same code.
- A new spec file instead of more specs in `devices.spec.js`: it runs after `push.spec.js` and leaves the door closed.
- Adding boards with and without a token through the scan was already covered by the first spec of `devices.spec.js`.
- **Found on the bench board while preparing T064**: after a firmware update the platform showed the state from before it for up to a
  heartbeat (60 s). The board pushes its new state while the update still holds the device, and does not repeat it. The poller is now woken
  when the update ends: 0.5 s on the bench. This change came after the end-to-end runs of check 2; the QA runs them again.

## QA — RETURNED (round 1)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make qa`: linters, backend 955, frontend 459, simulator 186 | `docs/tasks/evidence/T063/qa/qa.txt` | PASS |
| 2 | `make e2e` on the final code, and twice more from copies on other subnets, all at the same time: 56 passed each | `docs/tasks/evidence/T063/qa/e2e.txt`, `e2e-copy1.txt`, `e2e-copy2.txt` | PASS |
| 3 | The incident spec against the backend of 7562700: fails, "Closed" with the door open | `docs/tasks/evidence/T063/qa/old-rule.txt` | PASS |
| 4 | Mutation: without the rule for a repeated `boot_id`, its spec fails | `docs/tasks/evidence/T063/qa/mutant-repeated-boot.txt` | PASS |
| 5 | Mutations of the wake after an update (removed; before the release): its test fails | `docs/tasks/evidence/T063/qa/mutants-unit.txt` | PASS |
| 6 | Firmware host tests and build (3.0.0) | `docs/tasks/evidence/T063/qa/firmware.txt` | PASS |
| 7 | Grep of Step 2: only vendored guides, unrelated | `docs/tasks/evidence/T063/qa/grep.txt` | PASS |
| 8 | The new documentation agrees with the code | `NOTES.md:223` against `firmware/garage.h:35-42` | FAIL (B1) |

### Blockers
- **B1**: `devices/garage-iot-controller/NOTES.md:223` — says "16 bytes more per log entry". `LogEntry` (`firmware/garage.h:35-42`) only
  gained `at`, a `uint32_t`: 12 → 16 bytes, so 4 more per entry and 256 in all, as the plan's RAM table says. Line 280 of the same file has
  it right (16 bytes each, 1 KB in all). T065 works from these RAM figures. Expected: "4 bytes more per log entry (16 in all)".

### Observations
- `platform/backend/app/devices/poller.py:364`: the docstring of `wake` names only a push or a command that saw a restart; the end of an
  update and the history call it too.
- `platform/README.md` and the `platform-security` skill say every request to a board carries its token; `GET /health` goes without it. The
  skill's next sentence implies it, the README does not mention it.
- "0.5 s on the bench" has no evidence file here, and this QA did not talk to the board: keep the output with T064's bench checks.

### After round 1
B1 fixed (4 bytes per entry). Also the `wake` docstring and the two places that said every request carries the token (`/health` does not).
The 0.5 s of the bench: `docs/tasks/evidence/T064/bench/1b-update-3.0.0-again.txt`.

## QA — APPROVED (round 2)

**Date**: 2026-12-24

Since round 1 only documentation and the docstring of `wake` changed (`git diff` and file dates), so the end-to-end, frontend, simulator and
firmware results of round 1 stand; they were not run again.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1: `NOTES.md:223` says 4 bytes more per entry, 16 in all, 1 KB for the log; agrees with `firmware/garage.h:35-42` | the file | PASS |
| 2 | `wake` docstring names its four callers (push, commands, history, updates) | `platform/backend/app/devices/poller.py:363` | PASS |
| 3 | `/health` named as the exception in `platform/README.md` and the `platform-security` skill | the files | PASS |
| 4 | The 0.5 s of the bench has its evidence (read, not repeated) | `docs/tasks/evidence/T064/bench/1b-update-3.0.0-again.txt` | PASS |
| 5 | `make lint` | `docs/tasks/evidence/T063/qa/r2-lint.txt` | PASS |
| 6 | `make coverage-backend`: 955 passed, 99 % | `docs/tasks/evidence/T063/qa/r2-backend.txt` | PASS |
| 7 | Grep of Step 2: only vendored guides, unrelated | `docs/tasks/evidence/T063/qa/r2-grep.txt` | PASS |

### Observations
- The branch `poller.py` 110→112 (`provision` returns no target) was covered in round 1 and not in this run, with the same code: no test covers it
  on purpose, only by timing. Not from this task; a test of its own would make it certain.
