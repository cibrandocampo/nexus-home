# Garage IoT Controller

Firmware for an Arduino UNO R4 WiFi that drives a garage door opener and a light.
It serves a web page with action buttons and a small REST API designed to map
one-to-one onto Home Assistant entities.

## Hardware

| Pin | Mode | Function |
|-----|------|----------|
| 2 | OUTPUT | Light relay (HIGH = on) |
| 3 | OUTPUT | Door opener relay (400 ms HIGH pulse) |
| 7 | INPUT_PULLUP | Setup jumper: tied to GND at boot = setup mode (see "First setup") |
| 9 | INPUT_PULLUP | Push button, wired between the pin and GND (LOW = pressed) |
| 11 | INPUT_PULLUP | Door sensor, contact between the pin and GND (LOW = closed) |
| A0 | analog | Light sensor level (AO of the LDR module, 0-1023, higher = darker) |
| LED_BUILTIN | OUTPUT | On while the door is not closed |

### Wiring

```
                         5V
                          |
                    [4.7k - 10k]   optional external pull-up, recommended for long cables
                          |
 pin 9  ------------------+------ push button ------ GND     pressed = LOW
 pin 11 ------------------+------ door contact ----- GND     door closed = LOW
        (one resistor per pin)

 A0     <----- AO of the LDR module (module powered from 5V and GND)     higher = darker
 pin 2  -----> light relay                                   on = HIGH
 pin 3  -----> door opener relay                             400 ms HIGH pulse
 pin 2, pin 3 ---[10k]--- GND                                recommended, see below
```

- **Button and door sensor (pins 9 and 11)** are plain contacts to GND. The internal pull-up keeps the
  pin at 5V, so a loose or broken wire reads "not pressed" and "door not closed", and no 5V leaves the
  board on those cables.
- The internal pull-up is weak (tens of kΩ). For long cable runs add an external one, 4.7 kΩ to 10 kΩ
  from the pin to 5V.
- **Never leave a pull-down resistor on pins 9 or 11.** Against the pull-up it holds the pin low, which
  reads as pressed / closed all the time.
- **Relay outputs (pins 2 and 3):** while the board restarts or is reflashed, these pins are not driven.
  On the bench pin 3 read 0 V at power-on and rose to 0.2 V during a network update (no pulse), far below
  what a relay input needs. In the installation, with long cables near the motor, add a **10 kΩ resistor from
  each relay pin to GND** so a floating pin cannot pick up noise, unless the relay module already has one.
- **Light sensor (A0)** is the analog output (AO) of a standard LDR module. Night is decided by the board
  from the level and a threshold set on the web page, so the module's potentiometer and its digital output
  (DO) are not used since 2.0.3. With A0 left open the reading floats (around 200 on the bench board).

Coming from the previous wiring (contacts to 5V with pull-downs to GND): move the second wire of each
contact from 5V to GND, and move the pull-down resistors to 5V or remove them. To keep the previous
wiring instead, set `BUTTON_ACTIVE_LOW` and `DOOR_SENSOR_ACTIVE_LOW` to `false` in `config.h`.

### Bench testing on a bare board

| Pin | Idle | Active |
|-----|------|--------|
| 9 | leave open | touch to GND = button pressed |
| 11 | leave open = door not closed | jumper to GND = door closed |
| A0 | jumper to GND = 0, bright (it floats if left open) | jumper to 5V = 1023, dark |

Pins 2 and 3 are outputs: measure them (multimeter, or an LED with a resistor to GND), never tie them
to 5V or GND.

## Behaviour

**Door.** The opener is a single-button type: every relay pulse starts, stops or
reverses it. The only feedback is the "closed" sensor, so the firmware tracks four states:

| State | Entered when | Left when |
|-------|--------------|-----------|
| `closed` | sensor reads closed | a pulse is sent, or the sensor releases without a pulse from the board |
| `opening` | pulse while closed, or sensor released | after `DOOR_TRAVEL_MS`: sensor not closed → `open`, sensor closed → `closed` |
| `open` | opening finished, or a pulse stopped the door | a pulse is sent → `closing` (or `opening` if the door was stopped while closing); sensor closes → `closed` |
| `closing` | pulse while open | sensor closes → `closed`; sensor still not closed after `DOOR_CLOSE_TIMEOUT_MS` → `open` and close failed |

