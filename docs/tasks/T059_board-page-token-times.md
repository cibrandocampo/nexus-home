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
