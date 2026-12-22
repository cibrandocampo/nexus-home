# T046 — The connection layer and the cold start

**Plan**: docs/plans/pwa.md · **Depends on**: T042, T045

## Context
T045 gives a connection store (`src/api/connection.js`: `'ok' | 'down'`, checks of `/api/health`, recovery).
The user decided (2026-12-22): while the platform is unreachable, a **grey layer over the whole app** blocks
every touch with a clear "no connection" message, the page underneath stays as it was (typed input, forms, the
login step and an open modal kept), and the layer goes away as soon as health answers ok. The plan's "Layer" and
"Cold start" bullets are the spec. Today a failed first session refresh sets `AuthProvider`'s status to
`anonymous` (`src/auth/AuthContext.jsx`), so a cold start with the platform down sends the user to the sign-in
page as if signed out.

Mantine 9.9.1 facts (checked by the refuter): `Portal` defaults to `reuseTargetNode: true`, so modals, menus,
dropdowns and notifications share one node `[data-mantine-shared-portal-node]`, a direct child of `body`.
z-indexes: modal 200, popover 300, overlay/notifications 400, `max` 9999 (`getDefaultZIndex`).

## Objective
While the store is `down`, a layer in its own portal at `getDefaultZIndex('max')` covers everything, every other
child of `body` is `inert`, the page stays mounted; on `ok` the layer goes and `inert` is removed. A cold start
with the platform unreachable shows the layer and never the sign-in page, and signs in once the platform is back.

## Step 1 — `ConnectionLayer` (`src/components/ConnectionLayer.jsx`)
- Reads the store with `useSyncExternalStore` (a `useConnection()` hook exported from `connection.js` or here).
- While `down`, renders with `createPortal` into its **own** node appended to `body` (not Mantine's shared portal
  node; or `<Portal reuseTargetNode={false}>`): a fixed full-viewport element, z-index `getDefaultZIndex('max')`,
  a grey background opaque enough that the page underneath reads as unavailable (e.g. the body colour at ~85 %
  opacity with a blur; light and dark schemes), catching all pointer events. Centered: the logo (reuse the SVG of
  `BrandMark`, T042), the title and a short hint. `role="alertdialog"`, `aria-modal="true"`, `aria-labelledby`
  / `aria-describedby` on the title and hint, focus moved to the layer when it appears (`tabIndex={-1}`).
- While `down`, sets `inert` on every child of `document.body` except the layer's node (this covers `#root` and
  Mantine's shared portal node), and removes exactly what it set when it goes away or unmounts. Mantine's
  notifications become inert too (timers keep running; acceptable).
- Mounted once, in `AppRoutes` inside `AuthProvider` next to `<Routes>` (`src/App.jsx`), so it also covers the
  sign-in page and the cold start.
- Text keys `connection.title` / `connection.hint`: en "No connection to nexusHome" / "Check this device's
  network, or whether the NAS is on. It will come back by itself."; es "Sin conexión con nexusHome" / "Revisa la
  red de este dispositivo o que el NAS esté encendido. Se recupera solo."; gl "Sen conexión con nexusHome" /
  "Revisa a rede deste dispositivo ou que o NAS estea aceso. Recupérase só.".

## Step 2 — Cold start (`src/auth/AuthContext.jsx`)
In the effect that restores the session:
- success → `signIn` as today.
- 401 or 429 → `anonymous` at once (as today).
- an error that started a check (`connection_problem`, an app JSON 500 or 503): keep status `loading` and wait
  for that check (expose from the store a way to await the current or next check result, e.g. `suspect()`'s
  promise):
  - check `down` → stay `loading` (the layer is on screen); when the store returns to `ok`, run the refresh
    again (same rules).
  - check `ok` → a `connection_problem` refresh runs again **once**; if that retry fails again while health
    still answers `200`, or the first error was any other (JSON 500/503 with health fine), → `anonymous` as
    today. A retry whose check ends `down` waits under the layer again, paced by the 2 s health polls.
- Any other error → `anonymous` (as today). `RequireSession` is unchanged: it shows its loader while `loading`.

## Step 3 — Unit tests
`src/components/ConnectionLayer.test.jsx`, `src/auth/auth.test.jsx`:
- the layer is absent while `ok`; while `down` it is shown with its title, `#root` children / the app content is
  `inert`, a typed value in an input survives an outage (still there after `ok`); with a Mantine `Modal` open
  (render without `env="test"` portals disabled, or assert on the portal node) the modal is covered and inert;
  `inert` is removed after `ok`; goes away on a health `200`, not on a 503;
- cold start: network down → the layer, never the sign-in page, and the session comes back after recovery;
  first refresh JSON 500 or 503 with health 503 → the layer, status `loading`; with health `200` → `anonymous`;
  401 and 429 → `anonymous` at once; a refresh that keeps failing with a proxy 502 while health answers `200` is
  retried once, then `anonymous` (no loop).

