# T049 — The install banner and the instructions sheet

**Plan**: docs/plans/install-banner.md · **Depends on**: T048

## Context
T048 gives `useInstallPrompt()` (`canInstall`, `platform`, `hasNativePrompt`, `dismissed`, `dismiss`) and
`useInstallAction()` (`install`, `sheetOpen`, `closeSheet`) in `platform/frontend/src/pwa/`. This task draws the
banner and the sheet, mounts the banner in both layouts and translates them. The look is nudge's install notice,
exactly (user, 2026-12-23): read `~/workspace/nudge/frontend/src/components/Notice.jsx` + `Notice.module.css`
(tone `action`) and `InstallSheet.jsx` + `InstallSheet.module.css`, and reproduce them with the platform's tools
(Mantine, CSS modules, lucide-react icons). The plan's "Design" section is the spec.

## Objective
On a phone or tablet browser with the app not installed and not dismissed, every page shows the banner (inside the
app sticky under the header; on the sign-in and welcome screens static below the brand); Install opens Chrome's
dialog when captured, otherwise the sheet with that platform's steps; Close hides it for 7 days and moves focus to
`main`.

## Step 1 — `components/InstallBanner.jsx` (+ `.module.css`)
- Renders nothing unless `canInstall && !dismissed`. Props: `sticky` (bool, the app shell only).
- A `<section>` `aria-label` "Install the app", `data-install-banner` (and `data-install-banner-sticky` when
  sticky). Inside, nudge's `action` tone: a rounded (8 px, `--mantine-radius-md`) navy `#1a1a2e` tile in **both**
  schemes, text `#e2e8f0`, inset on the 1080 px column with 16 px side padding (as the shell's `Container`), min
  44 px tall; left: lucide `Download` icon in amber `#FCD34D` (aria-hidden), then "Install nexusHome" (600) over a
  smaller line "Opens like an app, from your home screen"; right: an **Install** button (amber `#FCD34D`
  background, navy text, 700, 6 px radius, ≥ 44 px tall) and an icon button **Close** (lucide `X`, `aria-label`
  "Not now", ≥ 44×44, `#e2e8f0`). Under 22 rem width, tighter spacing as nudge.
- Install → `install()` from `useInstallAction`; the sheet renders from here when `sheetOpen`.
- Close → `dismiss()`, then focus the closest `main` (`document.querySelector('main')?.focus()`).
- Sticky (app only): the slot is `position: sticky; top: var(--app-shell-header-offset, 56px); z-index: 99`
  (below AppShell's 100), `background: var(--mantine-color-body)` behind the inset tile, and a `ResizeObserver`
  writes the banner's height to `--install-banner-h` on `document.documentElement` (removed on unmount).
- `styles/base.css`: `:root:has([data-install-banner-sticky]) { scroll-padding-top: calc(56px +
  var(--install-banner-h, 0px) + 8px); }`. The exception to the amber rule is written in the skill (T050).

## Step 2 — `components/InstallSheet.jsx` (+ `.module.css`)
- A Mantine `Drawer` `position="bottom"`, `opened`, `onClose`, a title (the accessible name), the close button,
  Esc; **no `size` prop** (Mantine 9's `size="auto"` resolves to an undefined variable and the sheet falls back to
  full height): the CSS module sizes it to its content, `classNames={{ content: … }}` with `height: auto;
  max-height: 85dvh`; radius on the top corners; content max 560 px wide, centred. The screenshots show it fitting
  its content.
- Title: iOS "Add nexusHome to your home screen"; others "Install nexusHome". Subtitle: "It installs from the
  browser, no app store needed."
- Steps (`<ol>`, each a 24 px amber circle with the number in navy, a lucide icon, the text):
  - iOS: `Share` "Tap Share (in Safari it may be under ⋯)"; `SquarePlus` "Tap Add to Home Screen (scroll or tap
    View More if it is not there)"; `Check` "Keep Open as Web App on and tap Add". Then a note: "The installed app
    signs in on its own: Safari's session is not shared."
  - android-chromium: `EllipsisVertical` "Open the browser menu"; `Download` "Tap Install app (or Add to Home
    screen → Install)"; `Check` "Confirm".
  - firefox-android: `EllipsisVertical` "Open the browser menu"; `Download` "Tap Install"; `Check` "Confirm".
  - other: `EllipsisVertical` "Open your browser menu"; `Download` "Tap Add to Home Screen or Install"; `Check`
    "Confirm".

