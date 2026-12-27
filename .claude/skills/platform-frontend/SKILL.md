---
name: platform-frontend
description: Frontend conventions of the nexusHome platform (`platform/`) — React 19 + Vite + Mantine 9 structure, routing and guards, API client and TanStack Query, i18n keys, theme tokens and the visual system, navigation, accessibility and tests. Use when writing or reviewing frontend code.
---

# Frontend Patterns

Paths are relative to `platform/`; run `make` targets from there.

## Stack

React 19 · Vite 8 · React Router 8 · Mantine 9 (+ form, notifications, hooks) · TanStack Query 5 ·
i18next (en, es, gl) · lucide-react · Vitest 5 + Testing Library + MSW 3 · ESLint 9 (jsx-a11y) ·
Prettier. Plain JavaScript (JSX), named exports, one component per file.

## Structure

See the platform-architecture skill for the folders. Rules:

- A route = a page in `pages/` (helpers only admins use stay in `pages/admin/`), registered in `App.jsx` behind the
  right guard: `AnonymousOnly` (login), `RequireSession` (any signed-in account, which is at least a `user`),
  `RequireRole min="admin"`. `/activate` (the link to choose a password) has none: it works with and without a session. Pages most users never open are `lazy()` (they get their own chunk).
- Shared UI goes to `components/` only when a second page uses it. Page-specific helpers stay next to
  the page (`pages/admin/usersApi.js`, `UserDialogs.jsx`).
- Styles: Mantine props and theme first; a CSS module (`Name.module.css`) next to the component for the
  rest; global rules only in `styles/base.css` (and only for Mantine-wide fixes).

## Data and the API

- `api/client.js` `api(path, { method, body })`: JSON (a `FormData` body goes as multipart, the browser
  sets its Content-Type), the access token from memory, one shared refresh
  on 401 (then a single retry), `ApiError { status, code, message, details }` on failure. Never call
  `fetch` directly.
- Server state with TanStack Query: one hook per query/mutation (`useUsers`, `useUpdateUser`…), query
  keys starting with the resource (`['users', …]`), mutations invalidate their resource. Errors without
  a local handler show a toast (`notifyError`); dialogs show their own `ErrorAlert`.
- A query whose page shows its own error (a "not found" heading) sets `meta: { handlesErrors: true }`
  (no toast) and stops its `refetchInterval` on error. Live pages refetch every 2 s while visible
  (`devices/devicesApi.js`: the platform polls the boards at that pace).
- Session state only in `AuthContext` (`useAuth()`: `user`, `status`, `loginStart`, `loginVerify`,
  `linkStart`, `linkAccount`, `setUp`, `choosePassword`, `updateProfile`, `changePassword`, `logout`, `loggedOut`). No other global store. A session that
  ends goes to `/login` and the guard remembers the page, except after a log out: whoever signs in next may be somebody
  else. Without a session to begin with, a refused refresh moves nobody (`/activate` depends on it).
- Signing in with the NAS (`auth/sso.js`): the button is a link to `/api/auth/oidc/start`, a page load. The trip ends at
  `/login?sso=<result>`: `LoginPage` reads it once, cleans the address, and shows a step (`pending`, `link`) or a message
  (an unknown result reads as `failed`). `link/start` is asked once per arrival, since asking sends the code.
- New passwords: `components/NewPasswordFields.jsx` (twice, `autocomplete="new-password"`, the rules under the label),
  with `newPasswordRules.js` for the form.
- Map API error `code`s to translated messages; unknown codes fall back to a generic message.
- Connection problems (`api/connection.js`, `docs/plans/pwa.md`): a rejected fetch, a proxy 502/503/504, an
  app JSON 500/503 or a request pending over 5 s never decide anything: they ask the store to check
  `GET /api/health`, which says `ok` or `down`. The request fails with `ApiError(0 or status,
  'connection_problem')` (`isConnectionProblem(error)`). Queries and mutations use `networkMode: 'always'`;
  queryFns pass TanStack's `signal` (`({ signal }) => api(path, { signal })`). A page or section never shows
  a `connection_problem` as its own error: it keeps its data or its loader, and the recovery after the next
  `ok` check refetches or resets it. No toast while `down`; a query never toasts a connection problem; a
  mutation does ("Connection lost").