**Stopped part way.** A pulse stops a moving door, and the opener goes the other way on the next pulse
(checked on the real door on 2026-11-19): stopped while opening, it closes; stopped while closing, it opens.
The board remembers the direction (`door.stopped` in the state), so the button, the remote and `/door/toggle`
are always shown right, and both `/door/open` and `/door/close` work. When
`/door/close` is asked for a door stopped while closing (or `/door/open` for one stopped while opening), one
pulse would move it the wrong way, so the board sends three, as a person would: the door goes the wrong way
for about a second, stops, then goes where it was asked (`DOOR_PULSE_GAP_MS` apart). A press of the button
or `/door/stop` cancels the pulses still to send (a stop sent during the first pulse waits for the gap,
then stops the door, so it never keeps going the wrong way); other commands answer 409 `door_busy` meanwhile.

The door is only reported `closed` when the sensor says so. `DOOR_TRAVEL_MS` (opening) is 20 s and
`DOOR_CLOSE_TIMEOUT_MS` is 40 s (measured: 16 s up, 19 s down, up to 30 s when the opener recalibrates
after an incident).

**Close failed.** When a close sent by the board (button, web or API) is not confirmed by the sensor within
`DOOR_CLOSE_TIMEOUT_MS`, the door goes to `open`, `door.close_failed` becomes `true`, a `close_failed`
event is logged and the web page shows a red alert. It clears when the sensor reports closed or on the next
pulse. Stopping a close on purpose is not a failure. The remote control is wired to the button input, so
its closes are watched too. Only a door moved without the board (by hand) cannot be watched.
Pulses are at least `DOOR_PULSE_GAP_MS` (1.2 s) apart.

**Light.** Turns on for the light time (setting, 120 s by default) when the door starts opening at night,
whatever opened it. It can also be switched from the web or the API, with a timer or without one.

**Night.** From the light level on A0 (sampled once per second): night from the night level (setting, 700 by
default) up, back to day only below that level minus 30 (`NIGHT_HYSTERESIS`), so a level near the threshold
does not flip it. A change must hold for 60 s (`DEBOUNCE_NIGHT_MS`). The sensor sees the garage light, so it
is not read while the light is on and for 10 s after (`LAMP_SETTLE_MS`).

**Button.** A press sends one pulse to the opener, exactly like the opener's own button.

**Robustness.** Inputs, relays, the door state machine and the light timer run from a
100 Hz hardware timer interrupt. The button and the relay timing keep working while the
WiFi modem is busy (a reconnection attempt blocks the main loop for up to 10 s).

**Watchdog.** The hardware watchdog (5 s, `WATCHDOG_HW_MS`) is refreshed from that interrupt, and only
while the main loop has run within the last 60 s (`WATCHDOG_LOOP_S`). If the door logic stops, the board
resets within 5 s; if the main loop (network, web) hangs, it resets after about 60 s. A `watchdog_reset`
event is logged after such a reset, and `/info` reports the cause of the last start in `reset_reason`.
A reset switches the relays off; the door state is read again from the sensor.

**LED matrix.** A debug panel showing what the board reads and drives:

```
 day, closed      night, open,     night, closed,
 WiFi ok          button, relays   light on, no WiFi
 ·····██·····     █·█·····██··     █·█··██·····
 ····█·······     ███·····█·█·     ███·█·······
 ····█·······     ███·····██··     ███·█·······
 ····█·······     ███·····█·█·     ███·█·······
 ·····██·····     █·█·····██··     █·█··██·····
 ············     ············     ············
 ········███·     ███·███·███·     ███·········
 ········███·     ███·███·███·     ███·········
```

- Rows 0-4, inputs: a letter appears while the input is active. `N` = night (light sensor),
  `C` = door sensor closed, `B` = button pressed.
- Rows 6-7, outputs: a bar lights while active. Left = light relay, middle = door relay,
  right = WiFi (blinks while disconnected).
- Button presses and relay pulses stay on screen for at least 0.7 s.
- The full IP is shown octet by octet after connecting, and the last octet every
  `DISPLAY_IP_EVERY_S` (30 s). Dots on the bottom row tell which octet is on screen.

## First setup

The firmware holds no WiFi credentials or token: every door runs the same binary and keeps its own
settings in the board's data flash. A board with no settings does not use WiFi at all; door, button
and automatic light work as usual, and the WiFi bar of the LED matrix stays off.

1. Put a jumper from **pin 7 to GND** and press reset. The LED matrix shows `SET`.
2. Join the open WiFi network named after the board (`garage-xxxxxx`, the end of its MAC address) and
   open `http://192.168.4.1/`.
