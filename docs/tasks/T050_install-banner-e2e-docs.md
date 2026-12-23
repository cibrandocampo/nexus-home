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

## Execution evidence
**Date**: 2026-12-23
**Files**:
- `platform/e2e/tests/pwa/install-banner.spec.js` — new, 8 tests in the `pwa` project: Android with a synthetic
  `beforeinstallprompt` (prompt called once, no sheet), Android without it (the steps after the wait), iPhone
  steps and Esc, "Not now" across a reload, standalone, installed per `getInstalledRelatedApps` (a
  `MutationObserver` from the init script proves the banner never appeared), desktop, and signed in on a
  412×480 Android viewport: scrolled (`scrollY > 0`), the banner's top equals the header's bottom.
- `platform/docs/install-app.md` — "The install banner" section.
- `platform/CHANGELOG.md` — Unreleased → Added: the install banner.
- `.claude/skills/platform-frontend/SKILL.md` — the install modules and components; the Brand row's amber
  exception.
- `platform/frontend/src/pages/admin/FirmwareSection.test.jsx` — the poll's `refetchQueries` now runs inside
  `act()`: its failed answer and the check it starts updated the page outside act, an act() failure seen under
  the full suite's load (T048's wait alone did not remove it; QA T049 saw it once more).
- `platform/frontend/src/components/InstallSheet.test.jsx` — an unknown platform gets the generic steps (QA T049
  observation).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-e2e && make e2e` | `docs/tasks/evidence/T050/e2e.txt` | PASS: 51 passed, the 8 banner tests in `[pwa]` |
| 2 | `make lint` | `docs/tasks/evidence/T050/lint.txt` | PASS |
| — | Frontend suite three times after the act() fix, then once more | `docs/tasks/evidence/T050/frontend-run{1,2,3}.txt`, `frontend.txt` | PASS: 447 ×3, then 448 |
| 3 | Phone (user) | `docs/tasks/evidence/T050/phone.md` | PASS (user, 2026-12-23, platform-v1.2.0 on the NAS: "works correctly") |

### Decisions
- The sticky test appends a 2000 px filler to `main` so the page scrolls whatever the e2e overview holds (the task
  asked for a page that scrolls; the e2e stack has no boards).

## QA — APPROVED (round 1)

**Date**: 2026-12-23

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint` (backend, frontend, simulator, e2e Prettier) | `docs/tasks/evidence/T050/qa/lint.txt` | PASS |
| 2 | `make test-frontend` (with the act() fix and the new InstallSheet case) | `docs/tasks/evidence/T050/qa/frontend.txt` | PASS: 37 files, 448 tests, coverage thresholds met, no act() warning |
| 3 | `make e2e`: the 8 banner tests run in `[pwa]` | `docs/tasks/evidence/T050/qa/e2e.txt` | PASS: 51 passed |
| 4 | The spec's negative assertions can fail: a mutant copy (standalone stub `matches: false`; `getInstalledRelatedApps` resolving `[]`) run in the `pwa` project | `docs/tasks/evidence/T050/qa/mutation.txt` | PASS: both mutant tests fail (banner found; `__bannerSeen` true) |
| 5 | Spec against Step 1: Pixel 7 / iPhone 15 descriptors without `defaultBrowserType`, `en-GB`; synthetic `beforeinstallprompt` → `prompt` once, no sheet; steps sheet without it; iPhone three steps + Esc; "Not now" across a reload; standalone; installed with the MutationObserver; desktop; signed in 412×480, `scrollY > 0`, banner top = header bottom | review of `platform/e2e/tests/pwa/install-banner.spec.js` | PASS |
| 6 | Docs against the code: install-app.md (Chrome's dialog vs steps, iOS steps match `en.json` `ios1–3`, 7 days = `DISMISS_DAYS`, hidden installed/computer); CHANGELOG Unreleased → Added; skill line (`related_applications` in `vite.config.js`, 1 s `INSTALLED_CHECK_MS`, `--install-banner-h` in `base.css`, `src/test/install.js`, `setup.js` reset, `AppLayout` sticky / `AuthLayout` static) | review | PASS |
| 7 | Phone check (DoD 3) | `docs/tasks/evidence/T050/phone.md` (after deploy) | NEEDS USER |

### Observations        (non-blocking)
- `.claude/skills/platform-frontend/SKILL.md`, Brand row: a full stop is missing in "…step numbers, nowhere else Regenerate icons with `make icons`".
- The Android-with-prompt test checks "no sheet" with `toHaveCount(0)`, which passes as soon as the count is 0; a sheet opened only after `prompt()` resolves would be caught only if it opened before the assertion ran. Low risk: `useInstallAction.js` returns right after `triggerNativePrompt`, and `InstallBanner.test.jsx` asserts the same way.
- The Android-without-prompt test does not assert the ~1.5 s wait itself (only that the sheet comes within 5 s); covered by the `installPrompt` unit tests.