## DoD
1. From `platform/`: `make lint-frontend test-frontend build-frontend` pass (coverage thresholds kept).
2. Dev stack in a browser, light and dark scheme: with a form half typed (profile) and then with a modal open
   (devices, add), stop the backend container → the layer covers everything including the modal, nothing reacts
   to clicks or Tab; start it → the layer goes away within ~2 s, the typed text is still there. Screenshots.
3. Dev stack, cold start: backend stopped, reload the app → the layer, not the sign-in page; start the backend →
   the app opens signed in. Screenshots.
4. `make e2e` passes.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T046/frontend.txt` | pass |
| 2 | Layer over form and modal | dev stack, backend stopped and started | `docs/tasks/evidence/T046/layer-*.png` | covered, inert, input kept |
| 3 | Cold start | dev stack, reload with the backend stopped | `docs/tasks/evidence/T046/cold-start-*.png` | layer, then signed in |
| 4 | End-to-end | `make e2e` | `docs/tasks/evidence/T046/e2e.txt` | pass |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/components/{ConnectionLayer.jsx,ConnectionLayer.module.css,ConnectionLayer.test.jsx}` | Create |
| `platform/frontend/src/api/connection.js` | Modify (hook, awaiting a check, if not done in T045) |
| `platform/frontend/src/App.jsx` | Modify |
| `platform/frontend/src/auth/{AuthContext.jsx,auth.test.jsx}` | Modify |
| `platform/frontend/src/i18n/{en,es,gl}.json` | Modify |

## Execution evidence
**Date**: 2026-12-22
**Files**:
- `platform/frontend/src/components/ConnectionLayer.jsx` — new: a native modal `<dialog>` opened with `showModal()`
  while the store is `down`, closed on `ok`; logo, title (h1), hint, a "Trying again…" status, on a solid card;
  `cancel` refused, reopened if a browser closes it anyway; a module-level `window` capture listener stops every
  key while `down`.
- `ConnectionLayer.module.css` — new: full-viewport transparent dialog, grey blurred `::backdrop` (see-through),
  card on `--app-color-surface`, scroll containment, no focus ring on the whole screen.
- `ConnectionLayer.test.jsx` — new: absent while ok; shown and gone; stays on a health 503; typed input kept;
  cannot be dismissed; covers the sign-in page; over an open Mantine `Modal`, keys never reach it while down
  (Esc would close it), typed text kept, Esc works again after `ok`.
- `platform/frontend/src/App.jsx` — `<ConnectionLayer />` next to `<Routes>` inside `AuthProvider`.
- `platform/frontend/src/auth/AuthContext.jsx` — the session restore: connection problem or JSON 500/503 → wait
  for the check; `down` → stay `loading` and run again after the next `ok` check; `ok` → one more try after a
  connection problem, else `anonymous`; 401/429/other → `anonymous` at once. `nextCheckOk()` built on `onCheckOk`.
- `platform/frontend/src/auth/auth.test.jsx` — cold-start tests (network down then back; JSON 500 / 503 with
  health 503 and with health 200; 401 and 429 without asking health; one-off drop; a proxy 502 that keeps
  failing: two tries, no loop).