3. Fill in the device name, the WiFi network and password, the access token (the page can generate one;
   write it down) and the door timings. Save. The network is picked from a list of the networks the board
   found at start-up (strongest first, with its signal and a lock for a protected one; "Scan again" looks
   again); **Other network…** is for a hidden network, typed by name. See "Choosing the WiFi network".
4. Remove the jumper and press **Restart**. The board joins the WiFi network.

Only the jumper opens setup mode: no WiFi loss and no API call can. The setup network is open and plain
HTTP, which is accepted because it is only up while someone with physical access configures the board.
In setup mode only the setup page and `/info` work.

### Stored settings

| Setting | Default | Notes |
|---------|---------|-------|
| Name | `Garage` | shown on the page, in `/info` and in Home Assistant |
| WiFi network and password | empty | empty network = no WiFi |
| Access token | empty | required for commands, settings and restart (8 to 64 characters, no spaces) |
| Opening time | 20 s (`DOOR_TRAVEL_MS`) | 5 to 100 s |
| Close confirmation | 40 s (`DOOR_CLOSE_TIMEOUT_MS`) | 10 to 100 s |
| Light time | 120 s (`LIGHT_DEFAULT_S`) | 10 to 600 s (10 min); auto light, and `/light/on` or `/light/toggle` without a duration |
| Night level | 700 (`NIGHT_LEVEL_DEFAULT`) | 1 to 1023; the web page shows the current level and can copy it |
| LED matrix | on | switched from the Status block of the web page (`display` in `/settings`); replaces the pin 6 jumper used up to 2.0.2 |
| Hub URL | empty | where the board pushes its state (`hub_url` in `/settings`, set by the platform): `http://` + IPv4 address + optional `:port` + a path, up to 95 characters; empty = push off. Not on the setup page (`POST /setup` accepts it like `/settings`) |

- Two copies are kept in two flash blocks, each with a CRC; a save writes the older one. A power cut during a
  save keeps the previous settings. They survive firmware uploads over USB (checked on the bench board).
- Settings saved by 2.0.0-2.0.2 (older format) are read after updating to 2.0.3, with the new fields at their
  defaults (checked on the bench board); the next save writes the new format.
- Settings saved by 2.0.3-2.0.7 are read by 2.1.0 with the hub URL empty; the next save writes the 2.1.0
  format (`GAR3`).
- Going back is not supported: 2.0.x does not read the 2.1.0 format and starts unconfigured (no network;
  door and light work, defaults apply). It then needs the setup page (setup jumper) or USB. Seen on the
  bench board (2026-12-15, 2.1.0 → 2.0.6).
- The web page shows the timings and the night level as sliders with these ranges. A stored value outside a
  range (2.0.0-2.0.2 allowed up to 120 s opening and 180 s close) is brought into range when loaded.
- After a normal start the settings can be changed from the web page (see below). New timings apply from the
  next door movement.
- **Changing the WiFi network from the web page:** the board tries the new network first and saves it only once
  it connects. If it has not connected within 60 s (`WIFI_TRIAL_S`), it goes back to the previous network.
- The settings are stored unencrypted: anyone who can read the board over USB can read them, but that person
  also has physical access to the door.

## Web

Open `http://<device-ip>/`. The page shows the door and light state and has buttons to
open, close, stop and pulse the door, and to switch the light with a chosen duration.
It refreshes every 1.5 seconds. A red alert appears when a close was not confirmed.
A "Recent activity" list shows the event log, always with relative times ("5 min ago", "2 d ago").

The page asks for the access token on the first visit and shows nothing before the board accepts it. The browser
remembers it, and asks again only when the board stops accepting it. A board without a token says so instead (add it to
the platform, or use its setup mode). Every request also carries the time of the browser, which the board takes as its own (see "Time").

A folded "Settings" section changes the name, the door timings, the WiFi network and the token, and
has a "Restart controller" button. Opening it makes the board
look for WiFi networks (about 7 s, the page waits without showing the board offline) for the network picker.

### Choosing the WiFi network

Both the setup page and Settings pick the network from a list (`GET /networks`, see "Networks"):

- Each entry shows the signal as bars and a word, a lock and "protected" or "open". An open network hides
  the password field.
- **Other network…** shows a name field, for a hidden network or one out of range now.
- The current network is preselected; if it is not in the list, "Other network…" is, with its name filled in,
  so saving without touching the picker keeps the network and its password.
- The password is always sent. Left empty, it **keeps the saved password** for the current network, and means
  an **open network** for any other one. A protected network from the list other than the current one needs
  its password: the page says so and sends nothing.
