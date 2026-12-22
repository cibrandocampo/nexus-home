# T050 — Install banner end to end, docs and the user's check

**Plan**: docs/plans/install-banner.md · **Depends on**: T049

## Context
T048–T049 build the install banner. The e2e suite (`platform/e2e`) has a `pwa` project (full Chromium,
`channel: 'chromium'`, `--unsafely-treat-insecure-origin-as-secure` for `BASE_URL`'s origin; `PWA_BROWSER` exported
from `playwright.config.js`) that runs `tests/pwa/*.spec.js` after the `chromium` project. Device emulation must
stay on Chromium: a WebKit device descriptor (iPhone) carries `defaultBrowserType: 'webkit'`, which Playwright
refuses in `test.use` inside a describe and which would lose the secure-origin flag.

## Objective
An e2e spec proves the banner's wiring in a real browser; the docs, the CHANGELOG and the frontend skill describe
it; the user checks it on the phone.

## Step 1 — `e2e/tests/pwa/install-banner.spec.js`
Build mobile contexts with `browser.newContext({ ...phone })` where `phone` takes `userAgent`, `viewport`,
`deviceScaleFactor`, `isMobile`, `hasTouch` from `devices['Pixel 7']` / `devices['iPhone 15']` (destructure out
`defaultBrowserType`), `baseURL`, `locale: 'en-GB'`.
- Android UA: the sign-in page shows the region "Install the app"; an `addInitScript` dispatches a synthetic
  `beforeinstallprompt` (an `Event` with `prompt()` recording a call and `userChoice` resolving `accepted`) after
  load; Install → the recorded `prompt` was called once, no sheet opened. Without the event, Install opens the sheet
  "Install nexusHome" after ~1.5 s.
- iPhone UA: Install opens the sheet "Add nexusHome to your home screen" with its three steps; Esc closes it.
- Close hides the banner; after a reload it is still hidden (localStorage).
- Standalone: an `addInitScript` stubbing `matchMedia('(display-mode: standalone)')` to match → no banner.
- Installed: an `addInitScript` making `navigator.getInstalledRelatedApps` resolve `[{ platform: 'webapp' }]` on the
  Android UA, and a `MutationObserver` (same init script) recording on `window` whether `[data-install-banner]` ever
  appeared; after 2 s, `page.evaluate` reads it: never appeared.
- Desktop context (the project's default) → no banner.
- Signed in (admin, `loginAsAdmin` from `tests/helpers.js`) on the Android UA with a short viewport (412×480, so the
  page scrolls): scroll the page, assert `window.scrollY > 0`, then the banner's top equals the header's bottom
  (sticky, not scrolled away).

## Step 2 — Docs
- `platform/docs/install-app.md`: a short section "The install banner": who sees it, Install on Android (Chrome's
  dialog once Chrome offers it — after a tap and ~30 s on the site —, the steps before), the iPhone steps (iOS 26),
  "Not now" for 7 days, hidden once installed.
- `platform/CHANGELOG.md` `## Unreleased` → `### Added`: the install banner.
- `.claude/skills/platform-frontend/SKILL.md`: the visual-system "Brand" row gets the exception (the install banner
  and its sheet use the navy tile and amber, as nudge; nowhere else); a line on `src/pwa/installPrompt.js`,
  `installDismissal.js`, the hooks and `InstallBanner`/`InstallSheet`.
- `.claude/skills/dev-workflow/SKILL.md` only if a target changed (none expected).

## DoD
1. From `platform/`: `make lint-e2e` and `make e2e` pass; the new spec runs in the `pwa` project.
2. `make lint` passes.
3. **User (phone, not Claude)**, after the release is deployed: on Android a first quick visit's Install opens the
   steps, a later visit's opens Chrome's dialog and installs; with the app installed the banner does not show in
   Chrome; on the iPhone the sheet's steps match the screens of its iOS version; "Not now" hides it; the installed
   app never shows it. Recorded in `docs/tasks/evidence/T050/phone.md` when the user reports it.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | e2e | `make lint-e2e && make e2e` | `docs/tasks/evidence/T050/e2e.txt` | pass, banner spec in `[pwa]` |
| 2 | Lint | `make lint` | `docs/tasks/evidence/T050/lint.txt` | pass |
| 3 | Phone (user) | user's report | `docs/tasks/evidence/T050/phone.md` | as listed |

## Files
| File | Action |
|------|--------|
| `platform/e2e/tests/pwa/install-banner.spec.js` | Create |
| `platform/docs/install-app.md`, `platform/CHANGELOG.md` | Modify |
| `.claude/skills/platform-frontend/SKILL.md` | Modify |
