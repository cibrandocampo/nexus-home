# T036 — Frontend: push status, take over and ticking values

**Plan**: docs/plans/navigation-and-push.md (phase B) · **Depends on**: T035

## Context
After T035 the API exposes per device `push_capable`, `push_state`, `push_target` and `state_age_s`, the
take-over endpoint, and in `/api/system/status` `devices.push`, `heartbeat_s` and the admin `push_ready`.
With a 60 s heartbeat, values that move without a `rev` change (`door.since_s`, `light.remaining_s`,
`uptime_s`) would freeze between reads; the user decided the browser advances them.

## Objective
Users see how each device is followed; admins can take a board over; the counters move every second.

## Step 1 — Ticking values
A hook `useTicking(device)` returning `{sinceS, remainingS, uptimeS}` = stored value + (seconds since
this answer arrived + `state_age_s`), for `remainingS` minus and clamped at 0, recomputed every second
(one shared 1 s timer, paused in a background tab). The receive time is taken when the query data
changes (TanStack Query `dataUpdatedAt`). Use it in `DoorControl`, `LightControl` and the device
information's uptime. A command's answer (`state_age_s: 0`, T033) restarts the count.

## Step 2 — Device information
A row "Seguimiento": "Push (latido cada 60 s)" when `push_target == "own"` and `push_state == "ok"`;
"Consulta cada 2 s" otherwise, with the reason for admins (`push_state` failing, older firmware,
`elsewhere`: "Envía a otra plataforma", `none`: "DEVICE_BASE_URL sin IP"). Admins with `push_target ==
"elsewhere"` get a "Tomar el control" button (confirm dialog explaining the other platform falls back to
polling) calling `POST /api/devices/{id}/push/take-over`.

## Step 3 — Settings status
The status block shows "Push: N de M" and the heartbeat; admins see `push_ready` and its reason.

## Step 4 — i18n and tests
Keys in `en`, `es`, `gl`. Tests: ticking (fake timers: since grows, remaining stops at 0, a new answer
resets, background tab pauses); follow-up row per combination; take-over only for admins and only when
`elsewhere`, its dialog and error; status block push lines.