- In Settings a new network is tried first: if it does not connect within 60 s, the board goes back to the
  one it had (checked on the bench, also with a wrong password).

## API

Base path `/api/v1`. All answers are JSON. Every request needs the token (see "Security"), except `GET /health`.

| Method | Path | Purpose |
|--------|------|---------|
| GET | `/health` | Whether it answers, and which board it is (no token) |
| GET | `/state` | Current state |
| GET | `/info` | Device identity and entity list |
| GET | `/log` | Recent events, newest first |
| POST | `/door/open` | Open; no-op if fully open or opening (a door stopped part way is opened) |
| POST | `/door/close` | Close; no-op if already closed or closing (a door stopped part way is closed) |
| POST | `/door/stop` | Stop a moving door (inside the 1.2 s pulse gap the stop pulse is sent when the gap ends); no-op otherwise |
| POST | `/door/toggle` | Raw pulse, same as the physical button |
| POST | `/light/on` | Light on. `duration` in seconds (default 120, `0` = no timer) |
| POST | `/light/off` | Light off |
| POST | `/light/toggle` | Toggle the light |
| GET | `/settings` | Stored settings, without the WiFi password or the token |
| GET | `/networks` | WiFi networks the board can see, for the network pickers (see "Networks") |
| POST | `/settings` | Change settings: JSON body with any of `name`, `open_s`, `close_s`, `light_s`, `night_level`, `display` (true/false), `hub_url`, `token`, `wifi_ssid`, `wifi_password` |
| POST | `/restart` | Restart the board; 409 `door_busy` while the door moves |
| POST | `/setup` | Setup mode only, no token: save all settings from the setup page |
| POST | `/firmware` | Network update: JSON body `{"url": "http://...ota"}` (see "Firmware update over the network") |

`duration` is accepted as a query parameter (`?duration=600`) or in a JSON body (`{"duration": 600}`).

### Health

```json
{"status": "ok", "id": "garage-ddeeff"}
```

The only answer without the token, in every mode: a client can check which board is at an address before sending it a
token. It says nothing else about the board.

### Time

The board has no clock and asks nobody for the time: its clients tell it. Any request with the token may carry the
client's time, in UTC with milliseconds, exactly in this form (anything else is ignored):

```
Nexus-Time: 2026-12-23T17:00:00.123Z
```

The platform sends it with every request. Without the header everything works the same, and the board simply does not learn
the date from that request.

- The first time after a start is taken as it is, and what happened before it is dated backwards.
- Under 2 s of difference nothing changes.
- A time ahead of the board's is taken at once. One behind it only when the next one agrees, because a request that waited
  (behind a network scan, for example) arrives late but never early.
- Every client with the token is trusted the same.

### State

```json
{
  "rev": 42,
  "boot_id": "5f0c1a9e",
  "uptime_s": 86400,
  "time": "2026-12-23T17:00:00Z",
  "booted_at": "2026-12-22T17:00:00Z",
  "door": {"state": "closed", "moving": false, "sensor_closed": true, "close_failed": false, "stopped": "none", "since_s": 3600, "changed_at": "2026-12-23T16:00:00Z", "last_source": "api"},
  "light": {"state": "on", "timed": true, "remaining_s": 90, "off_at": "2026-12-23T17:01:30Z"},
  "night": false,
  "light_level": 512,
  "button": false,
  "display": true,
  "wifi": {"ip": "192.168.1.190", "rssi": -58, "ssid": "home"},
  "push": {"state": "off", "fails": 0}
}
```

- `boot_id`: drawn at every start of the board. While it is the same, the board has not restarted.
- **Dates** (`time`, `booted_at`, `door.changed_at`, `light.off_at`) are UTC, and `null` until a client has told the board the time
  since its last start (see "Time"). The counters (`uptime_s`, `since_s`, `remaining_s`) are always there. `light.off_at` is
  also `null` when the light has no timer.
- `door.state`: `closed`, `opening`, `open` or `closing`.
- `door.close_failed`: `true` when the last close was not confirmed by the sensor (see Behaviour).
- `door.stopped`: with `door.state` `open`, whether a pulse stopped the door part way and which way it was
  going: `up` (the next pulse closes it), `down` (the next pulse opens it) or `none` (fully open, or not
  `open`). The web page shows "Stopped part way" and enables both Open and Close.
- `door.last_source`: `button` (push button or remote control, both wired to pin 9), `api`, `sensor` (change detected by the closed sensor without a pulse from this board: by hand or another remote) or `none` (nothing since the last restart). The web page shows it under the door state.
- `light_level`: light sensor reading (AO, pin A0), 0-1023, higher = darker, averaged once per second.
  `night` is decided from it (see Behaviour). It does not change `rev`.