- `platform/frontend/src/test/setup.js` — jsdom lacks `HTMLDialogElement.showModal`/`close`: open/close stubs.
- `platform/frontend/src/i18n/{en,es,gl}.json` — `connection.title`, `connection.hint`, `connection.retrying`.
- `docs/plans/pwa.md` — "Layer" bullet: native dialog, keys, card (deviation recorded there).
- `.claude/skills/platform-frontend/SKILL.md` — connection problems, the layer, the cold start, connection tests.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T046/frontend.txt` | PASS: 390 tests, statements 99.85 %, branches 97.31 % |
| 1b | Red without the change | `cold-start-red.txt` (AuthContext stashed: 5 cold-start tests fail), `keys-red.txt` / `keys-green.txt` (key guard off: the modal test fails; on: 7 pass) | PASS |
| 2 | Layer over form and modal, light and dark | `docs/tasks/evidence/T046/layer.md`, `layer-form-*.png`, `layer-modal-*.png` | PASS: click blocked, Tab stays off the page, Esc closes neither; layer gone 0.1–0.35 s after the first health 200; typed text and modal kept |
| 3 | Cold start | `layer.md`, `cold-start-*.png` | PASS: layer over the loader, sign-in page never seen; signed in after the start |
| 4 | `make e2e` | `docs/tasks/evidence/T046/e2e.txt` | PASS: 33 passed |

### Decisions
- **Native modal `<dialog>` instead of a portal at `getDefaultZIndex('max')` with hand-set `inert`** (the task's
  Step 1). `showModal()` gives the top layer (above every Mantine portal, whatever its z-index), the browser's
  own inertness of the rest of the document, focus kept in the dialog and the dialog role
  (modern-web-guidance `dialog`: "DON'T add role="dialog", aria-modal, a focus trap, inert toggling or an Esc
  handler" to a native modal). Nothing to track as Mantine adds or removes portal nodes. The unit test can only
  check open/close (jsdom has no top layer or inertness); the browser run (DoD 2) checks the rest.
- **Keys**: found in the browser run, `inert` does not stop keydown on `window`, where Mantine's `useModal`
  listens (capture) and closes the modal on Esc — typed text lost. A `window` capture listener added at module
  load (before any modal, so it runs first) stops every key while `down`.
- **A solid card** behind the message: over a blurred busy page (an open modal) the text was not readable; the
  backdrop stays see-through so the page is still recognisable, as the user asked ("dejamos lo que haya, una capa
  gris por encima").
- **"Trying again…"** status under the hint, so the layer says it is working on it (key `connection.retrying`).
- With the user idle on a page that does not poll (profile, an open modal), the layer appears on their next
  request, not by itself: as designed (a failed or slow request starts the check).

## QA — APPROVED (round 1)

**Date**: 2026-12-22

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Frontend lint + Prettier | `docs/tasks/evidence/T046/qa/lint.txt` | PASS |
| 2 | Frontend tests with coverage (390 passed; statements 99.85 %, branches 97.31 %; `ConnectionLayer.jsx` 100 %, `AuthContext.jsx` lines 100 %) | `docs/tasks/evidence/T046/qa/test-frontend.txt` | PASS |
| 3 | Targeted suites (layer, auth, api) run twice more: 87 passed each | `docs/tasks/evidence/T046/qa/targeted-run2.txt`, `targeted-run3.txt` | PASS |
| 4 | Frontend build (Vite + injectManifest service worker) | `docs/tasks/evidence/T046/qa/build.txt` | PASS |
| 5 | All linters (`make lint`) | `docs/tasks/evidence/T046/qa/lint-all.txt` | PASS |
| 6 | Backend suite with coverage: 871 passed, 99 % | `docs/tasks/evidence/T046/qa/backend.txt` | PASS |
| 7 | Simulator suite: 158 passed | `docs/tasks/evidence/T046/qa/simulator.txt` | PASS |
| 8 | Firmware host tests (garage) | `docs/tasks/evidence/T046/qa/firmware-test.txt` | PASS |
| 9 | `make e2e`: 33 passed | `docs/tasks/evidence/T046/qa/e2e.txt` | PASS |
| 10 | DoD 2, own browser run (Playwright, dev stack; the layer triggered by an `offline` event, so no write request reached the backend): over a half-typed name modal (profile) and the open "Add a device" modal: the dialog is `:modal`, `elementFromPoint` on the field underneath is the layer, click blocked, typing does not change the field, programmatic `focus()` on it fails, Tab ×6 never reaches the page, Esc ×2 keeps the layer and the modal; layer gone 129 / 471 ms after the first health 200; typed text and modal kept; Esc closes the modal again after recovery | `docs/tasks/evidence/T046/qa/browser.txt`, `layer-form-{light,dark,back}.png`, `layer-modal-{light,dark,back}.png` | PASS |
| 11 | DoD 3, cold start: reload with the backend stopped → the layer over the loader, a MutationObserver never saw the "Sign in" heading; backend started → Overview, signed in, refresh count as expected (no loop) | `docs/tasks/evidence/T046/qa/browser.txt`, `cold-start-down-{light,dark}.png`, `cold-start-back.png` | PASS |
| 12 | Dev data untouched: only auth `POST`s sent; admin `first_name` unchanged (only sign-in timestamps moved); devices count 3 before and after; backend running and healthy at the end | `docs/tasks/evidence/T046/qa/browser.txt` | PASS |

### Observations        (non-blocking)
- Step 1 deviation (native modal `<dialog>` in the top layer instead of a portal at `getDefaultZIndex('max')`
  with hand-set `inert`) is recorded in the task and in the plan's "Layer" bullet; the browser run shows the
  same guarantees (covered, inert, focus held, keys stopped). The element's role is the native `dialog`, not
  the `alertdialog` Step 1 named; the title and hint are wired with `aria-labelledby` / `aria-describedby`.
- The backdrop is grey at 55 % with a blur, lighter than Step 1's "~85 %": the page underneath (e.g. the open
  modal's fields) stays legible behind the card. A deliberate choice recorded in the task; confirm with the user
  in T047's check if it should be more opaque.
- The screenshots show a narrow strip on the right (the page scrollbar gutter) that the backdrop does not tint.
  Cosmetic.
- `AuthContext.jsx` branches 69 and 73 (the `active` guards after an unmount during a check) are not covered;
  lines are 100 %.