- While `down`, `components/ConnectionLayer.jsx` (a native modal `<dialog>`, top layer) covers the app, the
  rest is inert and no key reaches the app; the page stays mounted. A cold start that cannot reach the
  platform stays `loading` under the layer (`AuthContext`), never the sign-in page.
- The installed app (`docs/plans/pwa.md`): `vite-plugin-pwa` with `injectManifest` and our own `src/sw.js`
  (Workbox): precaches the built app, navigations go to the network (3 s) and fall back to the cached
  `index.html` (`pwa/navigationPlugins.js`), never for `/api/`; `skipWaiting` + `clientsClaim`, so a new
  release reloads the open app (`registerSW` in `main.jsx`, `pwa/updates.js` checks every hour and when
  visible). The manifest lives in `vite.config.js`; icons from `public/icons/source.svg` (`make icons`).
- The install banner (`docs/plans/install-banner.md`): `pwa/installPrompt.js` captures `beforeinstallprompt` and
  `appinstalled` at module load and decides `canInstall` (phone or tablet, not standalone, not installed:
  `getInstalledRelatedApps` with the manifest's `related_applications`, 1 s at most); `pwa/installDismissal.js`
  keeps "Not now" for 7 days; both bump `pwa/installStore.js`, read by `useInstallPrompt`
  (`useSyncExternalStore`). `useInstallAction` opens Chrome's dialog when captured, otherwise
  `components/InstallSheet.jsx` (the steps). `components/InstallBanner.jsx` is sticky under the header in
  `AppLayout` (`--install-banner-h` feeds `scroll-padding-top`), static under the brand in `AuthLayout`. Tests
  stub the browser with `src/test/install.js`; `setup.js` resets the state.

## i18n

- Keys by area (`login.*`, `profile.*`, `users.*`, `nav.*`, `common.*`, `errors.*`), the same keys in
  `en.json`, `es.json` and `gl.json` (a test checks parity). English is the reference.
- Copy: sentence case, plain verbs, a button says what happens ("Save changes", "Create user"), the
  toast echoes it ("Changes saved."). Galician and Spanish written natively, not word for word.
- Language: the account's language after sign-in; before it, the last one used in this browser
  (`localStorage`), else the browser's, else English.

## Accessibility (WCAG 2.2 AA)

Every control has an accessible name (labels, `aria-label` for icon buttons with the target, e.g.
"Edit ana@example.com"); decorative icons `aria-hidden`; visible focus (2 px outline); contrast 4.5:1
text / 3:1 controls in both schemes; 44–48 px touch targets on mobile; errors in `role="alert"` and
focus moved to them when an action fails; dialogs named, focus returned to the trigger; reduced motion
respected. ESLint's jsx-a11y must stay clean.

## Tests

- Vitest + Testing Library: test behaviour through roles and names (`getByRole('button', { name })`),
  never class names or test ids. `renderWithProviders(<AppRoutes />, { route })` renders the real app.
- MSW (`test/server.js`): handlers per test with `server.use(...)`; unhandled requests fail the test.
  Helpers: `withSession(user)`, `makeUser(overrides)`, `apiError(status, code)`.
- Mantine runs with `env="test"` (no transitions); notifications are cleared after each test.
- A React update outside `act()` fails the test (`test/setup.js`). End a test on what the page shows
  (`findBy*`), not on the address alone, and wait with Testing Library's `waitFor`: `vi.waitFor` is not
  act-aware.
- Connection tests: `/api/health` answers 200 by default. MSW answers in no time, so the recovery can come
  before React paints an error: use `slowHealth()` (a check that takes a while, as on a phone) or
  `healthWhile(ready, look)` (records what a lazy section shows during the check), and `test/watch.js`
  (`ever.text(t)`, `ever.alert()`: whether something ever appeared, between checks too). jsdom has no
  `<dialog>` methods: `test/setup.js` adds `showModal`/`close` (open and close only).
- Uploads: Node's fetch cannot send jsdom's `FormData` (its `File` is not a Node `Blob`), so a test
  answers the upload by spying on `fetch` for that one URL and reading the `FormData` the page built
  (`FirmwarePage.test.jsx`); everything else goes through MSW.
- Coverage thresholds 95 / 90 / 95 / 95 (statements / branches / functions / lines); currently ~100 %.
- The real flows (login with codes, roles, persistence) are covered by the Playwright suite in `e2e/`.

## Visual system (T015)

Minimal and professional, from nudge's palette; made with the `frontend-design` skill. All values live in
`frontend/src/theme.js` (Mantine theme + `cssVariablesResolver`) and `frontend/src/styles/base.css`.

| Token | Light | Dark | Use |
|-------|-------|------|-----|
| Primary (slate) | `#454961` | `#b9bde0` | Actions, links, focus, avatar |
| Text on filled colours | `#ffffff` | `#14161d` | `--app-color-on-filled`; in dark mode `base.css` maps Mantine's `--mantine-color-white` to it inside filled components (user decision: keep nudge's lavender fill) |
| Danger (red) | `#9f1239` | `#f87171` | Errors (`--mantine-color-error`), destructive actions |
| Success (teal) | `#0f766e` | `#2dd4bf` | Confirmations |
| Brand | the logo (`components/Logo.jsx`, `public/icons/source.svg`): `#1a1a2e` square, `#e2e8f0` house, amber `#FCD34D` dot | same | The amber dot is the one amber element: never actions or page text. One exception, nudge's install notice: the install banner and its sheet use the navy tile, an amber icon, an amber Install button and amber step numbers, and `firmware/UpdateNotice` (user decision 2026-12-24) is a solid amber tile with navy text and button, the frame of its section included; nowhere else. Regenerate icons with `make icons` |
| Page | `#fafafa` | `#14161d` | `--mantine-color-body` |
| Surface | `#ffffff` | `#1d2029` | `--app-color-surface`, inputs |
| Heading | `#0a0a0a` | `#f4f4f6` | h1–h3 |
| Text / dimmed | `#2a2e42` / `#575c75` | `#e6e7ef` / `#9a9fb2` | Body, secondary |
| Divider border | `#e4e4e7` | `#343849` | Separators, header |
| Control border | `#8a8ea1` | `#6f7590` | Inputs (3:1 contrast, WCAG 1.4.11); focused inputs get a 2 px primary outline |

