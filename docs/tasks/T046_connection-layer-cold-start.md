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
