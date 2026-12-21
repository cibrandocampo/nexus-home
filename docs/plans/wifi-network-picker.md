# WiFi network picker for the garage controller

## Context

The garage controller (`devices/garage-iot-controller`, Arduino UNO R4 WiFi) asks for its WiFi network as a
free-text SSID in two places:

- the **setup page** (`firmware/web_setup.h`), served on the board's own open network when the setup jumper
  (pin 7) is in place at boot;
- the folded **Settings** section of the normal page (`firmware/web.h`), which switches network with a 60 s
  fallback (`net::tryNetwork`, `WIFI_TRIAL_S`).

Typing an SSID on a phone is error-prone (case, spaces, a trailing character), and a wrong one is only
discovered after the restart or after the 60 s trial. A list of the networks the board can actually see
removes the typo and tells whether the board reaches the network at all, and with what signal. It was
agreed with the user on 2026-11-19 (NOTES, "To do" 11); the board now runs 2.1.0 (phase B of
[navigation-and-push](navigation-and-push.md)), so this plan builds on that release and starts after its
pull request (#43) is merged.

The platform does not edit the board's WiFi (it never sends `wifi_ssid`) and never calls the new endpoint:
this is a firmware-only change.

## Decisions confirmed with the user

| Topic | Decision | Why |
|-------|----------|-----|
| Where (2026-11-19, confirmed 2026-12-17) | Setup page **and** the Settings section of the normal page | Both are where a network is typed today |
| Widget (2026-12-17) | A select sorted by signal, each entry with signal bars and a lock for protected networks, plus "Other network…" that shows a text field for a hidden SSID; choosing an open network hides the password field | Shows what matters to choose (signal, open or not); hidden networks still possible |
| How many (2026-12-17) | Up to **20 distinct networks** | The library keeps 10 access points, repeaters counted apart: they can collapse to a few networks and hide the user's |
| Setup-mode scan (2026-11-19) | Scan at boot **before** the setup network starts; a "Scan again" button only if the bench shows a scan works with the setup network up, otherwise restarting refreshes the list | It is not known whether the WiFi module scans well in AP mode |
| Normal-mode scan (2026-11-19) | Scan on demand while connected as a station | A station scan is a normal operation of the module |
| Bench probe of setup mode (2026-12-17) | A **test build flag** forces setup mode without the jumper (`make upload flags=-DFORCE_SETUP=1`), so Claude runs the module probe alone; the user tries the pages from a phone at the end | Setup mode otherwise needs the jumper on pin 7 and a phone on the board's network |
| Simulator (2026-12-17) | **Not included**: the platform simulator does not get the endpoint | The platform never calls it |

Decided by Claude (defaults, said to the user):

| Topic | Decision | Why |
|-------|----------|-----|
| Own scan reader | Send `AT+WIFISCAN` and read the module's UART (`Serial2`, the one `ModemClass modem` wraps) directly, line by line into a fixed 128-byte buffer; **not** `WiFi.scanNetworks()` nor `modem.write()` | `modem.write` reads the whole reply into a `std::string` that grows by doubling: with ~70 access points in range the peak exceeds the ~10 KB heap and the board aborts (in setup mode before the watchdog runs). An empty scan answers a bare `OK`, which `modem.write` waits on for its full 10 s timeout. The library keeps only the 10 strongest access points before removing duplicates. An own reader uses no heap, recognises the empty answer and dedupes first |
| Reading the reply to its end | `Serial2` is emptied before the command. The reader accepts only `+WIFISCAN: <len>|` followed by **exactly `<len>` bytes** and `OK`, or a bare `OK` right after the command (0 networks), and always reads the whole reply (parsing only what fits in the 20-slot table). A hard limit of 12 s (the module's own scan wait is 10 s) only guards against a dead module | The module stays silent until its scan ends, up to 10 s: giving up early would leave a late reply of up to ~4 KB on the 512-byte UART buffer and break the next AT command (the board drops off WiFi or cannot start its setup network). Counting bytes, not looking for an `OK` line, because an SSID can contain `\r\nOK\r\n` |
| Station mode for the scan | The **boot** scan in setup mode sends `AT+WIFIMODE=1` first; a "Scan again" with the setup network up leaves the mode alone (the module enables its station side itself) and sends `AT+WIFIMODE=2` after | After the setup page's Restart only the main chip resets, so the module may still be in AP mode; `AT+WIFIMODE=1` with the setup network up would close it under the phone's request |
| One endpoint | `GET /api/v1/networks` in both modes: no token in setup mode (as `GET /settings`), token in normal mode; other methods answer 405 | Same answer and page code in both modes |
| Answer | `{"networks": [{"ssid": "home", "rssi": -58, "secure": true}, …], "age_s": 3}`, strongest first; `age_s` is how old the list is | The page needs only name, signal and open/protected |
| Cache | Normal mode: a new scan only if the last is older than 10 s (or none); otherwise the cached list. Setup mode: only the boot scan, plus `?scan=1` if "Scan again" is built (same 10 s limit) | A scan blocks the board for seconds; repeated taps must not stack scans |
| Passwords | Both pages **always send `wifi_password`**, empty when nothing was typed (the field is hidden and empty for an open network). The firmware already does the rest: same SSID + `""` keeps the stored password, a new SSID + `""` saves an open network. The page also requires a password for a **protected network other than the current one** | Today the pages leave the password out when the field is empty and a password is stored, so a new open or hidden network would keep the old password and the join would fail |
| Version | Firmware **2.2.0** (new endpoint, existing ones unchanged) | Minor: additive API |

## Design

### Firmware

New module `scan.h/.cpp` (WiFi network list), beside `net`:

- `scan::Table`: up to 20 entries of SSID (33 bytes), RSSI and `secure`, kept sorted by RSSI; static,
  about 0.7 KB of RAM.
- `scan::line(table, const char* line)`: pure function for one reply line, `SSID | BSSID | RSSI | CHANNEL |
  SECURITY` (format of the WiFi module firmware 0.6.0, `+WIFISCAN:` prompt on the first line). It splits the
  **last four fields from the right**, so an SSID containing ` | ` is kept whole; rejects lines whose BSSID is
  not 17 characters (as the library), empty SSIDs (hidden networks) and SSIDs over 32 bytes; `secure` is false
  only for `open`; keeps one entry per SSID with the best RSSI, and the 20 strongest.
- `scan::run(now)`: for the boot scan `AT+WIFIMODE=1` first, through `modem.write()` as `readMac()` does (it
  consumes its own `OK`; so does the `AT+WIFIMODE=2` after "Scan again"); then empties `Serial2`, sends
  `AT+WIFISCAN` and reads
  through a byte source interface (the UART on the board, a string in the host tests): the `<len>|` prefix,
  then exactly `<len>` bytes split into lines in the 128-byte buffer (longer lines are skipped), then `OK`;
  a bare `OK` means 0 networks; anything else, or the 12 s guard, means a failed scan (the old list is kept).
  Stamps the time. No heap.
- `scan::get(now)`: runs a scan only if the last one is older than 10 s; clock and byte source are passed in,
  so the cache is host-testable.
- JSON written in `api.cpp` with the other answers; SSIDs escaped with `esc()` (quotes, backslash, control
  characters). 20 escaped SSIDs fit in the 7 KB answer buffer.

Wiring:

- **Setup mode** (`net::startSetupNetwork`): `scan::run()` just before `WiFi.beginAP()`. It runs inside
  `net::begin()`, before `watchdog::begin()`; that is acceptable now because the scan is time-bounded and uses
  no heap. A failed or empty scan is not an error: the page shows "Other network…" only. In setup mode a plain
  `GET /api/v1/networks` **never scans** (the setup network is up): it answers the boot list, failed or not.
- **Normal mode**: `GET /api/v1/networks` with the bearer token calls `scan::get()`, then answers. (No request
  is served during a WiFi switch trial: the board is offline then.)
- `http.cpp`: route `networks` placed **before** the setup-mode block (as `settings && get` is), GET only.
- If the probe shows a scan works with the setup network up (and the phone stays connected): in setup mode,
  `GET /api/v1/networks?scan=1` forces a new scan (same 10 s limit) without `AT+WIFIMODE=1`, followed by
  `AT+WIFIMODE=2`, and the page shows "Scan again". The probe checks that the setup network and the phone survive
  that. Otherwise there is no parameter and no button.
- `FORCE_SETUP` (test builds only, default 0): `firmware.ino` treats the setup pin as jumpered. Never set in
  `tools/build.sh` releases.

### Blocking

During a scan the main loop is blocked: the door logic keeps running from its hardware timer, the watchdog
allows 60 s, and the push already waits while a request is open. An active scan takes about 4 s (13 channels
× ~300 ms; measured in the probe), up to ~10 s in the module's worst case. A board the platform polls (any
board not pushing to it: empty, failing or other `hub_url`) is polled every 2 s with 3 s per request, and
three failures in a row (~10 s) mark it offline: a normal scan costs one or two failed polls; the worst case
can mark it offline for a moment. Scans are rare (a user opening Settings, at most one per 10 s). README and
NOTES state both numbers.

### Pages

Both pages get the same picker (inline in each page, as today):

```
Network   [ ▂▄▆█ 🔒 home            ▼ ]     ← select, strongest first
          [ ▂▄▆_    guests (open)       ]
          [ Other network…              ]
          (text field shown only for "Other network…")
Password  [ ••••••••  ] [Show]              ← hidden for an open network
          Found 3 s ago · [Scan again]
```

- The current SSID (from `GET /settings`) is preselected when it is in the list; if not (out of range,
  hidden), "Other network…" is preselected with the SSID in the text field, so saving without touching the
  picker keeps the current network and its password.
- Password rules: see Decisions. For "Other network…" the page cannot know if the network is open, so the
  field stays visible; with a new SSID an empty field means an open network (sent as `""`). The setup page's
  hint ("Leave empty to keep the saved password") and the Settings placeholder ("(unchanged)") are reworded
  per case: empty keeps the saved password for the current network, and means an open network for another.
- No list (scan failed or empty): the text field alone, as today.
- In Settings the list is loaded when the section is opened (it is folded), not on page load, so a page visit
  never costs a scan; a "Searching networks…" hint covers the seconds of the scan.
- Bars use the thresholds of `signal()` in `web.h`; SSIDs are rendered with `textContent`, never HTML.

## Scope

### Included

- `FORCE_SETUP` test flag; bench probe of the module (scan in station mode, scan right before and with the AP
  up, after a setup-page Restart, empty-scan reply, duration, effect on the link and on a phone on the AP).
- `scan` module with host tests; `GET /api/v1/networks`; boot scan in setup mode.
- The picker on the setup page and in Settings, with the password rules.
- README (API, "First setup", Settings, blocking time), NOTES (decision and probe results, To do 11 done),
  NEXT_SESSION; release 2.2.0 (the user publishes the tag after merging).

### Not included

- The endpoint in the platform simulator (the platform never calls it).
- Changing WiFi from the platform or Home Assistant.
- Channels, BSSIDs or picking one access point of a mesh.
- Updating the production board (the user does it after the release).

## Affected areas

| Area | Impact |
|------|--------|
| `devices/garage-iot-controller/firmware` | New `scan.h/.cpp`; `api.cpp` (JSON); `net.cpp` (boot scan in setup mode); `http.cpp` (route); `firmware.ino` (`FORCE_SETUP`); `web_setup.h`, `web.h` (picker); `config.h` (2.2.0) |
| `devices/garage-iot-controller/test` | `scan_test.cpp` (parser, reader, cache); `api_smoke.sh` covers the endpoint and its 401/405 |
| `devices/garage-iot-controller` docs | README, NOTES, NEXT_SESSION |
| Platform, simulator, CI | None (the existing garage CI job runs the new host tests) |

## Implementation order

1. **`FORCE_SETUP` flag and bench probe** (bench board, USB test builds, serial log): raw `AT+WIFISCAN`
   replies captured (become test fixtures), empty-scan answer, duration, `AT+WIFIMODE?` after a setup Restart, scan
   with the AP up (and `AT+WIFIMODE=2` after it), link drop and ping while scanning as a station, AT commands right
   after a scan. Results in NOTES; they settle "Scan again" and the blocking numbers.
2. **Firmware scan module and endpoint** (reader and parser host-tested; route; boot scan; 2.2.0).
3. **Pages**: setup page and Settings picker with the password rules.
4. **Docs, bench checks and release**: README/NOTES/NEXT_SESSION, `api_smoke.sh`; Settings picker on the bench
   board (switch to another network and back; platform polling during a scan); the user tries the setup page
   from a phone (a `FORCE_SETUP` build) and joins an open network once.

## Testing strategy

- **Host tests** (`test/run.sh`, in Docker): line parser against the replies captured in step 1 plus crafted
  ones (malformed lines, wrong BSSID length, empty and 32-byte SSIDs, ` | ` and `\r\nOK\r\n` inside an SSID,
  duplicates with different RSSI, more than 20 networks, `open` vs protected); the reader (bare `OK`, stale
  bytes before the command, `ERROR`, over-long line, byte count read to the end with more than 20 networks,
  guard mid-reply); the 10 s cache with a fake clock; JSON escaping.
- **Bench board, by Claude**: the probe; endpoint and its auth with `api_smoke.sh`; Settings picker switching
  network and back; board answering and door timer running during a scan; the platform dev stack polling the
  board during a scan.
- **By the user**: setup page from a phone on a `FORCE_SETUP` build (list, open network hides the password,
  "Other network…", Restart joins the chosen network); joining an open network once.
- **Production board**: nothing until the user updates it to 2.2.0.

## Risks

- **AP-mode scan unsupported or disruptive**: settled by the probe; the fallback (boot scan only) is the design.
- **Station scan drops the link**: measured in the probe; the cache keeps scans rare and the page says the
  board is searching.
- **Reading the UART beside the `modem` object**: `ModemClass` keeps no input buffer of its own and the main
  loop is single-threaded, so no modem call is pending during a scan; the reader empties the UART before and
  reads the reply to its last byte after, so the next command starts clean; checked in the probe with
  commands right after a scan. If the 12 s guard ever fires (dead module), the next command may fail once and
  the normal reconnection takes over.
- **Reply format** depends on the WiFi module firmware (0.6.0 on both boards): lines the parser does not
  understand are skipped, never fatal.

## Refutation

Refuter, first pass (2026-12-17): **REFUTED**, ten objections, all taken into the plan.

| # | Objection | Resolution |
|---|-----------|------------|
| O1 | `modem.write` reads the whole reply into a doubling `std::string`; ~70 access points exhaust the ~10 KB heap and abort the board, in setup mode before the watchdog | Own heap-free UART reader with a fixed line buffer and a deadline |
| O2 | An empty scan answers a bare `OK`, which `modem.write` waits on for 10 s | The own reader treats `OK` as 0 networks |
| O3 | An open network chosen with the password hidden keeps the old password; a new protected network with an empty field saves an empty password | Password rules in Decisions; an open-network join in the user's checks |
| O4 | After a setup Restart the module may still be in AP mode, so "right after `readMac()`" is not station mode | `AT+WIFIMODE=1` before the setup scan; probe covers setup → Restart → setup |
| O5 | The simulator's contract test would not fail, and the simulator has no setup mode | Simulator dropped (user, 2026-12-17) |
| O6 | "No scan during a trial" can never happen (no HTTP while trying) and `http.cpp` is not host-compiled | Rule dropped; cache lives in `scan.cpp` with injected clock and byte source |
| O7 | In the setup branch any non-POST answers 405 | Route placed before the setup block |
| O8 | ` | ` in an SSID is avoidable | Split from the right, BSSID length check |
| O9 | Platform polling allows 3 s and three failures mark a board offline | Polling during a scan in the bench checks, blocking time in README (the 6 s cap was replaced in the second pass, P1/P5) |
| O10 | Setup-mode checks need the jumper and a phone | `FORCE_SETUP` test flag for the probe; phone checks marked as the user's |

Second pass (2026-12-17): **REFUTED**, five objections, all taken into the plan. Confirmed sound: reading
`Serial2` beside `ModemClass` (no input buffer of its own), the 128-byte line buffer, `AT+WIFIMODE=1` before
`beginAP()`, the server side of the password rules, the route placement.

| # | Objection | Resolution |
|---|-----------|------------|
| P1 | A 6 s limit with a quiet-period drain leaves the module's late reply (it is silent until its scan ends, up to 10 s) on the 512-byte UART buffer and breaks the next AT command | Always read the reply to its end by its `<len>` prefix; 12 s guard only against a dead module |
| P2 | `AT+WIFIMODE=1` on every setup scan would close the setup network during "Scan again" | `AT+WIFIMODE=1` only for the boot scan; "Scan again" leaves the mode, then `AT+WIFIMODE=2` |
| P3 | With a stored password the pages leave out an empty `wifi_password`, so "Other network…" with a new open SSID keeps the old password | Both pages always send `wifi_password` |
| P4 | Looking for an `OK` line stops early on an SSID containing `\r\nOK\r\n`; a stale `OK` reads as 0 networks | UART emptied before the command; reply read by byte count |
| P5 | The polling claim ("never three failures") was wrong in its premise and not guaranteed | Blocking section rewritten with both numbers |

Third pass (2026-12-17): P1–P5 confirmed right (byte-count reader, 12 s guard, mode handling, always-sent
password against `json::str`, `settings::validate` and `applyFields`, blocking numbers). Two minor points,
both taken in:

| # | Objection | Resolution |
|---|-----------|------------|
| Q1 | A raw `AT+WIFIMODE=1` would leave its `OK` unread, and the reader would take it as "0 networks" | Mode commands go through `modem.write()`; then the UART is emptied; host test with a stale `OK` before the reply |
| Q2 | The setup page's "Leave empty to keep the saved password" hint becomes wrong for another network | Hint and Settings placeholder reworded per case |

Task-series refutation (2026-12-17) changed two plan points: the module's mode command is `AT+WIFIMODE`
(`_MODE` in WiFiS3's `WiFiCommands.h`), not `AT+MODE`; and in setup mode a plain `GET /networks` never scans
(otherwise a page load more than 10 s after boot would scan with the setup network up).