- `rev` increases on every change, so a client can skip unchanged polls.
- `wifi.ssid`: the network the board is on (empty when offline).
- `push`: the state push to the platform (see "Push to the platform"): `state` is `off`, `ok` or `failing`,
  `fails` counts the failed pushes in a row (0 after a success). Like `light_level` and `wifi.rssi`, neither
  changes `rev`.

### Networks

```json
{
  "networks": [
    {"ssid": "home", "rssi": -58, "secure": true},
    {"ssid": "guests", "rssi": -71, "secure": false}
  ],
  "age_s": 3,
  "scanned_at": "2026-12-23T16:59:57Z"
}
```

- Up to 20 networks, one per name (the best signal of its access points), strongest first. Hidden networks
  are not listed. `secure` is `false` only for an open network. `age_s` is how old the list is and `scanned_at` its
  date; both `null` with an empty list when no scan has succeeded yet.
- **Normal mode**: a request scans unless the last scan is less than 10 s old,
  then it gets that list.
- **Setup mode** (no token): the board scans once at start-up, before its setup network starts, and a plain
  request gets that list. `?scan=1` scans again (at most once every 10 s) with the setup network up: the setup
  page's "Scan again".
- Other methods: 405. As `/log`, the answer has no `Content-Length`: it ends when the board closes the connection.
- **A scan blocks the board for about 7 s** (6.7 to 7.4 s on the bench, connected or not): it answers no request
  meanwhile, and its network link pauses (on the bench, ping lost about 2.6 s per scan and the rest of the
  replies came up to 4 s late; the connection stays up). The door and light logic keeps running from its
  timer. A board the platform polls (one not pushing to it) misses its polls during a scan: on the bench, with
  the platform polling every 2 s, its state grew 7-8.5 s old in each of three scans and it never showed as
  offline (that takes three failed polls in a row); a slower network could still make it, for a moment.

### Event log

`GET /log` returns the last 64 events (`LOG_SIZE` in `config.h`). They are kept in RAM, so a
reset or power cut clears them.

```json
{"boot_id": "5f0c1a9e", "uptime_s": 5400, "time": "2026-12-23T17:00:00Z", "events": [
  {"seq": 9, "t": 5310, "at": "2026-12-23T16:58:30Z", "event": "light_off", "source": "auto", "reason": "none", "value": 0},
  {"seq": 8, "t": 5210, "at": "2026-12-23T16:56:50Z", "event": "door_open", "source": "button", "reason": "travel_end", "value": 0},
  {"seq": 7, "t": 5190, "at": "2026-12-23T16:56:30Z", "event": "light_on", "source": "auto", "reason": "none", "value": 120},
  {"seq": 6, "t": 5190, "at": "2026-12-23T16:56:30Z", "event": "door_opening", "source": "button", "reason": "command", "value": 0}
]}
```

Each entry is one step: what changed (`event`), who started it (`source`) and why (`reason`).
The web page shows them as "what happened" with the cause below, for example
"Door opening / Push button or remote · door was closed".

- `seq` numbers the entries of one start of the board from 1, without gaps: with `boot_id` it names an entry for ever, and a
  jump between two reads tells how many were lost.
- `t` is the uptime in seconds when the event happened: `uptime_s - t` is how long ago.
- `at` is its date, given when it happened and never changed later; `null` until the board knows the time (then the earlier ones
  of the same start get theirs).
- The answer has no `Content-Length`: it ends when the board closes the connection.
- `event`: `boot`, `door_closed`, `door_opening`, `door_open`, `door_closing`, `close_failed`, `light_on`,
  `light_off`, `night`, `day`, `button_ignored`, `wifi_up`, `wifi_down`, `watchdog_reset`, `settings_changed`,
  `settings_save_failed`, `wifi_changed`, `wifi_change_failed`, `setup_mode`, `firmware_update_failed` or `clock_set`
  (the first date after a start, and corrections of 10 s or more, at most one an hour).
  A button press that fires the relay is logged as the door event it causes; `button_ignored` is a press
  that came less than 1.2 s after the previous pulse. `close_failed` replaces `door_open` when a close times out.
- `source`: `button` (push button or remote), `api`, `sensor` (detected by the closed sensor, not started by the board), `auto`
  (light timer or automatic light) or `none`.
- `reason` (door events):

