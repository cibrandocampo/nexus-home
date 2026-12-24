# Garage IoT Controller v2: working notes

Last updated: 2026-12-24.

Living document with the status, decisions and open items of the rewrite.
Usage documentation (pins, API, build) is in [README.md](README.md).

## Goal

Rewrite the garage controller from scratch (Arduino UNO R4 WiFi, door + light bulb):

1. Leaner, more robust code.
2. Better web page, with action buttons.
3. An API designed so a middleware can easily expose it as a Home Assistant device.

## Current status

| What | Status |
|------|--------|
| New firmware in `firmware/` | 3.0.0 (not released yet): token on every endpoint, `/health`, real dates, see "Time and dates". 2.2.0: lists the WiFi networks it sees (`GET /api/v1/networks`, for the network pickers). Builds for `arduino:renesas_uno:unor4wifi` (48 % flash, 69 % RAM without the fixed 8 KB heap: with it and the 1 KB stack, about 98 %). 2.1.0 (state push) checked on the bench board on 2026-12-15, see "State push"; 2.2.0 on 2026-12-18, see "WiFi scan" |
| Host test of the logic (`test/run.sh`) | **Passes** |
| Garage board | In production since 2026-11-17 (`garage-3562d4`, 10.1.3.103, modem_fw 0.6.0, RSSI -77 to -83 dBm); runs 2.1.0 since 2026-12-18 (network update with `make update`; 2.0.6 from 2026-11-27). Installation checks done on 2026-11-19, see below |
| Web page | Works in the browser (reviewed 2026-11-19) |
| Commit | Branch `garage-v2`, pushed; PR to `main` |
| Old code (`src/`, Postman collection) | Deleted; recoverable from git |

## Blockers

- [x] `firmware/secrets.h` with WiFi credentials (git-ignored).
- [x] `g++` installed.
- [x] `arduino-cli:raw-usb` snap interface connected (host snap, no longer used: see below).
- [x] **Serial port permission.** `dialout` is active and `/dev/ttyACM0` is writable.
- [x] **Upload tool was 32-bit.** The snap's i386 `bossac` was replaced with Arduino's 64-bit build of
      the same version (checksum verified against the package index). The original is kept next to it
      as `bossac.i386.orig`. Superseded (2026-11-26): the toolchain now runs in Docker (`make help`),
      with its own 64-bit tools; the host snap is no longer used.
- [ ] Optional: add a passphrase to the SSH key (`ssh-keygen -p -f ~/.ssh/id_ed25519`, in a regular terminal).

## Board test results (2026-11-16)

Bench board: a new UNO R4 WiFi with nothing wired, not the one installed in the garage. Board at `10.1.3.114` (DHCP), id `garage-33ad84`, hostname `igarage` (does not resolve on the LAN).

- [x] Upload works; the board joins WiFi and serves the API and the page.
- [x] `test/api_smoke.sh` with `LIGHT=1`: info, state, 404, cross-origin 403, timed light.
- [x] 401 without token, 400 `invalid_duration`, light on/off/toggle, light timer expiry.
- [x] Serial log lines for state changes.
- [x] Fixed after the test: `light/on?duration=0` and `light/off` answered `ok` and bumped `rev` when
      nothing changed. They now answer `noop`. Host test extended. Uploaded and checked on the board.
- [x] Added after the test: event log (`/api/v1/log` and web page). Host test passes. Uploaded and checked on the board.
- [x] Changed after the test: button and door sensor are active low (see "Button and door sensor inputs").
      Uploaded; the board reads both as idle with the pins open. **Not tried with jumpers yet.**
- [x] Bench tests with jumpers (2026-11-17, user + log): open, open with sensor never released (`no_movement`),
      close, failed close (40 s, alert, cleared by the sensor), stop while moving, door moved without the board,
      auto light at night, light timer, busy (409 on close and stop right after open), reset reason `pin`,
      button held at boot (no pulse). All as expected.
- [ ] One event per touch: once 4 presses in 1-2 s were logged (old firmware, 344-345 s); not clarified whether it
      was one touch (bounce: raise DEBOUNCE_BUTTON_MS to 50-80) or several. Retest with the real button.
