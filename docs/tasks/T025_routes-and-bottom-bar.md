# T025 — Routes, redirects and the new bottom bar

**Plan**: docs/plans/navigation-and-push.md (phase A) · **Depends on**: none

## Context
On a phone the bottom bar jumps on every tab change: the current tab grows from 54 px to ~105 px to show
its label and `justify-content: space-around` pushes the others up to 40 px (measured frame by frame at
390 px); the first visit to a lazy page is not even animated. nudge fixed the same problem with fixed
slots (nudge repo, `frontend/src/components/Layout.jsx` and `Layout.module.css`, T151). The user also
wants the tabs in this order: Resumen, Dispositivos, Historial, Perfil, Ajustes, with Dispositivos
visible to every user.

## Objective
New route map with redirects from the old `/admin/*` URLs, and a bottom bar whose tabs never move.

## Step 1 — Routes (`platform/frontend/src/App.jsx`)
| Route | Guard | Page (this task) |
|-------|-------|------------------|
| `/` | user | `HomePage` |
| `/devices` | user | `DevicesPage` (moved from `pages/admin/`; admin-only parts handled in T027 — for now keep it working for admins and render it for users too) |
| `/devices/:id` | user | `DevicePage` |
| `/devices/:id/history` | user | `HistoryPage` |
| `/devices/:id/settings` | admin | `DeviceSettingsPage` (temporary; T026 folds it into `DevicePage` and removes this route) |
| `/devices/firmware` | admin | `FirmwarePage` |
| `/history` | user | `HistoryPage` |
| `/profile` | none | `ProfilePage` |
| `/settings` | user | a minimal `SettingsPage` (title only; T028 fills it) |
| `/settings/users` | admin | `UsersPage` |

Redirects (`<Navigate replace>`, keeping the id): `/admin/devices` → `/devices`, `/admin/devices/:id` →
`/devices/:id/settings` (T026 changes the target to `/devices/:id`), `/admin/firmware` →
`/devices/firmware`, `/admin/users` → `/settings/users`. Update every internal link that used
`/admin/*` (`HomePage.jsx`, `DeviceCard.jsx`, `FirmwareSection.jsx`, `DeviceSettingsPage.jsx`,
`DevicesPage.jsx`, `FirmwarePage.jsx`) and the unit tests that assert them. `/devices/firmware` must win
over `/devices/:id` (react-router ranks static segments first; add a test).

## Step 2 — Bottom bar (`components/BottomNav.jsx`, `BottomNav.module.css`)
- Tabs, in order: `nav.overview` `/` (match `/`), `nav.devices` `/devices` (match `/devices`,
  `/devices/*` except `/devices/:id/history`), `nav.history` `/history` (match `/history`,
  `/devices/:id/history`), `nav.profile` `/profile`, `nav.settings` `/settings` (match `/settings/*`).
  Minimum role: `user` for all except Perfil (`none`). A `none` account has one tab → no bar (as today).
  Icons (lucide-react): `LayoutDashboard`, `Router`, `History`, `UserRound`, `Settings`.
- Layout: the list is a row of five equal slots (`flex: 1` each, or a 5-column grid); each slot holds the
  icon (24 px) above its label (`font-size: var(--mantine-font-size-xs)`, one line, ellipsis), both
  always rendered and visible. Nothing in a slot changes size between states.
- One indicator element (`<span aria-hidden data-nav-indicator>`) absolutely positioned, `width: calc(100%
  / <tab count>)`, moved with `transform: translateX(calc(var(--tab) * 100%))` and a 240 ms
  `transform` transition; hidden (opacity 0) when no tab is current. The tile is inset (2 px transparent
  border, `background-clip: padding-box`, radius) like nudge's. Current tab: `aria-current="page"`,
  colour on the tile (`--mantine-primary-color-filled` background, `--app-color-on-filled` text) and a
  heavier icon stroke (`strokeWidth={2.5}`, 2 otherwise).
- Remove `useSlidingPill`, the anchor-positioning pill and the expanding-label CSS. Keep: `--nav-h`, the
  safe area padding, the opaque background, the keyboard-open rule (`useKeyboardOpen`),
  `data-bottom-nav`, `reduced-motion` (no transition), `forced-colors` (current tab outlined), 48 px
  touch targets, focus outline.
- Read the `modern-web-guidance` skill first for the CSS (transforms, reduced motion, forced colours).

