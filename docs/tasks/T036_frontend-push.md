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