- **Type**: the system font stack; h1 1.75 rem, h2 1.375 rem, h3 1.125 rem, weight 650; sentence case;
  no all-caps labels.
- **Times**: always the 24-hour clock, whatever the language (user decision 2026-12-24): `formatDateTime` and `formatTime`.
- **Links**: standalone links are underlined (`Anchor` default); the brand link opts out.
- **Shape**: radius 6 px (controls), 8 px (surfaces), avatars round. Borders separate surfaces; shadows only on floating
  layers (menus, notifications).
- **Layout**: screens before the app use `AuthLayout` (same 1080 px container and 56 px top row as the shell,
  so the brand does not move; a 360 px column, no card: left-aligned with the brand on wide screens,
  centred on phones up to 48 em). The app uses `AppLayout` (56 px top bar with a bottom border, content in a
  1080 px container, left-aligned). Pages start with an h1.
- **Motion**: none decorative; Mantine transitions only on things the user opened, plus the bottom
  navigation's 200 ms tab change; reduced motion respected. Never call Mantine's `setColorScheme` unless the
  scheme really changes: every call switches off all CSS transitions on the page for a moment.
- **Progressive disclosure**: pages show content read-only; rare actions open on demand and close when
  done. A pencil or an icon button opens the form in a dialog (`Modal`, named close button, Cancel and
  Save on the right, `data-autofocus` on the first field; the form mounts inside the dialog so each
  opening starts fresh, and Mantine returns the focus to the trigger). The profile shows who is signed in
  (round picture placeholder; name with its pencil; email and account type; a key icon on the right,
  "Change password", only for password accounts) over its preferences. Preferences save at once and share one look: name over a full-width, large control, all the
  same height (`SegmentedControl` for short choices such as language and colour scheme, a searchable
  `Select` for long lists such as the time zone). Lists keep the frequent action visible (search; Approve and Reject on the people waiting, listed first) and fold the
  rest: secondary filters in a "Filters (n)" popover, row actions in one "⋯" menu (destructive last, in
  red, after a divider). The settings page is a list of what matters: the
  status shows a few rows and the problems, "Show more" unfolds the rest; each service is a row (name, value, pencil) whose dialog
  edits it. A dialog with unsaved changes ignores Escape and clicks outside, and says so next to Cancel, which takes the focus
  (`EmailDialog.jsx`; the changes are read when the key arrives, not from state). Tables fit a phone without scrolling sideways: combine cells (name over email),
  show states as badges, narrow columns on small screens.
