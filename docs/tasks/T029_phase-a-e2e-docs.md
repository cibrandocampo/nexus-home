# T029 — Phase A end-to-end tests and docs

**Plan**: docs/plans/navigation-and-push.md (phase A) · **Depends on**: T026, T027, T028

## Context
Phase A moved routes, renamed labels and added pages. The E2E suite (`platform/e2e`, Playwright against
the production image, Postgres, Mailpit and simulators) still uses `/admin/*` (`tests/helpers.js`,
`tests/session.spec.js`, `tests/devices.spec.js`, `tests/admin.spec.js`) and the old labels. The jump of
the bottom bar must be guarded by a test, not only by T025's probe.

## Objective
The E2E suite covers phase A and passes; the docs describe the new navigation.

## Step 1 — Existing specs
T025–T028 already kept them green; check nothing stale is left (DoD 3).

## Step 2 — New specs (`tests/navigation.spec.js`)
- At 390 × 844 (`test.use({ viewport, isMobile: true, hasTouch: true })`): through the five tabs, each
  link's bounding box (x, width) is identical before and after each click and after the 240 ms
  transition (± 0.5 px); the indicator ends on the clicked tab.
- Tab order and labels for the admin; a `user`-role account (create it through the admin API in the
  spec) sees the same five tabs.
- Old URLs redirect (`/admin/users` → `/settings/users`, `/admin/devices/<id>` → `/devices/<id>`).
- A user opens a device from the dashboard card header and sees the information section (signal row)
  and no admin section; the admin sees the admin sections.
- "Actualizar" on the device page sends `POST …/refresh` and shows the state.
- `/settings`: the user sees the status block without "Servicios"; the admin sees both and opens
  `/settings/users`.

## Step 3 — Docs
- `platform/README.md`: the navigation (five tabs, who sees what), the device page, refresh, Settings.
- `.claude/skills/platform-frontend/SKILL.md`: routes table and the bottom bar pattern (equal slots,
  sliding tile; why not expanding labels).
- Root `README.md` "What the platform does today" if a sentence changed.

## DoD
1. From `platform/`: `make lint-e2e` and `make e2e` pass (all specs, new ones included).
2. `make qa` passes (all linters and unit tests).
3. `git grep -n "/admin/" -- platform/e2e platform/frontend/src` shows only the four redirect routes in
   `platform/frontend/src/App.jsx` and the tests that assert them (`App`/routing tests, `navigation.spec.js`).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | E2E | `make lint-e2e e2e` | `docs/tasks/evidence/T029/e2e.txt` | all pass |
| 2 | Everything CI checks | `make qa` | `docs/tasks/evidence/T029/qa.txt` | pass |
| 3 | No stale admin URLs | `git grep` of DoD 3 | `docs/tasks/evidence/T029/grep.txt` | only redirects |

## Files
| File | Action |
|------|--------|
| `platform/e2e/tests/navigation.spec.js` | Create |
| `platform/README.md`, `.claude/skills/platform-frontend/SKILL.md`, `README.md` | Modify |

## Execution evidence
**Date**: 2026-12-14
**Files**:
- `platform/e2e/tests/navigation.spec.js` — new: the bottom bar at 390 × 844 (each tab's x and width
  identical, ± 0.5 px, right after each click and once the tile's animation has finished; the tile ends
  under the clicked tab), tab order for the admin and for a `user` made through the admin API, the old
  `/admin/users` and `/admin/devices/<id>` redirects, a user opening "E2E Garage" from its card header
  (information with the signal row, no admin section) and "Refresh" (`POST …/refresh` answered 200, the
  answered IP shown), the admin's sections, and `/settings` per role.
- `platform/e2e/tests/{admin,devices}.spec.js` — the settings checks T028 added there moved into
  `navigation.spec.js` (one place).
- `platform/frontend/src/{system/systemApi.js,pages/SettingsPage.jsx,pages/SettingsPage.test.jsx}` — from
  T028's QA: a failed status read shows an alert on the page instead of a toast every 30 s (the query
  handles its errors and stops asking until the next visit); tested.
- `platform/README.md` — the five tabs and who sees what, the devices list and device page, refresh,
  Settings, the old addresses.
- `README.md` — "What the platform does today": refresh, the list and pages for every user, Settings.
- `.claude/skills/platform-frontend/SKILL.md` — routes table, why equal slots, the E2E guard.
- `.claude/skills/platform-architecture/SKILL.md` — `devices/`, `firmware/` and `system/` in the
  frontend layout (from T028's QA).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-e2e e2e` | `evidence/T029/e2e.txt`: 28 passed | PASS |
| 2 | `make qa` | `evidence/T029/qa.txt`: exit 0 | PASS |
| 3 | No stale admin URLs | `evidence/T029/grep.txt` | PASS |

### Decisions
- DoD 3's plain `git grep "/admin/"` also matches the `./admin/...` module imports (the `pages/admin/`
  folder holds parts only admins use). The check filters on a quote before `/admin/`, and is run with
  `--untracked` so the new spec counts; both outputs are on file. What remains: the four redirect routes,
  their `App.test.jsx` cases and `navigation.spec.js`.
- The "end of the transition" is the moment the tile has no running animation (polled), not a fixed wait.

## QA — APPROVED (round 1)

**Date**: 2026-12-14

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | All linters (backend, frontend, simulator, `lint-e2e`) | `docs/tasks/evidence/T029/qa/lint.txt` | PASS |
| 2 | Targeted tests (`SettingsPage.test.jsx`, `App.test.jsx`: 26 passed) | `docs/tasks/evidence/T029/qa/targeted.txt` | PASS |
| 3 | `make qa`: backend 747 passed (99 %), frontend 291 passed (`SettingsPage.jsx` and `systemApi.js` at 100 %), simulator 116 passed; exit 0 | `docs/tasks/evidence/T029/qa/qa.txt` | PASS |
| 4 | `make e2e`: 28 passed, including the 5 in `navigation.spec.js`; exit 0 | `docs/tasks/evidence/T029/qa/e2e.txt` | PASS |
| 5 | Firmware host tests (garage): all passed | `docs/tasks/evidence/T029/qa/firmware-host-tests.txt` | PASS |
| 6 | DoD 3: `/admin/` matches only the four redirects, `App.test.jsx`, `navigation.spec.js` and `./admin/` module imports (not URLs) | `docs/tasks/evidence/T029/qa/grep.txt` | PASS |
| 7 | Docs: platform README, root README, platform-frontend routes table (checked against `App.jsx`) and the reasoning behind the bar, platform-architecture layout | review of `git diff` | PASS |

### Observations        (non-blocking)
- `platform/e2e/tests/navigation.spec.js:57`: the comment says "rounded to the half pixel the check
  allows", but `boxes()` doesn't round anything. The ± 0.5 px tolerance is in `expectSame`. Reword it.
- `SettingsPage` reuses `devices/DeviceErrorAlert`, which focuses itself when it appears. A failed status
  read therefore moves the focus to the alert when the page opens. That is acceptable for an error, but
  the component's name and folder no longer say what it is used for. Consider a shared alert if a third
  page uses it.
- The `SettingsPage`/`systemApi` change and the platform-architecture skill edit come from T028's QA and
  are outside this task's Files table. They are documented in the execution evidence and tested.
- The removed admin E2E step "Back to settings" is still covered by `SettingsPage.test.jsx`.