- [ ] LED matrix, WiFi loss: not tested yet.
- Bench board WiFi is weak (-80 to -89 dBm): frequent 1-6 s HTTP stalls during the tests, unrelated to presses.
- [x] Web page in a browser: works (user, firmware without the event log).
- [x] Web page review (2026-11-17): the activity list was rebuilt every second and jumped back to
      the top when scrolled; now built once per new log and only the times refresh. Older events show
      clock time instead of "25 h 0 min ago". Dark scrollbar and controls (`color-scheme`). Uploaded and checked.
      Buttons start disabled until the first state arrives. Scroll and time format checked in Chrome on the board.
- Bench board RSSI was -84 dBm on 2026-11-17 (weak); check the signal at the garage before installing.
- [x] Modem firmware version: 0.6.0 (bench board), read from `/info`.
- Seen with the old active-high inputs: with pins 9 and 11 floating the board missed and doubled button
  presses and saw phantom sensor changes. This is what led to the active-low change.
- Pin 12 still floats on the bare board: tie it to GND or 5V while testing.

## Garage installation (2026-11-17 to 2026-11-19)

Wiring changed to active low (4.7 kΩ from each input to 5V, contacts to GND), measured, v2 uploaded over USB,
then 2.0.1 to 2.0.4 over the network (`tools/update.sh`). Light sensor AO wired to A0 on 2026-11-19.
Checks on the real door (the user and Claude through the API, 2026-11-19):

| Check | Result |
|-------|--------|
| Push button | opens; logged as button |
| Remote control | same as the button: both close the same contact |
| Open and close from the web / API | work with the token; open 20 s, close confirmed by the sensor in 17 s |
| Pulse while moving | stops the door; the next pulse goes the other way (see "Assumptions") |
| Auto light at night | on when the door opens |
| Closed sensor at opening start | bounces for under 1 s: ignored for 3 s since 2.0.2 (`DOOR_SETTLE_MS`) |
| Light sensor DO (potentiometer) | badly set: "night" at midday, "day" at 982 at night. Replaced by AO + threshold in 2.0.3 |
| Light level, 2026-11-19 evening | ~700 at dusk (user: "dark, the light is welcome"), ~980 at night with the door open, ~850 with it closed |
| Light level, 2026-12-19 (door closed, light off) | 1023 at night, ~900 at 11 h, 550-720 from 12 to 15 h, 826 at 16 h, 930-950 at 17-18 h; the user set the night level to **950** on 2026-12-21 |

**Going back to the old firmware** (branch `main`, `devices/garage-iot-controller/src/`): it expects the old
wiring (contacts to 5V, 4.7 kΩ to GND, 10 kΩ in series on the sensor wire), and the real WiFi credentials in
`src/wifi_manager.h` (not committed). Upload over USB with `arduino-cli compile/upload` on that folder. If only
the firmware misbehaves, stay on v2 and fix it: the wiring is already the new one.

## Decisions

### Architecture

- **Logic runs in a 100 Hz timer interrupt** (`garage.cpp`): debounced inputs, relays, door state
  machine and light timer. Reason: `WiFi.begin()` blocks the main loop for up to 10 s; this way the
  button and the relay pulse do not depend on the network.
- The main loop only handles network, HTTP, display and logging.
- If no hardware timer is free, the logic falls back to the main loop (works, without that immunity).
- Own non-blocking HTTP server with fixed buffers (no `String`). Small answers go out in a single modem write.
- WiFi status is polled every 2 s and cached; reconnection uses a growing back-off (5 s to 60 s).

### Door

- Four states: `closed`, `opening`, `open`, `closing` (the same as Home Assistant).
- **Opening:** 20 s, then the sensor is checked: not active → `open`; still active → `closed`.
- **Closing:** the door is only `closed` when the sensor says so. If it has not after 40 s → `open` + close failed.
- The remote control receiver is wired to the button input (pin 9): the board cannot tell them apart and both
  report `button`. Movements the board did not start are detected through the sensor (`last_source: sensor`); the board cannot
  know their cause, so the log only says "detected by the closed sensor".
- **Close failed** (2026-11-17): closing waits up to `DOOR_CLOSE_TIMEOUT_MS` (40 s) for the sensor; otherwise
  `open` + `door.close_failed` (API, web alert, `close_failed` event, HA `problem` binary sensor). Cleared by
  the sensor closing or a new pulse. Measured by the user: 16 s up, 19 s down, 30 s when the opener
  recalibrates after an incident. Tested on the bench board with the sensor open.
  Trade-off: `door/open` answers 409 for up to 40 s while closing. Closes with the remote are watched too (same input as the button).