- **One message, with its action** (user decision 2026-12-24): a device's firmware says one thing (`firmware/updateMessage.js`: updating, update
  available or update needed), with its button. While it does, `DevicePage` shows the firmware section first; it stays there until the page is left.
- **Scroll**: `scrollbar-gutter: stable` on the root, so short and long pages do not shift sideways.
- **Copy**: plain, active, sentence case; errors say what happened and what to do.
- Contrast of every token pair is checked (all ≥ 4.5:1 text, ≥ 3:1 controls), with a script over `theme.js` and `base.css` (the template's T015 did it for the current palette).
- Dark-mode fills: `base.css` maps Mantine's `--mantine-color-white` to the on-filled colour on elements that
  carry a fill, matched by state (`[data-variant='filled']`, default-variant Button/ActionIcon/Badge/ThemeIcon,
  selected options, active pagination/tabs/nav links, checkbox/radio/progress/indicator/stepper fills, checked
  switch). A new filled component must be checked in dark mode (render it in both schemes in the dev stack
  and look) and added there if it shows white on lavender — on the element
  whose CSS reads the variable, not a child.
- Palette colours are `slate`, `red`, `teal` (and `gray`). Mantine's other colours (yellow, blue…) are not tuned
  for this palette and are not used. Do not use the `white` variant (primary text on white fails in dark mode).
- `Avatar.Group` draws a page-coloured ring between overlapping avatars on purpose (a separator, not a
  boundary): contrast checks do not apply to it.
- A red `Menu.Item` takes `color="var(--mantine-color-error)"`: with `color="red"` Mantine fixes shade 6, too dark in dark mode.
- Shade rule: every Mantine colour shows shade 7 in light and shade 3 in dark (`primaryShade`); new colours
  must put their light-mode token at 7 and their dark-mode token at 3.
- Known limit: an explicit scheme that differs from the OS one can flash on first paint (the CSP forbids the
  inline script that would prevent it).
- New screens: follow this table and layout; critique with screenshots of the dev stack in both schemes and
  at mobile width before calling the work done.

## Navigation and app shell (T009)
- Icons: `lucide-react` only (same set as nudge); decorative icons get `aria-hidden`, icon-only controls an
  `aria-label`.
- `BottomNav` is the app's only navigation: fixed to the bottom on every screen size, `--nav-h` (64 px) plus
  `env(safe-area-inset-bottom)`. Tabs in `TABS` (order: Overview, Devices, History, Profile, Settings), each
  with the routes that keep it current (`match`, `except`). While
  people wait for approval, administrators see a red mark on Settings, said in the tab's name too ("Settings, 1 person is
  waiting for approval"). Every tab is an equal slot (`flex: 1 1 0`) with its icon above its label, both always shown (the label ends in
  an ellipsis rather than widening its slot): nothing in the bar changes size or position between states
  (nudge's bar, T151). One tile (`[data-nav-indicator]`) sits under the current tab and slides with
  `transform: translateX(calc(var(--tab) * 100%))` (240 ms, only under `prefers-reduced-motion:
  no-preference`); it is hidden on a page no tab owns. The current tab: `aria-current="page"`, the
  on-filled colour and a 2.5 icon stroke; in forced colours, an outline. The bar is not rendered with fewer
  than two tabs or while the on-screen keyboard is open (`useKeyboardOpen`, ignoring pinch zoom).
- Why equal slots and not a tab that expands to show its label: an expanding tab moves and resizes its
  neighbours on every change, so a thumb aimed at a tab lands on another one mid-transition (the jump
  T025 removed). `e2e/tests/navigation.spec.js` guards it at 390 × 844: every tab's x and width stay the
  same (± 0.5 px) right after a click and after the tile's slide.
- Routes (navigation-and-push plan, phase A):

  | Tab | Route | Role | Page |
  |-----|-------|------|------|
  | Overview | `/` | user | `HomePage`: device cards, "Refresh all" |
  | Devices | `/devices` | user | `DevicesPage`: the list; scan, add, remove and the catalogue link for admins |
  | | `/devices/:id` | user | `DevicePage`: state, information, "Refresh"; admin sections inline (lazy) |
  | | `/devices/firmware` | admin | `FirmwarePage`: the firmware catalogue |
  | History | `/history`, `/devices/:id/history` | user | `HistoryPage` |
  | Profile | `/profile` | user | `ProfilePage` |
  | Settings | `/settings` | user | `SettingsPage`: users and ways to sign in (admins), platform status, services (admins) |
  | | `/settings/users` | admin | `UsersPage` (lazy): who waits for approval, then the accounts |
  | | `/settings/access` | admin | `AccessPage` (lazy): what each way to sign in allows |

  Before the app: `/login` (with the first administrator's setup, `SetupForm`), `/activate` (lazy), `/welcome`.

  The old `/admin/users`, `/admin/devices`, `/admin/devices/:id` and `/admin/firmware` redirect (`App.jsx`).
- Space under the bar: the shell's content reserves `--nav-h` + safe area + 2 rem at the bottom, and
  `:root:has([data-bottom-nav])` sets `scroll-padding-bottom` so focused fields are never hidden under it.
  Do not override the content's bottom padding (`py` on the container would).
- The app's top bar holds the brand and, on the right, log out (plus whatever actions each app adds). Language
  and colour scheme are set in `/profile` once signed in; the language and colour-scheme menus appear only on
  the screens before the app (`AuthLayout`: login, activate, welcome). Name and password live on `/profile`.
- Accounts: the UI reads `state` (`active`, `unfinished`, `waiting`, `deactivated`), never `is_active` alone, which is also
  false for an account that is not finished. A question before acting is `pages/admin/ConfirmDialog.jsx`, which keeps the
  error inside.
- Dialogs: name the close button (`closeButtonProps={{ 'aria-label': t('common.close') }}`); a dialog mounted
  on open must give focus back to its trigger on close (or a stable fallback); a failed action moves focus to
  its error alert.
- Opening a door (`devices/PinPrompt.jsx`, `PinSetup.jsx`, `components/PinField.jsx`): the PIN replaces the confirmation for the
  commands in the entity's `pin_commands`, and its fourth digit sends the command. The field is a text one masked with CSS,
  outside any form, so browsers neither save it nor fill it in. The API's answer decides over the session's `user.pin`; the
  dialog explains every error (no toast) and never sends a command again by itself.
- Badges are sentence case (`tt: 'none'` in the theme); `SegmentedControl` uses a filled indicator.

