# Install banner

## Context

Since PR #83 (`docs/plans/pwa.md`) the platform is an installable app (manifest, icons, service worker), but
nothing tells the user: installing needs knowing the browser's menu (Android) or Safari's Share sheet (iOS), or
reading `platform/docs/install-app.md`. The user opens the platform on the phone to open the garage door; the
installed app is the way they want it used.

nudge (the user's other app, `~/workspace/nudge/frontend/src`) already solves this and is the model:

- `utils/installPrompt.js`: listeners added at module load capture Chrome's `beforeinstallprompt` (deferred with
  `preventDefault`) and `appinstalled`, whatever React has rendered; helpers `isStandalone()`
  (`display-mode: standalone` or iOS `navigator.standalone`), `isMobile()` (UA-CH `mobile`, Android/iPhone/iPod,
  iPadOS as a touch Macintosh), `getPlatform()` (`ios` | `android-chromium` | `firefox-android` | `other`),
  `waitForNativePrompt()` (on Android Chromium in a secure context, waits up to 1.5 s for the event: Chrome can
  deliver it after the first tap, or again after the user cancels its dialog), `triggerNativePrompt()`.
- `hooks/useInstallPrompt.js`: re-renders on the captured events; `canInstall = isMobile() && !isStandalone() &&
  !installedThisSession`.
- `hooks/useInstallAction.js`: a tap → the native dialog when available, otherwise the instructions sheet; a
  second tap while one is in progress is ignored.
- `components/InstallSheet.jsx`: a bottom sheet with numbered steps, each with an icon mirroring the control to
  tap, per platform (iOS, Android Chromium, Firefox Android, generic), and a subtitle saying it installs from the
  browser, no app store.
- `components/Notice.jsx` tone `action`: a rounded navy tile inset on the content column, brand-yellow icon, text
  on the left, a yellow call-to-action button on the right, at least 44 px tall; inside a slot that sticks under
  the header.

## Decisions confirmed with the user

| Topic | Decision | Why |
|-------|----------|-----|
| When | In a phone or tablet browser (Android, iPhone, iPad) while the app is not installed (not standalone, not installed this session) | Installed is how the platform should be used on the phone (user, 2026-12-23) |
| Where | A slim banner at the top of every page, the sign-in page and the welcome step included | Seen on the first visit, before signing in (user) |
| Android (Chromium) | The banner shows from the start. Once Chrome offers its dialog (captured `beforeinstallprompt`: Chrome fires it only after a tap and ~30 s on the site, counted across visits), Install opens it directly; before that, Install opens the steps sheet (menu → Install app works at once) | Direct when Chrome allows it, never a dead button on a first quick visit (user, 2026-12-23, after the refutation) |
| Installed, browsing in Chrome Android | Hidden: `navigator.getInstalledRelatedApps()` with `related_applications: [{ platform: 'webapp', url: '/manifest.webmanifest' }]` in the manifest; a guarded call (Chrome Android; desktop Chrome 140+ has it too, but desktop never shows the banner) | Not offering what is already installed (user, 2026-12-23) |
| iOS / iPadOS | Install opens a sheet with the steps, worded for iOS 26 and any iOS browser: tap Share (in Safari it may be under "⋯"), "Add to Home Screen" (scroll or "View More"), keep "Open as Web App" on and tap Add | Safari has no install API (user); iOS 26 moved Share and added the web-app switch (refutation O2) |
| Firefox on Android, other mobile browsers | The sheet with that browser's steps (menu → Install / Add to Home Screen) | No install API either; same as nudge |
| Dismiss | An X closes it on that device for 7 days; then it comes back until the app is installed | Not nagging, not forgotten (user) |
| Desktop | Never shown on computers (desktop Chrome/Edge can install from the address bar) | Phones and tablets only, as nudge (user) |
| Look | Exactly nudge's install notice: a navy `#1a1a2e` tile (the logo's square), amber `#FCD34D` download icon, amber Install button, inset on the content column, sticky under the header. An exception to "the amber dot is the one amber element", recorded in the visual system | User, 2026-12-23: "usa el estilo del banner de nudge" |

## Design

```
utils/installPrompt (module load)        InstallBanner (in AppLayout and AuthLayout)
  beforeinstallprompt → keep, notify       shown when: mobile && !standalone && !installed
  appinstalled        → installed          && !dismissed (localStorage, < 7 days)
  isMobile / isStandalone / platform        [⬇  Install nexusHome  ·  detail ]  [Install] [×]
                                                       │                           │
                                     useInstallAction: native prompt available? ── yes → prompt()
                                                       └─ no → InstallSheet (steps per platform)
```