- A pulse while the door is moving is treated as a stop.
- At least 1.2 s between pulses.

### Button and door sensor inputs

- **Active low with the internal pull-up** (changed on 2026-11-16): the button connects pin 9 to GND and
  the door sensor connects pin 11 to GND while the door is closed.
  Reason: wired to 5V without a pull-down, the pin floated between presses and the bench board missed or
  doubled presses. Active low needs no extra part and a loose wire is the safe case.
- In the real installation this means moving the second wire of each contact from 5V to GND at the board.
  The doorbell push buttons themselves do not change.
- **The real installation has pull-down resistors on pins 9 and 11 (4.7 kΩ, per the user). They must come
  out**, or be moved to 5V as external pull-ups: left to GND they hold the pins low (pressed / closed).
- With this wiring no 5V leaves the board on the sensor cable, which also removes the old "pin 11 resets
  the board" issue (the 10 kΩ series resistor is no longer needed).
- `BUTTON_ACTIVE_LOW` / `DOOR_SENSOR_ACTIVE_LOW` = false restore the old wiring.

### LED matrix (debug panel)

- Purpose: debugging, not informing the user. The door and the light are visible on site; full
  information is on the web page and the API.
- Top, inputs: a letter appears while the input is active. `N` night, `C` door sensor closed, `B` button.
- Bottom, outputs: a bar lights while active. Light relay, door relay, WiFi (blinks while disconnected).
- Rejected: icons (sun, moon, bulb...). Not readable at 12x8.
- Button presses and relay pulses stay visible for at least 0.7 s.
- Full IP after connecting (octet by octet) and last octet every 30 s (`DISPLAY_IP_EVERY_S`).

### Watchdog

- The hardware watchdog (5 s, max ~5.6 s) cannot be fed from the main loop: `WiFi.begin()` blocks up to 10 s.
- It is fed from the 100 Hz timer interrupt, only while the main loop has sent a heartbeat in the last 60 s.
  Interrupt stuck → reset within 5 s. Main loop stuck → reset after ~60 s. One mechanism covers both.
- Not started when the logic runs from the main loop (no hardware timer): it would reset during `WiFi.begin()`.
- Reset cause read from `RSTSR0/1` at boot and cleared, exposed as `reset_reason` in `/info` and on the web page;
  `watchdog_reset` event logged. The bootloader does not clear the flags (checked on the board).
- Bench test 2026-11-17 with `WATCHDOG_SELFTEST`: loop hang → reset ~60 s later; interrupts off → reset ~5 s later;
  `reset_reason: watchdog` and the event in the log in both cases. Normal build stable past 60 s.

### Light

- Turns on for 120 s when the door starts opening at night, whatever opened it.
- From web/API: with a duration or without a timer (`duration=0`).
- A light switched on manually without a timer is not shortened by the automatic one.

### API (`/api/v1`)

- One resource per entity: `/door/{open,close,stop,toggle}`, `/light/{on,off,toggle}`, `/state`, `/info`, `/log`.
- Idempotent commands: asking for the current state returns 200 with `"result":"noop"`, for the door
  and for the light. `light/on` with a duration always restarts the timer, so it answers `ok`.
- Every command returns the complete new state.
- 409 `door_busy` when the opposite movement is in progress or a pulse was sent too recently.
- `/info` describes the device and its entities (cover, light, binary_sensor, sensor) for the middleware,
  and reports the WiFi module firmware (`modem_fw`).
- `rev` in the state: counter that increases on every change.
- The old endpoints (`/status`, `/set`) are gone.

### State push (2.1.0)

- The push runs in the main loop, only between web requests (`http::busy()`): an attempt blocks the loop
  for about 1 s at worst, and a request half read would otherwise hit its own 1.5 s timeout.
