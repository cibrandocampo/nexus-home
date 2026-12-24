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