| Reason | Event | Meaning |
|--------|-------|---------|
| `command` | `door_opening`, `door_closing` | pulse with the door stopped |
| `stopped` | `door_open`, `door_closed` | pulse while moving: the door stopped |
| `travel_end` | `door_open` | opening time over, sensor not closed |
| `no_movement` | `door_closed` | opening time over, sensor never released: the door did not move |
| `sensor_closed` | `door_closed` | closed sensor activated (confirming a close, or with no command from the board) |
| `sensor_released` | `door_opening` | closed sensor released with no command from the board |
| `came_back` | `door_closed` | closed sensor active again during an opening |
| `too_soon` | `button_ignored` | less than 1.2 s since the last pulse |
| `startup` | `door_open`, `door_closed` | state read from the sensor at boot |

- `value`: timer in seconds for `light_on` (`0` = no limit), timeout in seconds for `close_failed` and seconds corrected for
  `clock_set` (`0` = the first date).

### Commands

Commands are idempotent and answer with the new state, so no second request is needed:

```json
{"result": "ok", "state": { ... }}
```

`result` is `ok` when something was done and `noop` when the device was already in the requested state.

### Errors

```json
{"error": {"code": "door_busy", "message": "Door is moving or was just triggered, retry later"}}
```

| Status | Code | Meaning |
|--------|------|---------|
| 400 | `invalid_duration` | `duration` is not a number between 0 and 86400 |
| 401 | `unauthorized` | Token missing or wrong (checked first: also for a wrong method or an unknown path) |
| 401 | `no_token` | The board has no token yet: only `POST /settings` is accepted, to give it one |
| 403 | `forbidden` | Cross-origin browser request |
| 404 | `not_found` | Unknown path or command |
| 405 | `method_not_allowed` | Wrong HTTP method |
| 409 | `door_busy` | Opposite movement in progress, or a pulse was sent less than 1.2 s ago; restart while moving |
| 400 | `invalid_*` | A setting is out of range or too long (the code names the field) |
| 500 | `save_failed` | The settings could not be written to flash |
| 502 | `server_unreachable`, `file_not_found`, ... | Firmware update: the file could not be fetched or checked |

`POST /settings` answers `{"result": "ok", "settings": {...}}`, or `"result": "testing_wifi"` when the WiFi
network changes: the board then drops the connection to try the new network.

### Security

- The access token from the settings is required as `Authorization: Bearer <token>` on every request, reads included. The
  exceptions are `GET /health`, the web page itself (it holds no data) and setup mode, which needs a jumper on the board.
  The web page asks for the token once and remembers it in the browser.
- A board without a token answers 401 `no_token` to everything except `POST /settings`, so the platform can give it its first
  one: whoever does it first on the network owns it. The setup page always sets a token.
- POST requests carrying an `Origin` header that differs from `Host` are rejected, so
  another web site open in a browser on the LAN cannot operate the door.
- The device speaks plain HTTP: keep it on a trusted network.

### Home Assistant mapping

| Entity | Type | State | Commands |
|--------|------|-------|----------|
| Door | `cover` (`device_class: garage`) | `door.state` (same four values as HA) | `open_cover` → `/door/open`, `close_cover` → `/door/close`, `stop_cover` → `/door/stop` |
| Light | `light` | `light.state` (`on`/`off`) | `turn_on` → `/light/on?duration=0`, `turn_off` → `/light/off` |
| Door problem | `binary_sensor` (`device_class: problem`) | `door.close_failed` | |
| Night | `binary_sensor` | `night` | |
| Light level | `sensor` (raw, higher = darker) | `light_level` | |
| Signal | `sensor` (`signal_strength`, dBm) | `wifi.rssi` | |

Home Assistant disables "open" on an `open` cover without a position. For a door stopped part way
(`door.stopped` not `none`) the middleware should report a position between 0 and 100 (e.g. 50), so both
open and close are offered.

`GET /info` returns the device id, name, model, firmware version, WiFi module firmware
(`modem_fw`), mode (`normal`, `setup` or `unconfigured`), cause of the last start (`reset_reason`: `power`,
`pin` for the reset button, `software` after a firmware upload or a restart, or `watchdog`), MAC, hostname
(the device id), `push: true` (the board can push its state, 2.1.0) and this entity list, which is what a
middleware needs to register the device.

## Platform

The nexusHome platform (`platform/`) manages this board through the API above: it finds it with a
scan of the LAN, keeps its state and event history (with who sent each command), sends commands and
changes its stored settings and token. A board added without a token gets one from the platform; its
administrators can show it for this web page. The simulator in `platform/simulator` speaks the same
API for the platform's tests, and its contract test fails when this README, `firmware/http.cpp` or
`firmware/api.cpp` change the API: update the simulator with them.

