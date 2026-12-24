# T059 — Board web page: ask for the token, send the time, relative times

**Plan**: docs/plans/board-time.md · **Depends on**: T058

## Context
The page (`firmware/web.h`) reads `/state`, `/log` and `/info` with plain `fetch` and no token, every 1.5 s, and asks for the token with
`prompt()` when a command gets a 401. Since T057 all of them need it.

## Objective
The page asks for the token once per browser, sends the browser's time with every request, and never shows clock times.

## Step 1 — One way to call the API
Every request goes through `api()`, which adds `Authorization` and `Nexus-Time: new Date().toISOString()` (already the exact
format). No `fetch` anywhere else in the page.

## Step 2 — Token form
Consult the `modern-web-guidance` skill first (forms, accessibility).
- No stored token, or a 401 `unauthorized`: polling stops and a form in the page asks for it (labelled, `type=password` with
  `autocomplete=current-password`, Enter submits). It is stored only after a request with it succeeds. A wrong one says so.
- 401 `no_token`: no form, but a text: the board has no token yet; add it to the platform or use setup mode.
- No `prompt()` left. Changing the token in Settings keeps working without asking again.
- Nothing of the state is shown before the token is accepted.

## Step 3 — Relative times
`when()` returns only "just now", "5 min ago", "3 h ago", "2 d ago", from `uptime_s − t`. The clock-time branch goes. Label for
the `clock_set` event ("Clock set", and "Clock corrected by 12 s" when `value` is above 0).

## DoD
1. In `devices/garage-iot-controller`: `make build` passes; note the flash size.
2. `grep -c "prompt(" firmware/web.h` gives 0, and `fetch(` appears once.
3. The page in a browser (Playwright container, page extracted from `web.h` and served in front of the simulator, in a throwaway
   directory): first visit, wrong token, right token, reload, `no_token`, a 390 px wide screen, light and dark. No console errors.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Build | `make build` | `docs/tasks/evidence/T059/build.txt` | links |
| 2 | Greps | as DoD 2 | `docs/tasks/evidence/T059/grep.txt` | 0 and 1 |
| 3 | Browser | as DoD 3 | `docs/tasks/evidence/T059/*.png` | each state correct |

## Files
| File | Action |
|------|--------|
| `devices/garage-iot-controller/firmware/web.h` | Modify |
| `devices/garage-iot-controller/README.md` ("Web") | Modify |

## Execution evidence
**Date**: 2026-12-24
**Files**: `firmware/web.h` — token form, one `api()` for every request with the token and the browser's time, relative times, `clock_set`
texts; garage `README.md` ("Web").

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Build | `evidence/T059/build.txt` | links, 132000 bytes (50 % of the flash) |
| 2 | Greps | `evidence/T059/grep.txt` | 0 `prompt(`, 1 `fetch(` |
| 3 | Browser, page served by the simulator | `evidence/T059/browser.txt`, `*.png` | 6 passed, no console errors |
| 4 | Browser against the bench board (extra) | `evidence/T059/board.txt`, `board.png` | see the file |

### Decisions
- The page keeps its one dark theme: the light and dark checks emulate the system preference and look the same.
- The simulator serves the page itself in the check: Chromium blocks its requests when the test injects it. The check adds a
  `/networks` answer, which the simulator does not have.
- While the board has no token the page keeps asking, so it moves to the form by itself once one is set. With the form shown, it stops.
- Under a minute the page says "12 s ago", as before: still relative.
- After QA: with no token on the board, the header no longer stays at "offline" once the board answers again (O1); the browser
  check covers it.
- A "Show token" button, as the forms guide recommends. A token that a header cannot carry is refused without being sent.

## QA — APPROVED (round 1)

**Date**: 2026-12-24

Evidence in `docs/tasks/evidence/T059/qa/`.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make build`: links, 132000 bytes | `build.txt` | PASS |
| 2 | `prompt(` 0, `fetch(` 1 | `grep.txt` | PASS |
| 3 | Browser harness on fresh copies: first visit, wrong and right token, reload, `no_token`, 390 px, light and dark; run twice | `browser.txt`, `browser2.txt`, `shots/` | PASS |
| 4 | The harness fails on 4 mutations: token stored before it is accepted, no `Nexus-Time`, polling with the form open, a clock time in `when()` | `mutations.txt` | PASS |
| 5 | Own probes: unusable and stale stored token, `Nexus-Time` on every request (POST too), token refused in Settings, 401 on a command | `probe.txt` | PASS |
| 6 | Firmware host tests; backend (922), frontend and simulator (186) tests; platform linters | `host.txt`, `backend.txt`, `frontend.txt`, `simulator.txt`, `lint.txt` | PASS |

Not run: the platform's end-to-end suite (nothing under `platform/` changed) and the bench board (extra row 4 above, not verified by QA).
The first probe run failed on a mistake of the probe: the field's `minlength` stopped the short token before it was sent (`probe-first-run.txt`).

### Observations        (non-blocking)
- **O1**: `web.h`, `shut()`: with the "No access token yet" text shown, if the board drops off and comes back the header stays at "offline"
  until a token is set, because `shut()` returns early when `locked==why` (seen in `probe.txt`).
- **O2**: `when()` also returns "5 s ago" to "59 s ago"; Step 3 lists only "just now", minutes, hours and days. Still relative, as the
  plan asks, but not noted under Decisions.
- **O3**: the browser check is not in the repository, so nothing guards the page against regressions later.
