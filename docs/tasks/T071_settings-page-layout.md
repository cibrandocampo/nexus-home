# T071 — Settings page: order, short status, services with a pencil

**Plan**: docs/plans/settings-page.md, "The page" · **Depends on**: T070

## Context
On a phone the page starts with ten rows of status and ends with user management, below an always open email form.

## Objective
The page reads Users, Platform status, Services; the status is short with the rest on demand; the email form opens in a dialog.

## Steps
1. Consult `modern-web-guidance` (disclosure, dialog form) and the visual system in `platform-frontend`.
2. **Users** (admins): a full-width link row (icon, name, what it is for, chevron) to `/settings/users`. The whole row is the link.
3. **Status** (everyone): version, devices, latest firmware per type. "Show more"/"Show less" (`aria-expanded`, `aria-controls`) for running
   since, push, tracking, last check, result; closed on each visit. Above the button, always visible, a line for a failed firmware check and one
   for `devices.push_failing > 0`.
4. **Services** (admins): a list of rows, name, value below it and a pencil named after the row ("Edit email"). Values wrap without breaking an
   address in two on a 360 px screen. This task adds the Email row: the server, "Not set up", or the unreadable password in the error colour.
5. **Email dialog**: `EmailForm` as it is (fields, rules, test, risk notes), plus Cancel; no section title of its own. Opened only with its data
   loaded; focus on the server field, back to the pencil on closing; closes when saved. With unsaved changes, a click outside or Escape does not
   close it; Cancel and the close button do. The address `/settings#email` is dropped if nothing links to it.
6. Networks and address keep their read-only rows here; T072 gives them pencils.
7. English, Spanish and Galician.

The `email-settings`, `navigation` and `push` end-to-end specs break here and are mended in T073; CI runs on the finished branch.

## DoD
1. eslint, prettier, build; full frontend suite green; changed files 100 % covered.
2. Tests: order per role; closed and open status; both problem lines while closed; the email row's three values; every existing email form
   test still there, through the dialog; the unsaved-changes rule; focus in and back.
3. Screenshots in both schemes, 360 px and desktop, looked at.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | npm | `docs/tasks/evidence/T071/frontend.txt` | all green |
| 2 | Screens | Playwright | `docs/tasks/evidence/T071/*.png` | as the plan |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/pages/SettingsPage.jsx` and its CSS and test | Change |
| `platform/frontend/src/pages/admin/EmailSection.jsx` → `EmailDialog.jsx`, and its test | Rework |
| `platform/frontend/src/i18n/{en,es,gl}.json`, `src/test/server.js` | Change |
| `.claude/skills/platform-frontend/SKILL.md` | The page's structure |

## Execution evidence
**Date**: 2026-12-24
| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | eslint, prettier, build, full suite with coverage | `T071/frontend.txt` | 524 passed, changed files 100 % |
| 2 | Built app with a mocked API, 360 px and 1200 px, both schemes | `T071/*.png` | looked at |

### Decisions
- The services live in `pages/admin/ServicesSection.jsx` (new), and show without waiting for the status.
- Trying to close with changes moves the focus to Cancel, described by the reason: on a phone the reason would be out of sight otherwise.
- Found in the browser, not in jsdom: Escape right after typing closed the dialog (1 in 48), as the changes were known one render late. They
  are now read when it is closed: 120 of 120.
- A version is never cut in two on a phone (it was, before this task too).

## QA — APPROVED (round 1)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | eslint (0 warnings) and prettier, whole frontend | `docs/tasks/evidence/T071/qa/lint-all.txt` | PASS |
| 2 | Frontend suite, three runs, 524 tests each; changed files 100 % covered | `docs/tasks/evidence/T071/qa/tests.txt`, `tests-run2.txt`, `tests-run3.txt` | PASS |
| 3 | Production build of the web app | `docs/tasks/evidence/T071/qa/build.txt` | PASS |
| 4 | Backend suite of the snapshot (1218 passed), firmware host tests, simulator tests | `docs/tasks/evidence/T071/qa/backend.txt`, `firmware.txt`, `simulator.txt` | PASS |
| 5 | Tests notice a broken rule: 9 mutations, 7 caught (see observations 1 and 4) | `docs/tasks/evidence/T071/qa/mutations.txt` | PASS |
| 6 | Chromium: focus in and back; Escape and a click outside with and without changes; Cancel, close button, save; typing then Escape 60 of 60 stays open | `docs/tasks/evidence/T071/qa/browser-probes.txt` | PASS |
| 7 | Chromium: whole users row is the link; status folded again on return; no sideways scroll at 320 and 360 px in three languages; no address cut in two at 360 px | `docs/tasks/evidence/T071/qa/browser-probes.txt` | PASS |
| 8 | Screens built again, both schemes, 360 and 1200 px; a sample of six looked at | `docs/tasks/evidence/T071/qa/shots/`, `extra/` | PASS |

End to end not run: `email-settings`, `navigation` and `push` are known to break here and are mended in T073.

### Observations        (non-blocking)
1. `EmailDialog.test.jsx`: only Escape is tested with unsaved changes. A click outside works in the browser, but making it close the
   dialog leaves the suite green. Worth one test, more so as T072 copies the pattern.
2. `EmailDialog.jsx`, Cancel while a save is on its way: the dialog closes, the save goes through and no message says so (reproduced with
   an 800 ms answer). The row does show the new value.
3. `EmailDialog.jsx`, `guard.current.isDirty()`: an Escape about 1 ms after opening, before the form mounts, throws `Cannot read properties of null`
   in the console; the dialog just stays open. Only with synthetic events, never with real keys. `guard.current?.` avoids it.
4. No test notices if the unreadable password loses the error colour (seen right in the screenshots).
5. On a 900 px high desktop, the focus on Cancel scrolls the dialog just enough: the bottom of the buttons and of the focus ring touch its edge.