## Step 3 — layouts
- `components/AppLayout.jsx`: in `AppShell.Main`, **before** the content `Container`, `<InstallBanner sticky />`;
  the `Container` keeps its `pt="xl"`. `AppShell.Main` gets `tabIndex={-1}`.
- `components/AuthLayout.jsx`: `<InstallBanner />` between the `.top` brand row and the `main` column, on the
  same 1080 px column (static); the `<Stack component="main">` gets `tabIndex={-1}`.
- `styles/base.css`: `main:focus { outline: none; }` only for the programmatic focus (`main[tabindex="-1"]:focus`).

## Step 4 — i18n
`install.*` keys in `src/i18n/{en,es,gl}.json`: banner title, detail, install, close, region label; sheet titles,
subtitle, every step, the iOS note. Spanish and Galician natural, same meaning (es: "Instala nexusHome", "Se abre
como una app, desde la pantalla de inicio", "Instalar", "Ahora no"; gl: "Instala nexusHome", "Ábrese coma unha
app, desde a pantalla de inicio", "Instalar", "Agora non"; the steps likewise).

## Step 5 — unit tests
`InstallBanner.test.jsx`, `InstallSheet.test.jsx` (stub the platform as in T048's tests, `__resetForTests` in
`afterEach`, clear `localStorage`): absent on desktop, in standalone, after `appinstalled`, after Close (and back
7 days later with `vi.setSystemTime`), while the installed check is pending on Android, when it says installed;
present on `/login` (AuthLayout, not sticky: no `data-install-banner-sticky`) and inside the app (sticky); Close
moves focus to `main`; on Android with a captured event Install calls its `prompt()` once; on iPhone Install opens
the sheet named "Add nexusHome to your home screen" with the three iOS steps and the note; the sheet closes with its
button and Esc; Firefox Android and other steps. Existing tests stay green (the banner renders nothing in jsdom's
desktop UA by default).

## Step 6 — browser check (dev stack)
Playwright in the e2e image against Vite (:15173): a Chromium context emulating a phone (Pixel 7 and iPhone 15
user agents, viewport, `isMobile`, `hasTouch`; **without** `defaultBrowserType`), light and dark: the sign-in page,
a page inside the app scrolled (the banner sticky under the header), the iPhone sheet open, the Android sheet open.
Screenshots, and the measured banner height at 360 px in en, es, gl. Do not save anything against the dev database.

## DoD
1. From `platform/`: `make lint-frontend test-frontend build-frontend` pass, coverage thresholds kept.
2. Screenshots in `docs/tasks/evidence/T049/` (light/dark, sign-in, app sticky, both sheets) match nudge's look;
   contrast of the banner text and buttons ≥ 4.5:1 (computed, written in the evidence).
3. `make e2e` passes (desktop specs: no banner).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T049/frontend.txt` | pass |
| 2 | Look and placement | Playwright on the dev stack | `docs/tasks/evidence/T049/banner.md`, `*.png` | as described |
| 3 | End-to-end | `make e2e` | `docs/tasks/evidence/T049/e2e.txt` | pass |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/components/{InstallBanner,InstallSheet}.{jsx,module.css,test.jsx}` | Create |
| `platform/frontend/src/components/{AppLayout,AuthLayout}.jsx` | Modify |
| `platform/frontend/src/styles/base.css` | Modify |
| `platform/frontend/src/i18n/{en,es,gl}.json` | Modify |

Note: the nexusHome logo and palette (`#1a1a2e`, `#e2e8f0`, `#FCD34D`) do not change; the new "dynamic DNS"
logo of 2026-12-23 is ovh-dyndns-client's (its own repository, PR #55).