- One static `WiFiClient`, `setConnectionTimeout(800)` and `modem.timeout(1300)` around `connect()` only
  (the module's `ERROR` is not recognised by WiFiS3 1.6.0: see "OTA: network updates"), the whole request
  in one buffer and one `write()`, `stop()` on every path. 1 KB of RAM for the request (64 % in all).
- The state is built when it is sent, so changes during a back-off or an attempt are folded into one push;
  a failure is retried with the current state even when `rev` did not move, until one push succeeds.
- A new target (`hub_url` or token) resets the back-off and is pushed to at once: the platform that just
  provisioned or took over the board gets its state without waiting up to 60 s.
- Off in setup mode explicitly: `net::connected()` is true there too (the board's own network).
- No check for "a firmware update running": the update runs inside one `http::loop()` call (download,
  answer, reflash), so the push loop never runs during one.
- Bench board (2026-12-15, evidence in `docs/tasks/evidence/T031/bench/`): 2.0.6 over USB, then `make update`
  to 2.1.0: same settings, `hub_url` empty, push `off`. With `hub_url` at a listener on the LAN, 10 light
  commands each reached it 0.22-0.60 s after the command. Then 4 min each with the listener stopped
  (refused), `hub_url` at an address that does not answer (connect timeout) and a listener answering after
  5 s: 447 `GET /state` and 45 page loads, all 200 (state p95 0.77 s, max 2.3 s; push off: p95 0.82 s,
  max 1.1 s; the 21 KB page 2.0-3.4 s, one 5.7 s, push off 2.0-3.6 s), `push.fails` up to 8, no reset in
  12 min (uptime 856 s). Then a `make update` (2.1.0 → 2.1.0) after those 21 failed pushes worked: no
  socket left behind.
- With the platform (2026-12-15/16, T037, dev stack with `DEV_DEVICE_BASE_URL` at this computer, evidence in
  `docs/tasks/evidence/T037/bench/`): installed from the platform's firmware page (2.1.0 → 2.1.0, 32 s,
  settings kept); provisioned by itself (`hub_url` written, push `ok`, target `own`), read every 60 s; a light
  command reaches the platform 0.1-0.45 s after the board answers it (3 of about 30 first attempts failed
  and arrived with the 5 s retry, 5.4 s at most: cause not found, not reproduced with a packet capture);
  backend stopped 5 min: page and `/state` all 200, `fails` up to 8, no reset, `ok` again 31 s after the
  backend came back; a second platform saw it `elsewhere`, polled it every 2.2 s, took it over, and the
  first one saw `elsewhere` at its next heartbeat; when the second one went away the first took it back
  by itself once `fails` reached 5 (77 s). Not checked on the bench: offline after a power cut.
- A push that times out at the board can still reach the platform (the slow listener logged 8 of them):
  the board counts a failure and retries with the current state, the same `rev` or a newer one, which
  the platform's `rev` rule takes as a repeat or a change.

### Time and dates (3.0.0)

Plan: `docs/plans/board-time.md`. Why: on 2026-12-23 the production board stopped updating in the platform after the server's nightly
outage. The board's uptime runs about 0.11 % slow, the platform compared it with its own clock, and took a board 25-60 s behind for
an old answer, for good.

- **The board stamps, its clients say the time.** An event read hours later keeps the date it happened. No NTP: the board asks nobody;
  any request with the token may bring `Nexus-Time` (the platform always, the board's own page with the browser's time).
- **No source, no date**: `null`, never a made-up one. What happened before the first time is dated backwards from the uptime.
- **Ahead at once, behind only when two agree** (`clock.cpp`): a request can arrive late, never early.
- **`boot_id` and `seq`**: a random number per start and a counter per event. Clients order and tell repeated events apart with them, not
  with clocks. The page shows only how long ago things happened, from the uptime.
- **Every endpoint needs the token, `/health` apart** (user decision): so any time that arrives is from someone trusted.
- **Bench board (2026-12-24, T064**, evidence in `docs/tasks/evidence/T064/bench/`), with the platform in the dev stack:
  - 2.2.0 → 3.0.0 from the platform in 32 s, settings kept; `make update` 3.0.0 → 3.0.0 too; `make smoke` as expected.
  - Three restarts: three `boot_id`, each event once in the platform, with the board's dates. The counter build gives consecutive ids.
  - Platform stopped 30 min with commands meanwhile: on return the state was right at once, and the 10 events had their real times (0.7 s apart at most).
  - Restarted with nobody telling the time: `null` everywhere. One header 5 s late changes nothing, two do, a right one restores it.
  - Load: 5 min of commands, reads and pages through the platform, 312 requests with one connection reset by the board, cause not found; none
    in the 160 of a repeat nor in the 684 of T065. No restart, no 5xx; 40 full logs of 40 read whole.
  - A scan takes 7.4 s here in 2.2.0 and in 3.0.0 alike (6.7 s on 2026-12-18): it depends on the networks around.
  - Not checked, it needs hands on the board: a power cut, and `/health` in setup mode.
- **RAM**: 4 bytes more per log entry (16 in all, 1 KB for the log). `/log` is written in parts instead of being built whole.

### WiFi scan (probe, 2026-12-18)

Bench board, `test/bench/scan_probe/scan_probe.ino` (T038, raw log in `docs/tasks/evidence/T038/probe.log`),
module firmware **0.6.0**, scans **not connected** to any network (connected-station numbers: T039).

- **Reply format confirmed**: `+WIFISCAN: <len>|` + exactly `<len>` bytes of `SSID | BSSID | RSSI | CHANNEL |
  SECURITY\r\n` lines + `OK\r\n`, in the module's order (strongest first). Security strings seen: `WPA2`, `WPA3`,
  `WPA+WPA2`. Anonymised replies: `test/fixtures/wifiscan_station.txt`, `wifiscan_ap.txt`.
- In range: 5 distinct networks as 9-12 access points (a mesh repeats the same 3 SSIDs on 3 channels), replies of
  457-606 bytes. Not stable between scans: one access point of -92 dBm comes and goes.
- **Duration**: 6257-6266 ms per station scan (9 scans), 6681-6691 ms with the access point up (4 scans, one in QA). The
  module says nothing until the scan ends. The 12 s guard stands (the module's own wait is 10 s).
- Empty (`OK\r\n`) or failed (`+WIFISCAN: 0|OK\r\n`) replies: not seen (there are always networks here); they
  come from the bridge's `cmds_wifi_station.h` (`arduino/uno-r4-wifi-usb-bridge`) and stay host-tested only.
- **Mode across a reset of the main chip** (`NVIC_SystemReset()` with the access point up, and the upload's reset):
  the module keeps its mode, `AT+WIFIMODE?` = 2 before `modem.begin()`; `modem.begin()` (`AT+SOFTRESETWIFI`, sent
  by the first library call) turns it into **3** (AP + station). After a station firmware it stays 1. A power cut
  was not tried (the upload's reset only). So after the setup page's Restart the module is not in station mode:
  the boot scan's `AT+WIFIMODE=1` is needed (`readMac()` only sets it when the MAC reads as zeros).
- **Scan with the access point up works**: `WiFi.beginAP()` → 7 (listening), the module reports mode 3, the scan
  returns the full list; `AT+WIFIMODE=2` after it answers `OK`, mode 2, and `AT+GETSOFTAPSSID?` still names the
  access point. `WiFi.status()` reads 255 in mode 2 (the bridge reports the station side): the firmware never
  reads it in setup mode (255 is also `WL_NO_MODULE`, which `net::begin()` checks: only at boot, never after a
  "Scan again").
- After a reset with the setup network up, the module still reports it listening (status 7, mode 3 after
  `modem.begin()`). This happens today too (2.1.0), after every setup page Restart: **to check in T041** that a
  board restarting in station mode does not leave the open setup network up.
- `WiFi.firmwareVersion()` and `WiFi.status()` right after the scans: fine (no stale bytes).
- **Decisions for T039**: "Scan again" in setup mode: **yes** (`?scan=1`, then `AT+WIFIMODE=2`); a phone staying
  connected through it is T041's check. Reader guard: 12 s, confirmed.
- **Connected station (2.2.0, T039)**: `[scan] … in 6683-6701 ms` (6 scans; the same before the fix below), the request answered in 6.8 s;
  cached answers in 0.1-0.2 s. Ping every 0.2 s during three scans: about 2.6 s lost per scan, the rest late (up
  to 4 s); `/state` right after each scan answered in 0.1 s; a 30 s light timer kept counting through them.
- **After a scan the module reports `WL_SCAN_COMPLETED` (2), not `WL_CONNECTED`**, until the next connection
  event, while the link stays up (the bridge's ESP32 core sets that status when a scan ends). The first 2.2.0
  build took it for a lost connection after every scan: `[net] connection lost`, a reconnection of about 3 s,
  push off meanwhile. `net.cpp` now keeps an existing connection on status 2 (never makes one from it) and logs
  the status number on a real loss; 6 scans after the fix: no `connection lost`.
- `.noinit` RAM is not kept across `NVIC_SystemReset()` on this board (the bootloader overwrites it): the
  probe keeps its boot marker in the VBATT backup registers (`R_SYSTEM->VBTBKR`).
- **Pickers (T040)**: one script for both pages, `web_picker.h` (`PICKER_JS`), one raw literal per line (the
  ARM compiler rejects a raw string spanning lines inside a `#define`; the host g++ accepts it). Page sizes:
  `SETUP_PAGE` 5582 → 9266 bytes, `WEB_PAGE` 21003 → 24934 bytes; flash 45 → 48 % (RAM unchanged, 69 % without the 8 KB heap). Signal
  as text glyphs in the option (`▂▃▅▇`, `▁` for a missing bar): an `<option>` holds text only, and `█` renders as
  a white square.

### Event log

- Ring buffer with the last 64 events in RAM (`LOG_SIZE`), served by `GET /api/v1/log` and shown on the
  web page as "Recent activity". Lost on reset: accepted, persistence was not worth the complexity.
- Bounded by count, not by time: on a quiet day it covers much more than one hour; with floating
  inputs on the bench it fills in minutes.
- Timestamps are uptime seconds, plus a date once a client has told the board the time (3.0.0, `clock.cpp`).
- The tick counter is 64-bit, so uptime, door "since" and log ages do not wrap after 497 days
  (covered by the host test). All `millis()` uses in the main loop are differences, safe across its 49-day wrap.
- Since 3.0.0 each entry has a number and a date (16 bytes each, 1 KB in all) and the answer is sent in parts, without a copy of the log.

### RAM

32 KB: static data, then the core's fixed 8 KB heap, a free gap, and the core's 1 KB main stack at the top. `tools/build.sh` prints
the gap in every build and fails under 2 KB.

- 3.0.0 has 5960 bytes free (840 before the last task of the plan, 576 in 2.2.0). `/networks` is sent in parts, as `/log` is, so
  `http.cpp`'s `body` went from 7168 to 2048 bytes. Its widest answers are `/info` (889) and the state and settings (about 640): host tests hold it.
- **The main stack needs more than its 1 KB**: 1700 bytes at start-up (WiFi) and 2232 at most when saving the settings, measured on the bench
  board on 2026-12-24 by painting the RAM under it (5 min of load, network scans and pushes included). It grows into the gap, which is why the gap
  matters beyond the next feature. In 2.2.0 it reached the top of the heap, which the board never fills (4.6 of its 8 KB), so nothing broke.
- So: no large local buffers, and no copies of `settings::Data` (about 300 bytes each) without need.

### Security

- Token from the stored settings required on every request except `GET /health`.
- POSTs whose `Origin` differs from `Host` are rejected (another web site open in a LAN browser cannot open the door).
- Every request needs the token, reads included, except `GET /health` (user decision 2026-12-24, 3.0.0). Everything is plain HTTP.

### Language

- Everything in the repository is in English: code, comments, web page, documentation and these notes.

## Assumptions to confirm

- [x] **Door movement time:** 20 s, confirmed.
- [x] **A pulse while moving stops the door** (confirmed by the user and on the real door, 2026-11-19). The next
      pulse goes the other way: stopped while closing, it opens. Before 2.0.4 the board showed "closing" and
      raised a false close_failed after 40 s. 2.0.4 remembers the direction (see README, "Stopped part way").
      2.0.5 reports it (`door.stopped`) so the web page offers Open, and `/door/open` no longer ignores a door
      stopped while closing. 2.0.6: `/door/stop` inside the pulse gap (right after a pulse, e.g. the first
      pulse of a reversal) is sent when the gap ends instead of answering 409, so a stop always stops.
- [ ] **Default light duration through the API:** 120 s. For Home Assistant, no timer may be better.
- [x] Input wiring in the real installation (per the user, from memory, "I think 4.7 kΩ"): pull-downs to
      GND on pins 9 and 11; pin 12 is the usual LDR circuit and stays active high. The old documentation
      (README at commit `1570509`) only mentions a 10 kΩ series resistor on the door sensor's 5V line,
      "to prevent board resets". The user is going to photograph the installation.
- [x] The board on the USB cable is a bench board with nothing wired: door commands can be tested freely.
- [x] Modem firmware version of the board installed in the garage: 0.6.0 (network updates need 0.5.0+).

## Interrupt analysis (checked against core 1.6.0 sources)

- `WiFi.begin()` blocks up to 10 s on the main thread with interrupts enabled: confirmed.
- Priorities: timer 8, modem UART 12. The 100 Hz routine delays the UART by microseconds; the modem never delays the logic.
- Shared state is only touched from the interrupt or with interrupts disabled. No races found.
- The LED matrix uses a different timer.
- ~~Gap: no watchdog.~~ Closed on 2026-11-17, see "Watchdog" under Decisions.

## To do, in order

1. [x] Clear the blockers above.
2. [x] Run `test/run.sh`.
3. [x] Upload to the bench board and test web and API (`test/api_smoke.sh`).
4. [ ] Finish the bench tests with jumpers: button, door sensor, door commands, LED matrix, WiFi loss
      (list in NEXT_SESSION.md).
5. [x] Rewire the real installation for the active-low inputs and confirm the assumptions (2026-11-19, see
      "Garage installation").
6. [x] **Watchdog** (2026-11-17): see "Watchdog" under Decisions. Tested on the bench board.
7. [x] **Stored settings, WiFi setup mode and restart button** (2026-11-17): see README, "First setup" and "Stored settings".
   One binary for every door, with no secrets in it. Checked on the bench board: setup page from a phone, restart
   from the web, settings kept after a firmware upload over USB, 401/403 on settings and restart without token.
   WiFi change with a wrong password: back on the old network after ~70 s, `wifi_change_failed` logged (2026-11-17).
   Fixed after that test: an unchanged save was logged as `settings_changed` (bytes after a string's end compared).
   **Still to check:** how long a flash save blocks (door timer jitter).
8. [x] **OTA** (2026-11-17): `tools/update.sh` from a computer in the LAN, see "OTA: network updates" below.
8b. [ ] **Update server**: small Docker container on the user's server (LAN, plain HTTP) serving the .ota files;
    later the Home Assistant gateway.
9. [x] Commit on the branch `garage-v2` (2026-11-17), pushed and PR opened (2026-11-19).
10. [ ] Home Assistant middleware.
11. [x] **WiFi network picker** (agreed 2026-11-19, built 2026-12-18 in 2.2.0, `docs/plans/wifi-network-picker.md`):
    `GET /api/v1/networks` and a picker on the setup page and in Settings. Probe, scan numbers and decisions in
    "WiFi scan (probe, 2026-12-18)". Bench checks (T041, 2026-12-18):
    - Network switch from the Settings picker: to the mesh's second WPA2 network, `wifi_changed`, same address;
      back to the home network: `wifi_changed`. Two tries back with a wrong password each ended in
      `wifi_change_failed` and the board went back to the stored network by itself after 60 s.
    - Platform polling during scans (dev stack polling every 2 s, push off: `device_base_url_not_ipv4`): in each
      of three scans the state grew 7.1-8.5 s old (two or three polls missed); never offline; between scans the
      state was 1.3 s old on average.
    - Phone checks with the user (2026-12-19, `FORCE_SETUP` build on the bench board): the setup page lists the
      networks with bars and locks, the home network preselected; "Other network…" shows the name field; **"Scan
      again" refreshes the list and the phone stays connected** (`SCAN_AGAIN` stays 1). Save with the password
      empty, then Restart; back on the release build the board rejoined the home network with the same name,
      timings, night level and token. **The open setup network was gone** from the phone's list once the board ran
      in normal mode (QA, T038).
    - Not checked: joining an open network (the user will not put a door controller on an open network, and chose
      to keep open networks selectable rather than block them), and a real WiFi drop right after a scan (the user
      chose to skip it: it needs the router off).

## OTA: network updates

**Done on 2026-11-17** (usage in README, "Firmware update over the network").

Decisions (with the user):
- One device for now: no permanent update infrastructure. `tools/update.sh` on a computer in the LAN builds,
  serves the file for a moment and asks the board to install it. Goal: no PC cable to update.
- Next feature: a small Docker container on the user's server, in the same LAN, serving the files over plain
  HTTP (no HTTPS: LAN only, the binary holds no secrets, the board only downloads on a token-authenticated
  request). That container will later become the gateway to Home Assistant.
- Rejected: GitHub releases served directly (redirects, which the module does not follow; certificates that
  change); a public server with HTTPS (not needed for one device in the LAN).

How it works: `POST /api/v1/firmware {"url"}` → HEAD check of the URL with a plain connection → module download
(`OTAUpdate::startDownload` + `downloadProgress`, needs module firmware 0.5.0+) → `verify()` (magic + CRC of the
.ota) → answer `flashing` → `update(path)`: the module resets the RA4M1 into its bootloader and flashes it.

`.ota` format (from Arduino's bin2ota.py and the module's decoder, read on 2026-11-17): uint32 LE length (bytes
from offset 8), uint32 LE CRC-32 (zlib) of those bytes, magic 0x23411002, 8-byte version `00..00 40`, LZSS
payload (EI=11, EJ=4, ring 2048 bytes starting at 2032, MSB-first, flag 1 = literal). The module always decodes
LZSS (the compression flag is ignored). `tools/make_ota.py` writes it in pure Python and checks it by decoding.

Bench results (2026-11-17, module firmware 0.6.0):
- Four network updates OK (2.0.0 → 2.0.1-test → 2.0.0 → 2.0.1-test → 2.0.2-test → 2.0.0): download of ~81 KB in
  about 3.5 s, back online with the new version about 20 s later, settings kept, `reset_reason: pin`.
- Pin 3 (door relay) with a multimeter: 0 V at power-on, 0.2 V while the board is reflashed and restarts, no
  pulse. Recommendation in README: 10 kΩ from pins 2 and 3 to GND in the installation.
- **Module bug 1 — its file write command (`AT+FS`):** after any error while saving a chunk it returns without
  resuming its command parser and stops listening to the board until a power cycle (its source: `+FS` handler
  in cmds_esp_generic.h skips `srv.continue_read()` on errors; also `uint8_t` size, max 255 bytes per write).
  Hit twice on the first chunk. That killed the first design (upload the file from the web page). Not used.
- **Module bug 2 — its download of a URL that does not answer** hangs the module (network, web and the USB serial,
  which goes through the module) for several minutes at least. Seen once with a closed port. Mitigation: the
  board checks the URL with a HEAD request first (`server_unreachable` in 10 s, about 4 s since 2.0.7; `file_not_found` at once);
  tested with a closed port, a missing host and a missing file: the board kept answering in all three.
- **Seen once in ten updates, cause unknown (2026-12-24, 3.0.0)**: the first update, ordered right after flashing the
  bench board over USB and registering it with the platform, ended as `wrong_version`: the board made its HEAD request
  (200), never the GET, and restarted on its old version about 8 s later (`reset_reason: pin`). It kept working. The nine
  that followed were `ok` in 31–33 s, four of them right after registering, one of those also right after a USB flash.
  Ordering the update again is the remedy.
- **Library bug — a failed connect always takes 10 s** (WiFiS3 1.6.0, still on the core's main branch):
  `Modem.cpp` defines `RESULT_ERROR` as `"OK\r\n"`, so the board never recognises the module's `ERROR`
  answer and waits for the whole modem timeout (`MODEM_TIMEOUT`, 10 s), whatever
  `setConnectionTimeout()` asked the module for. Measured on the bench (2026-12-15, serial log): 10.0 s
  per unreachable URL with 2.0.6, for a missing host and for a port that does not answer. Workaround
  (2.0.7, `fwupdate.cpp`): connection timeout 3 s and `modem.timeout(3.5 s)` only around `connect()`,
  then back to `MODEM_TIMEOUT`; the late `ERROR` is read and dropped during the wait. Bench: about 3.8 s
  per failure, then a missing file (0.2 s) and a real update (2.0.7 → 2.0.7) worked. Anything new that
  connects out (the state push) needs the same.
- A failed `connect()` keeps its module socket until `stop()`; 2.0.7 stops on every path. The leak it
  was expected to cause did not show on the bench: 2.0.6 took 34 failed connects and kept answering.
  While a connect blocks the loop, some requests to the board fail at once (connection closed), seen
  with the platform polling every 2 s; they succeed again right after.
- On this board the USB serial port goes through the WiFi module: when the module hangs, the serial port is
  silent too. Reading the serial port: `stty -F /dev/ttyACM0 115200 raw -echo; cat /dev/ttyACM0`
  (`arduino-cli monitor` gave no output when not run in a terminal).

Open:
- [ ] Does the module come back by itself after bug 2, and after how long? (Power cycle was used.)
- [x] Module firmware of the board in the garage: 0.6.0, network updates work (2.0.1 to 2.0.3, 2026-11-19).
- [ ] No rollback: a firmware that boots without network needs USB. Always try a build on the bench board first.

## Parked ideas

- Real-time notifications to the middleware (SSE or webhook) instead of polling.
- mDNS (`garage.local`) for discovery.
- MQTT with Home Assistant auto-discovery as an alternative to the middleware.
