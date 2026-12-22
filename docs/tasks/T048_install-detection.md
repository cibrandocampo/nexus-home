# T048 — Install detection and dismissal

**Plan**: docs/plans/install-banner.md · **Depends on**: none

## Context
The install banner (plan "Install banner", user decisions 2026-12-23) needs to know, before any UI: is this a
phone or tablet browser, is the app already installed (standalone, installed this session, or reported by
`getInstalledRelatedApps`), did Chrome offer its install dialog (`beforeinstallprompt`), and did the user close
the banner less than 7 days ago. nudge solves the first part in `~/workspace/nudge/frontend/src/utils/installPrompt.js`,
`hooks/useInstallPrompt.js` and `hooks/useInstallAction.js`: read them, port them to the platform's style
(2-space indent, semicolons, Prettier, `nexus:install-*` event names), with the plan's changes below. No UI here.

## Objective
`src/pwa/` holds the detection module, the dismissal module and the two hooks, fully unit-tested; the manifest
lists the app itself in `related_applications`. Nothing renders yet.

## Step 1 — `src/pwa/installPrompt.js`
- Listeners added at **module load**: `beforeinstallprompt` (`preventDefault`, keep the event) and
  `appinstalled` (installed this session, drop the event). Each change bumps a module **version counter** and
  notifies subscribers (`subscribe(cb)` returns an unsubscribe; `getVersion()`), for `useSyncExternalStore`.
- `isStandalone()`: `matchMedia('(display-mode: standalone)')` or `navigator.standalone === true`.
- `getPlatform()`: `'ios'` (iPhone/iPad/iPod, or `Macintosh` with `maxTouchPoints > 1`; also CriOS/EdgiOS/FxiOS,
  which contain "iPhone"), `'firefox-android'`, `'android-chromium'`, `'other'` — as nudge.
- `isMobile()`: nudge's rules (UA-CH `mobile`, Android/iPhone/iPod, iPadOS) **or** a captured
  `beforeinstallprompt` with `matchMedia('(pointer: coarse)')` (large Android tablets ask for the desktop site).
- `hasNativePrompt()`, `isInstalledThisSession()`, `waitForNativePrompt(timeoutMs = 1500)` (resolves true at once
  if captured; false at once unless `android-chromium` and `window.isSecureContext`; otherwise waits for the event
  or the timeout), `triggerNativePrompt()` (prompts once, clears the event, returns `userChoice`; throws without an
  event).
- `checkInstalled()`: where `navigator.getInstalledRelatedApps` exists, calls it once (memoised) and records
  `installed: true` when the list is non-empty; `installedCheck` is `'pending' | 'installed' | 'not-installed' |
  'unknown'` (`'unknown'` when the API is missing or throws); the answer bumps the version. Called at module load.
- `canInstall()`: `isMobile() && !isStandalone() && !isInstalledThisSession() && installedCheck !== 'installed'`
  and, on `android-chromium` with the API present, `installedCheck !== 'pending'` (no flash for an installed user).
- `__resetForTests()` (guarded by `import.meta.env.DEV`, true under Vitest): clears the event, the flags, the check,
  the version **and the dismissal module's state** (it calls `installDismissal`'s own reset). `src/test/setup.js`
  calls it in `afterEach`, next to `resetConnectionForTests()`, so no test leaks state into the next.

## Step 2 — `src/pwa/installDismissal.js`
- `DISMISS_DAYS = 7`, key `nexus-install-dismissed-at` (a millisecond timestamp).
- `isDismissed(now = Date.now())`: true while the stored time is less than 7 days old; a missing, unparseable or
  unreadable value (storage throws) → false.
- `dismiss(now = Date.now())`: writes the time; if the write throws, remembers it at **module level** so
  `isDismissed()` stays true for this page's life (the banner remounts when sign-in swaps layouts). It **bumps
  installPrompt's version counter** (one notifier for everything the hook reads), so the banner hides at once.
- `__resetDismissalForTests()`: clears the module-level flag (called by installPrompt's reset).

## Step 3 — hooks (`src/pwa/useInstallPrompt.js`, `src/pwa/useInstallAction.js`)
- `useInstallPrompt()`: `useSyncExternalStore(subscribe, getVersion)` (a primitive snapshot: an object would
  re-render forever), then returns `{ canInstall, platform, hasNativePrompt, dismissed, dismiss }` derived at render.
  `canInstall` does not include dismissal: `dismissed` is separate and the banner combines them.
- `useInstallAction()`: as nudge — `install()` ignores a second call while one runs; `waitForNativePrompt()` true →
  `triggerNativePrompt()`; false or a thrown error → open the sheet. Returns `{ install, sheetOpen, closeSheet }`.

## Step 4 — manifest
`platform/frontend/vite.config.js`, the `manifest` object: add
`related_applications: [{ platform: 'webapp', url: '/manifest.webmanifest' }]` (keep `prefer_related_applications`
absent/false). The e2e install spec (`e2e/tests/pwa/install.spec.js`) still passes (it checks name, display and
icons).

## Step 5 — unit tests (`src/pwa/*.test.js(x)`)
User agents (stub `navigator.userAgent`, `userAgentData`, `maxTouchPoints`): Android Chrome, Android Firefox,
iPhone Safari, iPhone CriOS, iPadOS as Macintosh with touch, desktop Chrome, UA-CH mobile; a desktop UA with a
captured event and a coarse pointer counts as mobile, with a fine pointer it does not. Standalone (stubbed
`matchMedia`, `navigator.standalone`). A dispatched `beforeinstallprompt` is `preventDefault`ed and captured, bumps
the version; `appinstalled` clears it. `waitForNativePrompt`: resolves on the event, times out (fake timers),
answers false at once off Android Chromium or in an insecure context. `triggerNativePrompt` prompts once and throws
after. `checkInstalled`: API missing → unknown; resolves `[{…}]` → installed (and `canInstall` false); `[]` →
not-installed; throws → unknown; never settles → unknown after 1 s (fake timers); pending on Android Chromium →
  `canInstall` false until it answers. Dismissal:
under 7 days hidden, at 7 days back, storage `getItem`/`setItem` throwing. Hooks: `renderHook` re-renders on the
re-renders after `dismiss()`; event; `useInstallAction` prompts once and ignores a second tap; falls back to the sheet when no event.
Follow `test-discipline`; the reset runs in `setup.js`'s `afterEach` (add it there).

## DoD
1. From `platform/`: `make lint-frontend test-frontend build-frontend` pass, coverage thresholds kept, the new
   modules ≥ 95 % statements.
2. `grep -n related_applications frontend/vite.config.js` shows the entry; `make e2e` passes (manifest unchanged
   otherwise).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T048/frontend.txt` | pass, coverage kept |
| 2 | Manifest and e2e | `make e2e` | `docs/tasks/evidence/T048/e2e.txt` | pass |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/pwa/{installPrompt.js,installDismissal.js,useInstallPrompt.js,useInstallAction.js}` | Create |
| `platform/frontend/src/pwa/*.test.js(x)` for each | Create |
| `platform/frontend/vite.config.js` | Modify (`related_applications`) |
| `platform/frontend/src/test/setup.js` | Modify (reset the install modules after each test) |
