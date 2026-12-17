# T038 — `FORCE_SETUP` test flag and the WiFi scan probe

**Plan**: docs/plans/wifi-network-picker.md · **Depends on**: none (start after PR #43, firmware 2.1.0, is
merged: `git merge origin/main` on `feat/wifi-network-picker` first)

## Context
The picker reads the WiFi module's `AT+WIFISCAN` reply with its own reader (plan, "Own scan reader" and
"Reading the reply to its end"). Several facts the design rests on are only known from the module's sources
(WiFi module firmware 0.6.0, `arduino/uno-r4-wifi-usb-bridge` `cmds_wifi_station.h`, its arduino-esp32
`unor4wifi-2.0.9`):
- the reply is `+WIFISCAN: <len>|` followed by `<len>` bytes of lines `SSID | BSSID | RSSI | CHANNEL |
  SECURITY` (`\r\n` after each) and then `OK\r\n`; with no network found it is a bare `OK\r\n`; a failed or
  still-running scan answers `+WIFISCAN: 0|OK\r\n`;
- the module is silent until its scan ends (up to 10 s);
- the mode command is `AT+WIFIMODE` (`_MODE` in WiFiS3's `WiFiCommands.h`; read: `AT+WIFIMODE?` →
  `+WIFIMODE: <n>\r\n…OK`); after the setup page's Restart only the main chip resets, so the module may still be
  in AP mode (2);
- whether a scan works with the setup network up, and whether that network survives `AT+WIFIMODE=2` after it,
  is unknown.
This task measures them on the bench board and records the raw replies as (anonymised) test fixtures for T039.
It also adds the `FORCE_SETUP` flag so setup mode can be tested without the pin 7 jumper.

Bench board: `garage-33ad84`, USB `/dev/ttyACM0`, free to use (CLAUDE.md). **Never** the garage board
(`garage-3562d4`, 10.1.3.103). Docker via `sg docker -c "…"`. Everything runs in the toolchain image
`nexus-garage-toolchain` (`make image` builds it).

**Serial capture.** The USB serial passes through the module's bridge, and lines printed before the port is
opened are lost. So every capture flashes **and** reads in one container, starting the reader right after the
upload:
```
sg docker -c "docker run --rm -u $(id -u):$(id -g) --device /dev/ttyACM0 --group-add $(stat -c %g /dev/ttyACM0) \
  -v $PWD:/work -w /work nexus-garage-toolchain sh -c '\
  arduino-cli compile --fqbn arduino:renesas_uno:unor4wifi <EXTRA> --output-dir build/upload <SKETCH> >/dev/null && \
  arduino-cli upload --fqbn arduino:renesas_uno:unor4wifi -p /dev/ttyACM0 --input-dir build/upload <SKETCH> && \
  stty -F /dev/ttyACM0 115200 raw -echo && timeout <N> cat /dev/ttyACM0'" | tee docs/tasks/evidence/T038/<file>.log
```
(run from `devices/garage-iot-controller`; `<EXTRA>` e.g. `--build-property "compiler.cpp.extra_flags=-DFORCE_SETUP=1"`;
if `stty` is missing in the image use `arduino-cli monitor -p /dev/ttyACM0 -c baudrate=115200` under `timeout`).
Even so, the firmware's first lines may be lost: checks rely on lines that come late or repeat, and the probe
waits for a key (below).

## Objective
`FORCE_SETUP` exists and is off in releases; a committed probe sketch reproduces every measurement; NOTES
records the results; anonymised raw replies are saved as fixtures; the bench board is back on the release build.

## Step 1 — `FORCE_SETUP`
`firmware/firmware.ino`: `#ifndef FORCE_SETUP` / `#define FORCE_SETUP 0`; the setup decision becomes
`setupJumper || FORCE_SETUP`. One comment line: bench test builds only (`make upload flags=-DFORCE_SETUP=1`).
`tools/build.sh` never sets it.

## Step 2 — Probe sketch `test/bench/scan_probe/scan_probe.ino`
A standalone sketch (no firmware code) using `WiFiS3.h` only for `modem`, `WiFi.beginAP()`, `WiFi.status()` and
`WiFi.firmwareVersion()`.
- **Start**: print `probe ready, send g` every second until a `g` arrives on `Serial` or 20 s pass, then run.
  The capture container sends nothing, so use 20 s: the reader is open by then.
