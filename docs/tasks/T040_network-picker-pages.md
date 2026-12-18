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

## Execution evidence
**Date**: 2026-12-18
**Files**:
- `firmware/web_picker.h` — new: `PICKER_JS`, the picker shared by both pages (`Picker(prefix, ageText)`: fill, start, check, body).
- `firmware/web_setup.h` — select + "Other network…" + password rules; "Scan again" (`?scan=1`) under `#if SCAN_AGAIN`; includes `config.h` and `web_picker.h`.
- `firmware/web.h` — Settings: list loaded when the section opens, "Search again", the `/state` poll paused while a networks request is open (`scanning`), password rules.
- `NOTES.md` — sizes and flash; status table flash %.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make test` + `arduino-cli compile` | evidence/T040/build.log | PASS: tests pass; flash 48 % (was 45 %), RAM 69 %; no warning in `firmware/`. Pages (dumped by `dump_pages.cpp`, the exact compiled strings): `SETUP_PAGE` 5582 → 9266 B, `WEB_PAGE` 21003 → 24934 B |
| 2 | Settings picker on the bench board (2.2.0 + T040, `make upload`) | evidence/T040/settings.log + `settings_*.png` | PASS 18/18: real list after 7.7 s (4 networks), current SSID preselected, no "offline" during the scan; with a fake list open hides the password, "Other network…" shows the name field |
| 3 | Request bodies (POST intercepted and aborted) | evidence/T040/bodies.log | PASS (a)-(d), plus (e) protected network with its password |
| 4 | Setup page (dumped page, `stub.py` on 8099) | evidence/T040/setup.log + `setup_*.png` | PASS 21/21, same checks plus option text, "Found at start-up" (`age_s` 95), "Scan again" → `?scan=1`, disabled with "Searching…", choice kept |
| 5 | Phone | — | T041 (user) |

### Decisions
- **One shared script** (`web_picker.h`) instead of two copies: same behaviour guaranteed in both pages; the ids
  differ only by a prefix (`s_` in Settings). Each page still carries its own copy in flash (pages are separate
  strings).
- **Hint for a listed protected network other than the current one**: "The password of this network." instead of
  "Empty for an open network." (which the task lists for "another network"): for a network known to be protected,
  empty is refused, so that hint would mislead. "Empty for an open network." stays for "Other network…" and when
  there is no list; "Empty keeps the saved password." for the current network.
- Signal glyphs `▂▃▅▇` / `▁`: `█` rendered as a white square in the screenshots.
- Error: inline text (`textContent`) + `aria-invalid` + `aria-describedby` only while shown, focus on the password
  (modern-web-guidance `forms`, `accessible-error-announcement`); helper buttons `type="button"`; the name field
  without autocorrect/spellcheck.
- `label:has(+select[hidden])` hides the "Network" label when there is no list (the name field has its own label).
- The setup page's "(saved password)" placeholder is gone: the per-case hint replaces it.

## QA — APPROVED (round 1)

**Date**: 2026-12-18

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Firmware host tests (`make test`) | `docs/tasks/evidence/T040/qa/make_test.txt` | PASS (all four suites) |
| 2 | `arduino-cli compile --warnings all`, release and `-DSCAN_AGAIN=0` | `docs/tasks/evidence/T040/qa/compile.txt` | PASS: 126048 B flash (48 %), RAM 69 %; SCAN_AGAIN=0 125688 B (47 %); no warning from `firmware/` (only core/library ones) |
| 3 | Page sizes, own dump (`qa_dump.cpp`, host g++ with the stubs), HEAD vs working tree | `docs/tasks/evidence/T040/qa/dump.txt`, `dump_head.txt` | PASS: `SETUP_PAGE` 5582 → 9266 (8905 without Scan again), `WEB_PAGE` 21003 → 24934, as recorded in NOTES |
| 4 | Inline scripts parse (setup 1/0, main page) | `docs/tasks/evidence/T040/qa/jscheck.txt` | PASS |
| 5 | Bench board serves this build: `GET /` byte-identical to the dumped working-tree `WEB_PAGE`; 2.2.0, normal mode | `docs/tasks/evidence/T040/qa/bench_page_cmp.txt`, `bench_info.json`, `bench_info_after.txt` | PASS |
| 6 | DoD 2: Settings picker on the bench board (own Playwright `qa_settings.js`, every POST aborted) | `docs/tasks/evidence/T040/qa/settings.log`, `qa_settings_*.png` | PASS 61/61: no `/networks` on page load; real list (4 networks) after 7.3 s, current SSID preselected, no "offline" in 71 samples; fake list: option texts, open hides + clears the password, "Other network…" shows a required name field; `/state` poll paused during a 4 s networks request and resumed after; failed re-search keeps the list; failure / network error / empty list fall back to the required name field |
| 7 | DoD 3: request bodies (a)–(d) + (e), POST intercepted and aborted | `docs/tasks/evidence/T040/qa/settings.log` | PASS: (a) same SSID + `""`; (b) `guest-open` + `""`; (c) no request, error text, `aria-invalid`, focus, cleared on typing; (d) `hidden-x` + `""`; (e) password sent |
| 8 | DoD 4: setup page (own `qa_stub.py` on 8099, `qa_setup.js`) | `docs/tasks/evidence/T040/qa/setup.log`, `qa_setup_*.png` | PASS 40/40: same checks against `POST /api/v1/setup`, "Found at start-up" (`age_s` 95), "Scan again" → `?scan=1`, disabled with "Searching…", choice kept, failure keeps the list; `SCAN_AGAIN=0` page has no button and works; no page errors |
| 9 | Platform unit suites (`make test`: backend, frontend, simulator) | `docs/tasks/evidence/T040/qa/platform_test.txt` | PASS: 854 + 316 + 158 passed |
| 10 | DoD 5: setup page on a phone | — | NEEDS USER (T041) |

### Observations        (non-blocking)
- **README layout**: `README.md` "Layout" lists every firmware file but not the new `firmware/web_picker.h`.
  T041 edits the README; it should add the line there (T041's checklist does not mention it).
- **`web_picker.h` header** points to README "Networks" for the password rules; that section does not describe
  them (nor does the rest of the README). T041's README work is the place to add them, or the reference should go.
- **Setup page, `GET /settings` failing** (`setup_settings_fail.log`): the networks are never requested, the hint
  stays "Reading the networks found at start-up…", and the name field is no longer `required` (HEAD had it in the
  markup), so the form sends `"wifi_ssid":""`. The firmware rejects it (`invalid_ssid` in `applyFields`), so no
  harm; a rare path on the board's own network.
- **Fresh board** (no stored SSID): "Other network…" is preselected with an empty name rather than a listed
  network. It follows the task's rule; the user has to pick, which the browser enforces.
- **"Other network…" after a listed current network** shows the name field prefilled with the current SSID, and
  the hint "Empty keeps the saved password." consistently; typing another name switches the hint.
- On a 390 px viewport the longest option text is cut by the select ("… protecte"); worth a look in T041's
  phone check.
- The "The password of this network." hint deviates from the task's wording for listed protected networks; the
  reason is recorded in Decisions and is sound.
