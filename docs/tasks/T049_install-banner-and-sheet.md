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

## Execution evidence
**Date**: 2026-12-23
**Files**:
- `platform/frontend/src/components/InstallBanner.jsx` + `.module.css` — new: nudge's `action` notice (navy
  tile, amber icon and Install, Close "Not now" moving focus to `main`); `sticky` in the app (under the header,
  z 99, page colour behind the inset tile, `ResizeObserver` → `--install-banner-h`, written at mount too).
  Renders the sheet.
- `platform/frontend/src/components/InstallSheet.jsx` + `.module.css` — new: Mantine `Drawer` bottom, no `size`
  prop, content `height: auto; max-height: 85dvh`, max 560 px; steps per platform with amber numbered circles and
  lucide icons; the iOS note.
- `components/AppLayout.jsx` (`<InstallBanner sticky />` before the Container, `AppShell.Main tabIndex={-1}`),
  `components/AuthLayout.jsx` (`<InstallBanner />` between the brand row and `main`, `tabIndex={-1}`).
- `styles/base.css` — `scroll-padding-top` while the sticky banner is there; no outline on the page's
  programmatic focus.
- `i18n/{en,es,gl}.json` — `install.*`.
- Tests: `InstallBanner.test.jsx` (10), `InstallSheet.test.jsx` (5).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T049/frontend.txt` | PASS: 447 tests, coverage 99.87 % statements |
| 2 | Look and placement | `docs/tasks/evidence/T049/banner.md`, `*.png`, `check.mjs` | PASS: sheet 212/839 px (Android) and 284/659 px (iPhone), fits its content; in the app scrolled 698 px the banner's top = header bottom = 56; `--install-banner-h` 78px, scroll padding 142px; 66 px tall at 360 px in en/es/gl; contrast 13.8:1 (text), 11.8:1 (button) |
| 3 | `make e2e` | `docs/tasks/evidence/T049/e2e.txt` | PASS: 43 passed |

### Decisions
- The banner height is written at mount and on every resize (the jsdom `ResizeObserver` stub never calls back;
  a real browser gets the same value either way).
- In dark mode the navy tile sits close to the page colour, as nudge's does: kept exactly nudge's (the text and
  the amber button carry it, contrast above).
- The Install button is a plain `<button>` styled in the module, not Mantine's `Button`: the colours are fixed in
  both schemes, outside the theme (the amber exception).

## QA — APPROVED (round 1)

**Date**: 2026-12-23

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend test-frontend build-frontend` (run 1) | `docs/tasks/evidence/T049/qa/frontend.txt` | FAIL: lint OK; 446/447, `FirmwareSection.test.jsx` "keeps the firmware on screen through a poll that hit a connection problem" threw an act() warning (the test T048 already tried to de-flake) |
| 2 | That file alone, 5 times | `docs/tasks/evidence/T049/qa/firmware-section-rerun.txt` | PASS: 19/19 every run |
| 3 | `make lint-frontend test-frontend build-frontend` (run 2) | `docs/tasks/evidence/T049/qa/frontend-run2.txt` | PASS: 447/447, coverage 99.87 % statements / 97.23 % branches, `src/components` 100 % lines, build OK |
| 4 | `make e2e` (includes the working tree's new `install-banner.spec.js`) | `docs/tasks/evidence/T049/qa/e2e.txt` | PASS: 51 passed |
| 5 | Browser check on the dev stack (Pixel 7 / iPhone 15 UAs on Chromium, light/dark), re-run by QA with extra probes | `docs/tasks/evidence/T049/qa/browser-run.txt`, `docs/tasks/evidence/T049/qa/shots/*.png` | PASS: same measures as the implementer's (sheets 212/839 and 284/659 px; sticky top 56 = header bottom; `--install-banner-h` 78px, scroll padding 142px; 66 px at 360 px in en/es/gl); tile `#1a1a2e`/`#e2e8f0`, radius 8px, title 600, Install 700 amber/navy 65×44, Close 44×44 "Not now"; Close → focus on `MAIN`, timestamp stored, gone after reload; desktop: no banner |
| 6 | Contrast | `docs/tasks/evidence/T049/qa/browser-run.txt` | PASS: text 13.8:1, button 11.8:1 |
| 7 | Screenshots vs nudge's look (navy inset tile, amber icon and CTA, sheet fitting its content, amber numbered steps) | `docs/tasks/evidence/T049/qa/shots/` | PASS |
| 8 | Scope and code review (steps 1–5, files table, i18n en/es/gl, no TODOs, tests per concept) | `git diff` | PASS |

### Observations (non-blocking)
- `FirmwareSection.test.jsx` (connection-problems case) is still flaky under the full parallel suite (1 failure
  in 2 full runs, 0 in 5 isolated runs). Not touched by T049 and not reproducible in isolation, but it can turn CI
  red: worth a `/fix` (the act() warning comes from a late query update after the test's last assertion).
- `InstallSheet.jsx:48` — the `?? STEPS.other` fallback for an unknown platform is the only uncovered branch.
- `InstallBanner.jsx` — `Math.ceil(ref.current.offsetHeight)` is a no-op (`offsetHeight` is already an integer:
  78.375 px measured, 78px written); `getBoundingClientRect().height` would give the ceil the plan intended. The
  8 px of extra scroll padding absorbs the difference.
- The banner unit test covers the iPhone sheet's name; its steps and note are covered in `InstallSheet.test.jsx`.
- The working tree already holds T050 changes (e2e spec, docs, CHANGELOG, skill); they were not reviewed here.