### Push to the platform

From 2.1.0 the board pushes its state to the platform on every change, so the platform does not have to
poll it (plan: `docs/plans/navigation-and-push.md`, phase B). The platform stores its address in the
`hub_url` setting; `/info` says `push: true` and `/state.push` reports how pushing goes.

- **When**: on every `rev` change, and again after a failure until one push succeeds (the state sent is
  the current one, built at send time: changes during a back-off or an attempt go out together in the
  next push). Off (`push.state` `off`, nothing sent) while `hub_url` or the token is empty, in setup
  mode, or without WiFi. A new `hub_url` or token is pushed to at once.
- **What**: `POST <hub_url>` with `Authorization: Bearer <token>` (the board's own token) and the body
  `{"device_id": "garage-ddeeff", "state": {…the GET /state answer…}}`. Any `2xx` answer is a success.
  Plain HTTP on the LAN, like the rest of the API.
- **Cost**: one connection and one write per push, from the main loop between web requests. The connect
  gives up after 0.8 s (the board waits 1.3 s for the WiFi module at most) and the answer's status line
  must arrive within 1 s of the start, so the web page and the API wait about 1 s at worst. The
  connection is closed on every path, so failures leave no socket behind in the WiFi module. Measured on
  the bench board (2026-12-15): a push reaches the platform 0.2-0.6 s after a light command.
- **Failures**: retried after 5, 10, 20, 40, then every 60 s. `push.fails` counts the failures in a row
  (0 after a success, at most 65535). The serial log has one line when the push changes state
  (`[push] ok`, `[push] failing (1)`, `[push] off`), not one per attempt.
- The door and the light never wait for a push: their logic runs in the timer interrupt.

## Build and upload

The toolchain runs in Docker (`docker/Dockerfile`: `g++`, `python3`, `arduino-cli` 1.6.0 and the
`arduino:renesas_uno` 1.6.0 core); the computer only needs Docker, `make` and `git`. From this folder:

```sh
make build                      # host tests + compile -> dist/garage-<FW_VERSION>.bin
make upload                     # compile and flash over USB (port=/dev/ttyACM0 to change it)
make help                       # every target
```

The image is built on first use. The container runs as you, so `build/` and `dist/` stay yours, and
`make upload` passes the serial port through (`--device`).

With the Arduino IDE, open `firmware/firmware.ino` and select the board "Arduino UNO R4 WiFi".
No extra libraries are needed. Pins and default timings are in `firmware/config.h`.
A newly flashed board needs the first setup (see above); a board already set up keeps its settings.

## Releases

The platform installs this firmware from the repository's GitHub Releases. To publish one:

1. Bump `FW_VERSION` in `firmware/config.h` (the commit subject ends with the version, `(2.0.7)`), merge
   it to `main`.
2. Tag that commit and push the tag: `git tag garage-v2.0.7 <commit> && git push origin garage-v2.0.7`.
3. The `Garage release` workflow (`.github/workflows/garage-release.yml`) checks the tag matches
   `FW_VERSION`, runs the host tests, builds, and publishes the release with `garage-<version>.ota`,
   `garage-<version>.bin` and `SHA256SUMS`.

A version with a suffix (`2.1.0-rc1`) is published as a pre-release: the platform offers it to admins
as a test version, never as the latest one. Try every release on the bench board first: the board has no
rollback.

## Firmware update over the network

From the platform (`platform/`, admins): the Firmware section of a device's page installs a published release or an
uploaded build; the platform serves the file to the board at the address set in its Settings and follows it to the end,
as `tools/update.sh` does below.

Without the platform, and with no cable either: from a computer on the same network,

```sh
make update ip=<controller-ip> [version=x.y.z]     # token from $GARAGE_TOKEN, or asked for
```

It runs `tools/update.sh` in the toolchain container on the host's network (so the controller can reach
the file server), which:

1. Runs the host tests and builds the firmware (`tools/build.sh` → `dist/garage-<version>.bin`).
2. Converts it into Arduino's `.ota` format (`tools/make_ota.py`: header, CRC and LZSS compression; the script
   decodes its own output and refuses to continue unless it gives back the exact image).
3. Serves it for a moment from this computer (`python3 -m http.server`, port 8070, `OTA_PORT` to change it).
4. Calls `POST /api/v1/firmware {"url": "http://<this computer>:8070/garage-<version>.ota"}`.
5. Waits until the controller is back running that version.

