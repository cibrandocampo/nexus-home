# T040 — The network picker on the setup page and in Settings

**Plan**: docs/plans/wifi-network-picker.md · **Depends on**: T039

## Context
`GET /api/v1/networks` (T039) answers `{"networks":[{"ssid","rssi","secure"}…],"age_s":N|null}`, strongest
first; no token in setup mode, bearer token in normal mode. In setup mode a plain GET returns the boot list and
`?scan=1` rescans only if `SCAN_AGAIN` is true in `firmware/config.h` (T038's decision, in NOTES "WiFi scan
(probe…)"). A scan takes seconds (NOTES has the measured time) and the board answers nothing meanwhile.

Both pages are inline HTML strings: `firmware/web_setup.h` (`SETUP_PAGE`, posts `POST /api/v1/setup`) and
`firmware/web.h` (normal page; folded Settings section with `s_ssid` (`required`), `s_pass`; posts
`POST /api/v1/settings`; the page polls `GET /state` every 1.5 s). Today both send `wifi_password` only when
typed (setup: `if($('pass').value||!passSet)`; Settings: `if($('s_pass').value)`), so a new open network would
keep the old password. The firmware's `applyFields` (`http.cpp`) keeps the stored password for the same SSID
with `""` and clears it for a new SSID with `""`: the pages must **always** send the field.

Run the `modern-web-guidance` skill (its CLI in Docker) for select / form patterns before writing markup
(CLAUDE.md). Keep the pages' style tokens; they live in flash, so note the size change.

Browser checks use the platform's e2e image, which has `@playwright/test` installed: build it with
`sg docker -c "docker build -q -t nexus-e2e-runner platform/e2e"` and run a script with
`docker run --rm --network host -u $(id -u):$(id -g) -e NODE_PATH=/e2e/node_modules -e HOME=/tmp -v $PWD/docs/tasks/evidence/T040:/out -w /e2e nexus-e2e-runner node /out/<script>.js`
(`NODE_PATH` because Node resolves modules next to the script, not in `/e2e`; scripts `require('@playwright/test')`
and use its `chromium`; scripts and screenshots in the git-ignored evidence folder). Docker via `sg docker -c "…"`.

## Objective
Both pages pick the network from a list with signal bars and a lock, "Other network…" for a hidden one, the
password field hidden for an open network, and correct password semantics.

## Step 1 — Shared behaviour (same logic in each page)
- `<select>` with one `<option>` per network built with `new Option(text, value)` (never `innerHTML`): text = a
  text bars glyph (`▂▄▆█` style, quality from the `SIG` thresholds at `web.h` near `signal()`, copied into the
  setup page) + `🔒` if secure + SSID + the quality word and "protected"/"open" in the text itself (an option
  cannot carry hidden screen-reader text), e.g. `▂▄▆_ 🔒 home · good · protected`. Last option "Other network…" (a
  sentinel value with a data attribute, not a valid SSID).
- The SSID text input (setup `ssid`, Settings `s_ssid`) stays in the markup with its own visible label "Network
  name"; shown only for "Other network…"; its `required` is set only while it is shown (otherwise the browser
  blocks the submit). The select gets the existing "Network" label.
- Preselection: the current SSID (from `GET /settings`) if in the list; else "Other network…" with the SSID in
  the text input.
- Open network selected → password row hidden and cleared. Protected or "Other network…" → visible.
- Submit validation: a **protected** network **other than the current SSID** with an empty password → inline
  error "Enter the password of <ssid>" (set with `textContent`), no request.
- Request: **always** `wifi_password` (empty string when nothing typed); `wifi_ssid` = the selected SSID or the
  text input.
- Hints: setup "Leave empty to keep the saved password." and Settings placeholder "(unchanged)" become per-case:
  same network → "Empty keeps the saved password"; another network → "Empty for an open network".
- No list (request failed, or `networks` empty): select hidden, text input shown (as today) with a line "No
  networks found" / "Could not search for networks".
- Age line: "Found N s ago" from `age_s` (setup: "Found at start-up" when `age_s` > 60).

## Step 2 — Setup page (`web_setup.h`)
- Load `GET /api/v1/networks` with `/settings` at page load (no token).
- Only if `SCAN_AGAIN`: a "Scan again" button calling `?scan=1`; disabled with "Searching…" while waiting (up to
  ~12 s); on failure "Could not search for networks", keep the old list. The button is in the markup only when
  built with it: `SCAN_AGAIN` is a macro (`config.h`, T039), so `web_setup.h` (which then includes `config.h`)
  picks the string pieces with `#if SCAN_AGAIN` (adjacent string literals).

## Step 3 — Settings (`web.h`)
- Load the list only when the Settings `<details>` opens (its `toggle` event), with the token the page uses;
  "Searching networks…" meanwhile. Not on page load. A "Search again" button (the board limits to one scan per
  10 s, so it may return the cache: fine).
- While a networks request is in flight, pause the 1.5 s `/state` poll (the page's existing busy flag or a new
  one), so the page does not flash "offline" during the scan.

## Step 4 — Notes
`NOTES.md`: bytes of `SETUP_PAGE` and of the main page string before/after, flash % from `arduino-cli compile`
(T039 Step 4 command).

## DoD
1. `make test` passes; `arduino-cli compile` (T039 Step 4) prints flash and RAM % (recorded).
2. Bench board on this build (`make upload`). Playwright script against `http://<bench ip>/` with the token:
   open Settings → the select lists ≥ 1 network, the current SSID preselected; with `page.route` replacing
   `/api/v1/networks` by a fake list (an open `guest-open`, a protected `other-wpa`, the current SSID): choosing
   `guest-open` hides the password; "Other network…" shows the text input; no "offline" banner while the real
   list loads. Screenshots.
3. Request bodies, intercepting `POST /api/v1/settings` with `page.route` (aborted, never reaching the board):
   (a) current network, empty password → same SSID and `"wifi_password":""`; (b) `guest-open` → that SSID and
   `""`; (c) `other-wpa`, empty password → no request, inline error visible; (d) "Other network…" `hidden-x`,
   empty password → that SSID and `""`.
4. Setup page: extract `SETUP_PAGE` from `web_setup.h` into a file (a `python3 -I` one-off in the evidence
   folder) and serve it with a stub of `GET /api/v1/settings`, `GET /api/v1/networks` and `POST /api/v1/setup`
   (Python `http.server` in a container, `--network host`, port 8099); same checks as 2 and 3 against
   `POST /api/v1/setup`; and with `SCAN_AGAIN` the "Scan again" button calls `?scan=1`.
5. The setup page on a phone is T041's (user).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Tests + compile | `make test`, `arduino-cli compile` | evidence/T040/build.log | exit 0, % recorded |
| 2 | Settings picker | Playwright | evidence/T040/settings.log + png | list, preselect, open hides password |
| 3 | Settings bodies | Playwright route interception | evidence/T040/bodies.log | (a)–(d) as listed |
| 4 | Setup page | stub server + Playwright | evidence/T040/setup.log + png | same checks pass |

## Files
| File | Action |
|------|--------|
| devices/garage-iot-controller/firmware/web_setup.h | Edit |
| devices/garage-iot-controller/firmware/web.h | Edit |
| devices/garage-iot-controller/NOTES.md | Edit (sizes) |