## DoD
1. From `platform/`: `make lint-frontend test-frontend build-frontend` pass.
2. Dev stack: with the light on, the countdown moves every second while the backend reads the
   simulator only every 60 s (the simulator's `/sim/status` request counter); the device page says
   "Push".
3. `make lint-e2e e2e` pass (labels changed on the device page).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint, tests, build | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T036/frontend.txt` | pass |
| 2 | Live counters on push | two screenshots 5 s apart + the simulator `/sim/status` request counter | `docs/tasks/evidence/T036/ticking.*` | countdown moved, no board read in between |

## Files
| File | Action |
|------|--------|
| `platform/frontend/src/devices/{useTicking.js,DoorControl.jsx,LightControl.jsx}` (+ tests) | Create / modify |
| `platform/frontend/src/pages/{DevicePage,SettingsPage}.jsx` (+ tests) | Modify |
| `platform/frontend/src/i18n/{en,es,gl}.json` | Modify |

## Execution evidence

**Date**: 2026-12-15

**Files**:
- `platform/frontend/src/devices/useTicking.js` — new: one shared 1 s clock (`useSyncExternalStore`), stopped
  in a hidden tab and when nothing ticks; `useStateAge` (state_age_s + time since the answer arrived, the
  arrival kept per answer object in a `WeakMap`); `useTicking` → `{sinceS, remainingS, uptimeS}`.
- `platform/frontend/src/devices/{DoorControl,LightControl}.jsx` — the door's "for …" and the light's
  countdown tick.
- `platform/frontend/src/devices/Tracking.jsx` — new: the "Tracking" row (push and heartbeat, or polled and,
  for admins, why), take-over button and confirm dialog for admins when the board pushes elsewhere.
- `platform/frontend/src/devices/devicesApi.js` — `useTakeOver` (writes the answer into both caches; its
  error is shown in the dialog).
- `platform/frontend/src/pages/DevicePage.jsx` — ticking uptime, the tracking row.
- `platform/frontend/src/pages/SettingsPage.jsx` — "Push: N of M", tracking with heartbeat and polling,
  admins' "Push from the boards" with the reason.
- `platform/frontend/src/i18n/{en,es,gl}.json` — the new keys (and `errors.push_unavailable`).
- Tests: `devices/useTicking.test.jsx`, `devices/Tracking.test.jsx` (new); `pages/{DevicePage,SettingsPage}.test.jsx`;
  `test/{devices,server}.js` (push fields, `state_age_s` 0, `heartbeat_s`).

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend test-frontend build-frontend` | `docs/tasks/evidence/T036/frontend.txt` | PASS: 316 passed, statements 99.91 %, build ok |
| 2 | Live counters on push (dev stack) | `docs/tasks/evidence/T036/ticking.txt`, `ticking-1.png`, `ticking-2.png` | PASS: "Light on, 1 min, 17 sec left" → "1 min, 12 sec left" in 5 s; 0 `/api/v1/state` reads on the simulator meanwhile; row "Push (heartbeat every 60 s)" |
| 3 | `make lint-e2e e2e` | `docs/tasks/evidence/T036/e2e.txt` | PASS: 28 passed |

### Decisions

- The arrival time of an answer is kept per answer object (the query hands out a new object for every
  answer that differs): a stale shared clock at first mount cannot shift it, and every component showing the
  same answer counts from the same moment. A command's answer is a new object: the count restarts.
- The intervals in the tracking row come from `/api/system/status` (`heartbeat_s`, `poll_interval_s`); until
  it arrives the row says just "Push" or "Polled".
- Reasons shown to admins: older firmware, push not set up here (`none`), pushes elsewhere, pushes failing,
  waiting for the first push (`own` with `off` or no state yet).
- Screenshots: taken with the E2E Playwright image on the host network (Vite refuses other host names), the
  simulator reached by its bridge address; the light was switched off again afterwards.

## QA — APPROVED (round 1)

**Date**: 2026-12-15

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Frontend lint and format (`make lint-frontend`) | `docs/tasks/evidence/T036/qa/lint-frontend.txt` | PASS |
| 2 | Frontend tests with coverage (`make test-frontend`): 316 passed, 27 files; new files 100 % lines (`Tracking.jsx` 100 % branches, `useTicking.js` 91.66 %: only the `device == null` fallback unreached) | `docs/tasks/evidence/T036/qa/test-frontend.txt` | PASS |
| 3 | Frontend build (`make build-frontend`) | `docs/tasks/evidence/T036/qa/build-frontend.txt` | PASS |
| 4 | Backend suite with coverage (`make coverage-backend`): 854 passed, 99 % | `docs/tasks/evidence/T036/qa/coverage-backend.txt` | PASS |
| 5 | Simulator suite (`make test-simulator`): 155 passed | `docs/tasks/evidence/T036/qa/test-simulator.txt` | PASS |
| 6 | Backend and simulator lint | `docs/tasks/evidence/T036/qa/lint-other.txt` | PASS |
| 7 | Garage firmware host tests (`make test`) | `docs/tasks/evidence/T036/qa/firmware-host-tests.txt` | PASS |
| 8 | DoD 2, dev stack, simulator garage-5e1a0a (push own/ok): tracking row "Push (heartbeat every 60 s)"; 0 `/api/v1/state` reads on the simulator over 5 s while the countdown and uptime advanced; light restored to off | `docs/tasks/evidence/T036/qa/ticking-live.txt`, `ticking-1.png`, `ticking-2.png` | PASS |
| 9 | DoD 2, "every second": MutationObserver trace of the countdown vs the page's refetches: one change per second (59, 58, 57 … 52) while the stored `remaining_s` stays 600 and only `state_age_s` grows | `docs/tasks/evidence/T036/qa/ticking-fine.txt` | PASS |
| 10 | DoD 3, `make lint-e2e e2e`: 28 passed | `docs/tasks/evidence/T036/qa/e2e.txt` | PASS |

### Observations (non-blocking)
- Step 1 asked for the receive time from TanStack `dataUpdatedAt`; the hook records the first render of each
  answer object (`WeakMap`) instead, a documented decision. Consequence: an answer written into a cache
  nobody renders (e.g. `store()` into the list cache from the device page) starts counting when it is first
  shown, until the next refetch (≤ 2 s) replaces it. Harmless at the current refetch pace.
- `useStateAge` keeps a `device == null` fallback no caller reaches (the two uncovered branches).
- Docs (platform README, `docs/configuration.md`, CHANGELOG) are not touched here; the plan assigns them to
  T037.
- A 1 s fixed-interval sampler aliases against the 1 s tick (it saw 2 s steps); the observer trace (#9) is
  the reliable proof.