- **Raw command helper**: empty `Serial2`, `Serial2.print("AT+…\r\n")`, read the reply byte by byte with `millis()`
  timing into a **static 6 KB buffer** (no printing while reading); read to its end by the `<len>|` prefix for
  `+WIFISCAN` (then the trailing `OK\r\n`), or to `OK\r\n` / `ERROR\r\n` for other commands; give up after 15 s and
  say so. Then print it **escaped** between `<<<` and `>>>` (`\\` for `\`, `\r`, `\n`, `\xNN` for bytes < 0x20 or
  > 0x7e), with elapsed ms and byte count.
- **Boot marker**: a `.noinit` RAM struct `{uint32_t magic; uint32_t boots;}`. Magic absent → `boots = 1`. The
  probe resets **at most once** in any case: it only calls `NVIC_SystemReset()` when `boots == 1` and the magic
  was absent at start; after setting `boots = 2` it never resets again; if the magic is found with any other
  value, print it and stop.
Sequence, numbered in the log:
1. Boot number and reset cause.
2. Raw `AT+WIFIMODE?` — the module's mode at this boot.
3. Boot 1 only: `AT+WIFIMODE=1` through `modem.write()` (as `readMac()` in `firmware/net.cpp`), then three raw
   `AT+WIFISCAN` in a row.
4. Boot 1 only: `WiFi.beginAP("garage-probe")` → print the returned status number; raw `AT+WIFISCAN` with the AP
   up; raw `AT+WIFIMODE?`; `AT+WIFIMODE=2` through `modem.write()`; `WiFi.status()` and raw `AT+WIFIMODE?` again.
5. `WiFi.firmwareVersion()` and `WiFi.status()` through the library (no stale bytes after the scans).
6. Boot 1 only: `NVIC_SystemReset()` with the AP up. Boot 2: steps 1, 2 and 5, then clear the magic word (so a
   rerun starts at boot 1) and print `probe done`.

## Step 3 — Run it and record
- Capture both boots in one run (`timeout 180`) to `docs/tasks/evidence/T038/probe.log` (git-ignored).
- **Fixtures** (the repository is public: no neighbour's network name or BSSID may land in it). Decode the escaped
  replies with `python3 -I` in the toolchain image (a small script in `docs/tasks/evidence/T038/`), and anonymise:
  one mapping per distinct SSID, applied to every line (`net01`, `net02`…, in order of first appearance); every
  BSSID becomes `02:00:00:00:00:%02x` (access point number); RSSI, channel and security kept; then recompute
  `<len>`. Write `devices/garage-iot-controller/test/fixtures/wifiscan_station.txt` (one station-mode reply) and,
  if the AP-up scan returned networks, `wifiscan_ap.txt`. Exact bytes, `\r\n` kept.
- `NOTES.md`, new section "WiFi scan (probe, <date>)", with **no real SSIDs** (counts and fake names only):
  module firmware version; reply format confirmed or not; networks / access points found; reply bytes; scan ms
  (min–max); empty or `0|` replies seen or not (if not, cite the bridge source); scan with the AP up: works or
  not, AP listening after `AT+WIFIMODE=2` or not; `AT+WIFIMODE?` after a power cut (boot 1 after plugging in) vs
  after `NVIC_SystemReset()` (boot 2); library calls after a scan fine or not. These numbers are for a scan
  **not connected** to a network; the connected-station numbers come from T039. End with the two decisions for
  T039: **"Scan again" in setup mode: yes/no** (yes only if the AP-up scan returned networks and the AP was
  listening after `AT+WIFIMODE=2`; the phone check is T041's) and the 12 s guard confirmed (or a new value with
  the reason).
- For a power-cut boot 1: ask the user only if the board cannot be power-cycled from here; otherwise the upload's
  reset is enough and NOTES says which it was.
- `FORCE_SETUP` check: capture a `FORCE_SETUP=1` build of `firmware/` for 30 s → `force_setup.log`.
- Flash the release build back with the same one-container command (no extra flags, `timeout 40`) →
  `release.log`; then `curl -s http://<bench ip>/api/v1/info` (IP from the log's `ip=` line or NEXT_SESSION).

## DoD
1. `make test` passes.
2. `force_setup.log` contains `[net] setup page at http://` (printed late in setup mode) or the setup-mode line.
3. `release.log` contains `[net] connected, ip=` and `/info` answers with `firmware/config.h`'s `FW_VERSION`.
4. `grep -n FORCE_SETUP tools/build.sh` prints nothing.
5. `probe.log` has `probe done`, every numbered step of both boots, and step 5 succeeded on both.
6. Fixtures, checked by one `python3 -I` script in the image (saved in the evidence folder): strip the
   `+WIFISCAN: <len>|` prefix and the final `OK\r\n`; the remaining byte count equals `<len>`; split on `\r\n`
   (dropping the empty last piece); every line `re.fullmatch`es
   `net[0-9]{2,3} \| 02:00:00:00:00:[0-9a-f]{2} \| -?[0-9]+ \| [0-9]+ \| [A-Za-z0-9+_-]+`.
7. NOTES has the section with both decisions and no real SSID (the user's home network name included).

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Host tests | `make test` | evidence/T038/test.log | exit 0 |
| 2 | Forced setup | one-container upload + capture | evidence/T038/force_setup.log | setup line |
| 3 | Release build back | one-container upload + capture, `curl /info` | evidence/T038/release.log | version matches |
| 4 | Probe | one-container upload + capture | evidence/T038/probe.log | both boots, `probe done` |
| 5 | Fixtures | grep + python check | evidence/T038/fixtures.log | 0 non-matching lines, `<len>` exact |

## Files
| File | Action |
|------|--------|
| devices/garage-iot-controller/firmware/firmware.ino | Edit (`FORCE_SETUP`) |
| devices/garage-iot-controller/test/bench/scan_probe/scan_probe.ino | Create |
| devices/garage-iot-controller/test/fixtures/wifiscan_station.txt | Create |
| devices/garage-iot-controller/test/fixtures/wifiscan_ap.txt | Create (only if the AP-up scan returned networks) |
| devices/garage-iot-controller/NOTES.md | Edit (probe section) |