## Step 3 — i18n
`src/i18n/{en,es,gl}.json`: `nav.overview` (Overview / Resumen / Resumo), `nav.devices`, `nav.history`,
`nav.profile`, `nav.settings` (Settings / Ajustes / Axustes); `home.title` becomes the overview title
(Overview / Resumen / Resumo). Remove keys no longer used (`nav.home`, `nav.users`); `i18n.test.js`
checks the three files share keys.

## Step 4 — Tests
`BottomNav.test.jsx`: tab order and labels per role (`none`: no bar; `user` and `admin`: five tabs);
current tab on sub-pages (`/devices/5` → Dispositivos, `/devices/5/history` → Historial,
`/settings/users` → Ajustes); indicator `--tab` index; every tab has its label in the DOM and visible.
`App` routing tests: each redirect lands on its new route; `/devices/firmware` renders the catalogue.

## E2E kept green
This commit must leave `make e2e` passing (memory rule: E2E on any UI change). Update the specs this task breaks: `helpers.js`, `session.spec.js`, `devices.spec.js`, `password.spec.js`, `profile.spec.js`, `signup.spec.js`, `admin.spec.js` (old `/admin/*` URLs, the `Home` heading and tab labels), in `platform/e2e/tests/`.

## DoD
1. From `platform/`: `make lint-frontend test-frontend build-frontend lint-e2e e2e` pass (coverage thresholds).
2. Dev stack at 390 × 844 (Playwright, the probe kept in `docs/tasks/evidence/T025/probe.mjs`, run in
   the e2e image on the host network): clicking through the five tabs leaves every link's
   `getBoundingClientRect()` (left, width) identical before and after each click (± 0.5 px) on every
   frame sampled.
3. `/admin/users`, `/admin/devices`, `/admin/devices/<id>`, `/admin/firmware` redirect to their new
   routes in the browser.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | `make lint-frontend test-frontend build-frontend lint-e2e e2e` | `docs/tasks/evidence/T025/frontend-e2e.txt` | pass |