On the controller (`fwupdate.cpp`), the update is refused while the door moves. The URL is first tried with a
plain HEAD request (an unreachable server fails in about 4 s, a missing file at once); then the WiFi module downloads the file, checks its magic number and CRC, and
only then the answer says `flashing`. After that answer the module resets the board into its bootloader,
flashes it and restarts it (about 20 s; `reset_reason` then reads `pin`). Settings are kept.

Errors (HTTP 502): `server_unreachable` (nothing answers at that address: check the computer's firewall allows
incoming TCP 8070), `file_not_found`, `download_failed`, `download_timeout`, `verify_failed`, `storage_error`.

Limits of the WiFi module firmware (checked on the bench with module firmware 0.6.0, and in its sources):
- **There is no rollback.** A firmware that starts but cannot reach the network has to be fixed over USB. Try
  every build on a bench board first.
- **The module's own download hangs the module** (network, web and even the USB serial port, which also goes
  through it) whenever it fails to start: its AT handler (`cmds_ota.h`) keeps polling a download whose HTTP
  client was already freed. That happens when the server does not answer (that is why the URL is checked
  first), and when the answer lacks a `Content-Length` header **spelled exactly so**: ArduinoHttpClient
  matches it case-sensitively, so a server that writes `content-length` (uvicorn with httptools, the
  platform before it ran with `--http h11`) hangs the board until a power cycle.
- **Uploading the file to the module from the board does not work reliably:** its file write command stops
  listening to the board after any error, until a power cycle. Not used.

## Tests

- `make test` (`test/run.sh`) compiles the door and light logic, the watchdog, the settings storage, the
  network update's URL check, the state push (against a scripted WiFi client), the WiFi network list
  (against the module's recorded scan replies) and the
  JSON readers, the clock and the boot id for the PC and runs them against simulated inputs, time and flash.
- `make smoke ip=<ip>` (`test/api_smoke.sh`, token from `$GARAGE_TOKEN`) checks a running device without
  moving the door.
- Watchdog on the bench: `make upload flags=-DWATCHDOG_SELFTEST=1` (main loop hangs 30 s after boot: reset
  about 60 s later) or `flags=-DWATCHDOG_SELFTEST=2` (interrupts stop: reset within 5 s).
  `reset_reason` in `/info` must then read `watchdog`.
- Boot id on the bench: the serial log shows it at every start (`[boot] boot id …`). `make upload
  flags=-DBOOT_ID_COUNTER=1` takes it from the counter in data flash, as when the WiFi module gives no random number.
- Never upload any of these test builds to the real installation.

## Layout

```
firmware/
  firmware.ino        setup and main loop
  config.h            pins, default timings, behaviour
  settings.h/.cpp     settings stored in data flash (WiFi, token, name, door timings)
  json.h              small readers for JSON request bodies
  garage.h/.cpp       inputs, door state machine, light timer, relays
  clock.h/.cpp        the date, from the time clients send; text to time and back
  bootid.h/.cpp       random id of each start, with a counter in data flash as fallback
  net.h/.cpp          WiFi: home network, setup network, network change with fallback
  http.h/.cpp         HTTP server and API
  web.h               web page
  web_setup.h         setup page (setup mode)
  web_picker.h        WiFi network picker script shared by both pages
  display.h/.cpp      LED matrix
  watchdog.h/.cpp     hardware watchdog fed from the timer interrupt, reset reason
  fwupdate.h/.cpp     network update: URL check, download and reflash through the WiFi module
  push.h/.cpp         state push to the platform (hub_url): one bounded attempt per change, back-off
  scan.h/.cpp         WiFi network list (GET /networks): own reader of the module's scan reply, 10 s cache
tools/
  build.sh            tests + build -> dist/garage-<version>.bin
  make_ota.py         .bin -> .ota (Arduino's OTA format)
  update.sh           network update from a computer on the LAN
test/
  garage_test.cpp     host tests for the logic
  clock_test.cpp      host tests for the date, the dated log and the boot id
  fwupdate_test.cpp   host tests for the update's URL check
  push_test.cpp       host tests for the state push
  scan_test.cpp       host tests for the network list (parser, reader, cache, JSON)
  fixtures/           anonymised raw replies of the WiFi module (network scan)
  bench/scan_probe/   bench sketch that probes the WiFi module's scan (raw AT replies, timing)
  stubs/              Arduino core, WiFiS3 and OTAUpdate stand-ins for the host tests
  api_smoke.sh        checks against a running device
```
