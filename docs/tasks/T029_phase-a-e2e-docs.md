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