- **`src/pwa/installPrompt.js`** (next to the PWA's other modules): nudge's module ported to the platform's
  style (2-space, semicolons, `nexus:install-*` events): `beforeinstallprompt` and `appinstalled` listeners added
  at module load; `isStandalone`, `isMobile`, `getPlatform`, `hasNativePrompt`, `isInstalledThisSession`,
  `waitForNativePrompt` (1.5 s, Android Chromium in a secure context only), `triggerNativePrompt`, a test reset.
  Also `checkInstalled()`: where `navigator.getInstalledRelatedApps` exists, asks once at load whether this
  web app is installed (the manifest lists itself in `related_applications`), and hides the banner if so; any
  error or a missing API means "not known", the banner stays. On `android-chromium` with the API present the
  banner stays hidden while that answer is pending (milliseconds), so an installed user never sees it flash and
  the sign-in form never jumps; the answer bumps the version counter. A failed dismissal write is remembered at
  module level (the banner remounts when sign-in swaps `AuthLayout` for `AppLayout`). `isMobile()` also counts a captured
  `beforeinstallprompt` with `(pointer: coarse)`: large Android tablets ask for the desktop site and send no
  "Android" in their user agent.
  Imported by `main.jsx` (or by the banner's module, which `App` imports) so the listeners exist before Chrome
  fires the event.
- **`useInstallPrompt()`** (`useSyncExternalStore` over a **version counter** the module bumps on each event, a
  primitive snapshot; `canInstall`, `platform`, `hasNativePrompt` derived at render: an object snapshot would
  re-render forever) and **`useInstallAction()`** (native dialog or the sheet, a tap in progress ignores another),
  in `src/pwa/`.
- **Dismissal** (`src/pwa/installDismissal.js`): `localStorage` key `nexus-install-dismissed-at` (a timestamp);
  hidden while less than 7 days old; a missing or unreadable value (private mode, storage off) means not
  dismissed, and a failed write still hides the banner for this page's life. Accepting Android's native dialog
  hides it (`appinstalled`); cancelling the dialog keeps it.
- **`components/InstallBanner.jsx`**: renders nothing unless `canInstall && !dismissed`. A `region` named
  "Install the app" holding: the download icon (aria-hidden), "Install nexusHome" with a smaller line ("Opens like
  an app, from your home screen"), the **Install** button and an icon button **Close** ("Not now"; `aria-label`),
  44 px targets. In `AppLayout` it sits in a slot at the top of `AppShell.Main`, **outside** the content `Container`
  (whose top padding would show above it), sticky at `top: var(--app-shell-header-offset, 56px)` with a z-index
  below the header's, inset on the 1080 px column. In `AuthLayout` it goes **below** the brand row, on the same
  column: brand, then banner, as in the app, so the brand does not move at sign-in; there it is **static** (the
  brand row is not fixed), so stickiness and scroll padding are app-only (a `sticky` prop on the slot). In the app,
  the banner measures itself (a `ResizeObserver` writing `--install-banner-h` on `:root`; its text wraps on a
  360 px phone, more in es/gl) and `:root:has([data-install-banner-sticky])` sets `scroll-padding-top` to the
  header plus that height, so a focused field is never hidden under it (WCAG 2.4.11, as `base.css` already does at
  the bottom for the bottom nav; the header's share is new). After Close the focus moves to the page's `main`:
  both layouts' `main` get `tabIndex={-1}` (no outline for that programmatic focus), so it is not lost to
  `body` with the removed button. Light and dark: the tile is
  the logo's navy in both schemes (its own colours, like the logo), text `#e2e8f0`, amber icon and button with the
  navy as the button's text; contrast checked (≥ 4.5:1 text, ≥ 3:1 controls).
- **`components/InstallSheet.jsx`**: a Mantine `Drawer` at the bottom (`position="bottom"`, named by its title,
  close button, Esc), nudge's variants and copy adapted to nexusHome: title "Add nexusHome to your home screen"
  (iOS) / "Install nexusHome" (others), the subtitle "It installs from the browser, no app store needed", numbered
  steps (amber number circles, as nudge) with lucide icons (`Share`, `SquarePlus`, `Check`; `EllipsisVertical`,
  `Download`, `Check`). The iOS steps are browser-neutral and iOS 26-aware (see Decisions: Share possibly under
  "⋯", scroll or "View More" for Add to Home Screen, keep "Open as Web App" on); a note says the installed app
  signs in on its own (Safari's session is not shared).
- **The connection layer** (T046) covers the banner like everything else; nothing changes there.
- **i18n**: `install.*` keys in en, es and gl.
- **No backend change.** The manifest (in `vite.config.js`) gains `related_applications` listing itself; it already
  meets Chrome's installability criteria.

## Scope

### Included
- The banner on every page (app shell and the screens before it), on mobile browsers only, until installed or
  dismissed for 7 days.
- Android Chromium's native dialog; the instructions sheet for iOS/iPadOS, Firefox Android and other mobile
  browsers (and for Android Chromium when the event has not come).
- Docs: `platform/docs/install-app.md` (the banner), the visual system's amber exception
  (`platform-frontend` skill), CHANGELOG.

### Not included
- Desktop install prompts.
- An install entry in Settings or the profile (nudge has one; not asked).
- Detecting an installed app outside Chrome on Android (iOS keeps the browser and the app apart; the X covers it).
- Push notifications or anything else that needs the installed app.

## Affected areas

| Area | Impact |
|------|--------|
| `platform/frontend/src/pwa/` | `installPrompt.js`, `installDismissal.js`, the two hooks, tests |
| `platform/frontend/src/components/` | `InstallBanner`, `InstallSheet` (+ CSS modules, tests); `AppLayout`, `AuthLayout` mount the banner |
| `platform/frontend/src/i18n/` | `install.*` keys in en, es, gl |
| `platform/e2e/tests/pwa/` | a banner spec (mobile emulation) |
| Docs / skills | `install-app.md`, `CHANGELOG.md`, `platform-frontend` (amber exception, the banner) |

## Implementation order

1. Detection and dismissal: `installPrompt.js`, `installDismissal.js`, `useInstallPrompt`, `useInstallAction`,
   unit tests.
2. The banner and the sheet: components, styles (nudge's look, both schemes), layouts, i18n, unit tests, a
   browser check on the dev stack with phone emulation (Android and iPhone user agents, light and dark).
3. End-to-end spec in the `pwa` project (a mobile context: the banner on the sign-in page, the sheet on an iPhone
   user agent, a synthetic `beforeinstallprompt` whose `prompt()` is recorded on Android, Close hides it across a
   reload, not shown on desktop or in standalone display mode), docs, CHANGELOG, skill. The user's check on the
   phone after the release.

## Testing strategy

- **Unit (Vitest)**: platform detection over user agents (Android Chrome, Android Firefox, iPhone Safari, iPadOS
  as Macintosh with touch, desktop Chrome, UA-CH `mobile`); standalone detection; a dispatched
  `beforeinstallprompt` is deferred and captured; `waitForNativePrompt` resolves on the event, times out, answers
  at once off Android Chromium; the action prompts once, ignores a second tap, falls back to the sheet;
  dismissal: hidden under 7 days, back at 7 days, storage throwing; the banner: absent on desktop, in standalone,
  after `appinstalled`, after Close (and back 7 days later with a mocked clock); present on the sign-in page and
  inside the app; Install on Android calls `prompt()`, on iOS opens the sheet with the iOS steps; the sheet's
  name, steps, close.
- **End-to-end (Playwright, `pwa` project, Chromium only)**: phone emulation by hand in the context —
  `userAgent`, `viewport`, `deviceScaleFactor`, `isMobile`, `hasTouch` taken from a device descriptor **without**
  its `defaultBrowserType` (an iPhone descriptor would switch the spec to WebKit, where the secure-origin flag
  does not exist). The Android case dispatches a synthetic `beforeinstallprompt` (an `Event` with a recorded
  `prompt()`/`userChoice`): it tests the wiring (capture, banner → `prompt()`), not Chrome's own timing, which
  stays a phone check. Standalone through an `addInitScript` stubbing `matchMedia('(display-mode: standalone)')`;
  installed through a stubbed `getInstalledRelatedApps`.
- **Browser check (dev stack)**: screenshots of the banner and the sheet, light and dark, phone width.
- **User (phone)**: on Android, a first visit tapping Install within ~30 s gets the steps sheet, a later visit gets
  Chrome's dialog and installs; with the app installed, the banner does not show in Chrome; on the iPhone (its iOS
  version) the sheet's steps match the screens; Close hides it; the installed app never shows it.

## Risks

- **Chrome fires `beforeinstallprompt` only after a tap and ~30 s on the site** (web.dev install criteria): a
  first quick tap gets the sheet after the 1.5 s wait (decided with the user); later visits get the dialog.
- **`getInstalledRelatedApps` is experimental** (Chrome Android; desktop Chrome 140+): guarded; when missing or failing, the banner
  behaves as without it.
- **User-agent detection** is heuristic (iPadOS reports as a Mac; large Android tablets ask for the desktop site, so
  they count as mobile only once Chrome fires its event on a coarse pointer; in-app browsers such as Instagram's
  cannot install): the sheet's generic steps cover the unknown cases.
- **iOS steps change between versions** (iOS 26 moved Share): worded loosely, checked by the user on the phone.
- **The amber exception** dilutes the brand rule: limited to this banner and its sheet, written in the visual
  system.
- **Sticky banner over content**: it takes ~56 px under the header on phones; it can be closed.

## Refutation

Round 1 (refuter: REFUTED, the core design held; nudge's module, hooks, sheet and notice described accurately,
layouts and routes as stated, the manifest installable, the connection layer covers the banner). Applied:

| # | Objection | Resolution |
|---|-----------|------------|
| O1 medium-high | Chrome fires `beforeinstallprompt` only after a tap and ~30 s on the site: a first quick tap on Android gets the sheet, not "direct" | Asked the user: banner from the start, the sheet until Chrome is ready, the dialog afterwards; in Decisions, Risks and the phone check |
| O2 medium | iOS steps out of date (iOS 26: Share under "⋯", "View More", "Open as Web App" switch); `ios` also covers Chrome/Edge/Firefox on iOS | Browser-neutral, iOS 26-aware steps; checked by the user on the real iPhone |
| O3 medium | An iPhone device descriptor switches the spec to WebKit (no secure-origin flag); `test.use` in a describe refuses `defaultBrowserType` | Emulate on Chromium by hand (user agent, viewport, scale, `isMobile`, `hasTouch`); standalone via a stubbed `matchMedia`, installed via a stubbed `getInstalledRelatedApps`; the synthetic event tests the wiring only |
| O4 low-medium | Banner above the brand row in `AuthLayout` moves the brand at sign-in | Below the brand row, as in the app |
| O5 low-medium | A sticky banner hides focused fields; the Container's padding would show above it | Slot outside the Container, `top: var(--app-shell-header-offset)`, z-index under the header, `scroll-padding-top` while shown |
| O6 low | An object snapshot in `useSyncExternalStore` re-renders forever; focus lost after Close | A version counter as the snapshot, values derived at render; focus to `main` after Close |
| O7 low | Large Android tablets ask for the desktop site: no banner | Also mobile when Chrome fired its event on a coarse pointer; in Risks |
| Question | Hide the banner when installed (Chrome Android)? | User: yes — `getInstalledRelatedApps` plus `related_applications` in the manifest, guarded |

Round 2 (refuter: REFUTED, four low details; round 1's fixes held, `getInstalledRelatedApps` self-check confirmed
for scope `/`). Applied:

| # | Objection | Resolution |
|---|-----------|------------|
| R2-O1 low | No `main` can take focus today: focus after Close would fall to `body` | Both layouts' `main` get `tabIndex={-1}`; unit test on `document.activeElement` |
| R2-O2 low | CSS cannot know the banner's height (it wraps, more in es/gl); no header scroll padding exists yet | A `ResizeObserver` writes `--install-banner-h`; scroll padding = header + that height |
| R2-O3 low | In `AuthLayout` there is no AppShell offset: a sticky banner would leave a gap | Static in `AuthLayout`; stickiness and scroll padding app-only |
| R2-O4 low | The installed check answers async: the banner flashes and the sign-in form jumps | Hidden while the check is pending on Android Chromium with the API; the answer bumps the version counter |
| Note | The API also exists on desktop Chrome 140+ | Wording fixed; harmless, desktop never shows the banner |

> **Implemented** (2026-12-23, T048–T050, `feat/install-banner`). Deviations: the shared notifier is its own
> module (`pwa/installStore.js`), so detection and dismissal import it without a cycle; the reset for tests is
> `resetInstallForTests()`, unguarded, called from `setup.js`; the Install button is a plain styled `<button>`
> (fixed colours in both schemes). Pending: the user's phone check after the release (T050 DoD 3).