| 2 | Tabs never move | probe at 390 px | `docs/tasks/evidence/T025/probe.txt` | no link box changes |
| 3 | Redirects | probe / browser | `docs/tasks/evidence/T025/redirects.txt` | each lands on the new URL |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/App.jsx` | Modify |
| `platform/frontend/src/components/BottomNav.{jsx,module.css,test.jsx}` | Rewrite |
| `platform/frontend/src/pages/DevicesPage.*`, `pages/UsersPage.*`, `pages/FirmwarePage.*` (moved out of `pages/admin/` with `git mv`, tests too) | Move |
| `platform/frontend/src/pages/SettingsPage.jsx` | Create (minimal) |
| `platform/frontend/src/i18n/{en,es,gl}.json` | Modify |
| `platform/e2e/tests/*` (the specs listed above) | Modify |
| Files linking to `/admin/*` (listed in Step 1) and their tests | Modify |

## Execution evidence
**Date**: 2026-12-10
**Files**:
- `platform/frontend/src/App.jsx` — the new route map; `<Navigate replace>` from `/admin/users`,
  `/admin/devices`, `/admin/devices/:id` (keeps the id, `ToDeviceSettings`) and `/admin/firmware`.
- `platform/frontend/src/components/BottomNav.{jsx,module.css,test.jsx}` — rewritten: five equal slots, icon
  and label always shown, one `[data-nav-indicator]` tile moved by `--tab`; `useSlidingPill`, the anchor
  pill and the expanding label are gone.
- `platform/frontend/src/pages/{Devices,Users,Firmware}Page.*` — moved out of `pages/admin/` (`git mv`);
  imports and links updated (`DeviceCard`, `HomePage`, `FirmwareSection`, `DeviceSettingsPage`).
- `platform/frontend/src/pages/DevicesPage.jsx` — rendered for users without the administration (see
  Decisions).
- `platform/frontend/src/pages/SettingsPage.jsx` — minimal (title).
- `platform/frontend/src/i18n/{en,es,gl}.json` — `nav.overview`, `nav.settings`, `settings.title`;
  `home.title` is Overview / Resumen / Resumo; `nav.home`, `nav.users` removed.
- Tests: `App.test.jsx` (redirects, `/devices/firmware` over `/devices/:id`, settings for users,
  `/settings/users` admin only), `DevicesPage.test.jsx`, and the heading/URL updates elsewhere.
- E2E: `global-setup.js`, `helpers.js`, `session.spec.js`, `devices.spec.js`, `profile.spec.js`,
  `signup.spec.js`, `password.spec.js`.
- `.claude/skills/platform-frontend/SKILL.md` — the bar and where pages live.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend test-frontend build-frontend`: 260 tests, 99.9 % statements / 97.33 % branches | `docs/tasks/evidence/T025/frontend.txt` | PASS |
| 1 | `make lint-e2e e2e`: 23 passed | `docs/tasks/evidence/T025/e2e.txt` | PASS |
| 2 | Probe at 390 × 844 on the dev stack: 381 frames over 9 tab changes, every link's left/width unchanged (0.000 px), the tile slid (119 distinct transforms) | `docs/tasks/evidence/T025/probe.txt`, `probe.mjs`, `bar-390.png` | PASS |
| 3 | `/admin/users`, `/admin/devices`, `/admin/devices/9`, `/admin/firmware` land on `/settings/users`, `/devices`, `/devices/9/settings`, `/devices/firmware` | `docs/tasks/evidence/T025/probe.txt` | PASS |

### Decisions
- The task says to render `DevicesPage` for users "for now" (T027 designs their list). Rendering the admin
  controls to a user would offer actions that answer 403 between commits, so the page already hides
  them from users: no add button, catalogue link, scan or actions menu, and the name links to
  `/devices/:id` instead of the settings. T027 builds the real list on top.
- The indicator sits in a wrapper `div` next to the `ul` (a `span` cannot be a child of `ul`); its width
  is the slot's, so `translateX(n * 100%)` lands it exactly on slot n.
- The reduced-motion test of the old pill is gone with the pill: the transition is now only declared
  inside `@media (prefers-reduced-motion: no-preference)` (CSS, not JS).
- Process note: the T024 commit (cd3d276) picked up this task's `git mv` renames, which were already
  staged; it moves the three pages without the import changes, so the frontend does not build at that
  single commit. Fixed by this commit; not rewritten, as that would need a force push.

## QA — APPROVED (round 1)

**Date**: 2026-12-10

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend` (eslint, prettier) | `docs/tasks/evidence/T025/qa/lint-frontend.txt` | PASS |
| 2 | `make test-frontend`: 23 files, 260 tests, 99.9 % stmts / 97.33 % branches / 100 % lines; `BottomNav.jsx`, `App.jsx`, `SettingsPage.jsx` 100 % | `docs/tasks/evidence/T025/qa/test-frontend.txt` | PASS |
| 3 | `make build-frontend` | `docs/tasks/evidence/T025/qa/build-frontend.txt` | PASS |
| 4 | `make lint-e2e` | `docs/tasks/evidence/T025/qa/lint-e2e.txt` | PASS |
| 5 | `make e2e`: 23 passed | `docs/tasks/evidence/T025/qa/e2e.txt` | PASS |
| 6 | `make test-backend` (no backend change; regression check): 747 passed | `docs/tasks/evidence/T025/qa/test-backend.txt` | PASS |
| 7 | DoD 2: probe at 390 x 844 on the dev stack, 379 frames over 9 tab changes, largest link left/width change 0.000 px, tile slid (117 distinct transforms); screenshot shows five equal slots, labels visible, tile under Overview | `docs/tasks/evidence/T025/qa/probe.txt`, `qa/bar-390.png` | PASS |
| 8 | DoD 3: `/admin/users`, `/admin/devices`, `/admin/devices/9`, `/admin/firmware` land on `/settings/users`, `/devices`, `/devices/9/settings`, `/devices/firmware` in the browser | `docs/tasks/evidence/T025/qa/probe.txt` | PASS |
| 9 | Scope and review: route map and guards match Step 1; tab order, match/except, icons, stroke widths, indicator (`--tab`, 240 ms, reduced-motion, opacity 0 when unowned), forced-colours outline match Step 2; i18n keys per Step 3, `nav.home`/`nav.users` removed; tests per Step 4 (order per role, sub-page current tab, `--tab`, labels, redirects, `/devices/firmware` over `/devices/:id`); no stale `/admin/*` links in frontend, e2e, backend or docs; platform-frontend skill updated | `git diff` | PASS |

### Observations (non-blocking)
- `admin.spec.js` is listed in the task but unchanged: it reaches the users page only through `helpers.js` (`openUser`, `createUser`), which was updated, so nothing in it needed to change.
- `DevicesPage` hides the admin controls from users ahead of T027 (documented in Decisions); covered by a unit test and the e2e `only administrators reach the device administration`.
- The probe drives only an admin session; the user role gets the same five tabs (unit test), so the layout result applies to both.
- Known process issue (Decisions): cd3d276 contains the renames without the import updates, so that single commit does not build; this commit fixes it.
