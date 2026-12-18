# Next session

Hand-off updated on 2026-12-18. Read [NOTES.md](NOTES.md) first for the full context and decisions.
The user wants answers in Spanish (code and repository text in English).

## Where we are

- **Garage board** (`garage-3562d4`, `http://10.1.3.103/`): in production with the new wiring, runs **2.1.0**
  (release `garage-v2.1.0`, updated by Claude at the user's request on 2026-12-18; settings unchanged, `hub_url`
  empty: push off until a platform with an IPv4 `DEVICE_BASE_URL` is deployed). Installation checks: NOTES,
  "Garage installation".
- **Bench board** (`garage-33ad84`, `/dev/ttyACM0`, `http://10.1.3.114/`, DHCP): nothing wired, A0 floating
  (~200). Door commands can be tested freely. Runs **2.2.0** from the `feat/wifi-network-picker` branch (network
  picker), on the home network, `hub_url` empty (cleared for the T041 polling check).
- Updates: from the platform (`platform/`, the Firmware section of a device's page), `tools/update.sh <ip>` over the
  network (token from `$GARAGE_TOKEN` or asked), or USB for the bench. The platform's update was checked
  on the bench board on 2026-12-03 (2.0.6 → test build → 2.0.6), after a fix: the WiFi module needs the
  download's `Content-Length` header spelled exactly so (README, "Limits of the WiFi module firmware").
- **Light level logger**: `build/lightlog/log_light.sh` (every 30 s) writes `build/lightlog/light.csv`, in the
  container `garage-lightlog` (`--restart unless-stopped`), but only while this computer is on: on 2026-12-18 it
  still had no midday data (the computer was off overnight and the morning). Read the midday level with the
  door closed and adjust the night level (700 now) from the web, or use the platform's history once deployed.
  Then `docker rm -f garage-lightlog`.
- `firmware/secrets.h` is no longer used; the git-ignored file may still exist with old credentials: do not
  print it.

## Phone checks of the setup page (with the user, pending since 2026-12-18)

The WiFi network picker (pull request of `feat/wifi-network-picker`, T041) still needs the user's phone. The
user was away on 2026-12-18 and asked to do it the next day. Claude drives the board, the user the phone:

1. Claude flashes a `FORCE_SETUP` build on the bench board with a serial capture (T038's one-container command,
   `--build-property "compiler.cpp.extra_flags=-DFORCE_SETUP=1"`): `[scan] N networks` then
   `setup page at http://192.168.4.1`.
2. The user joins the open network `garage-33ad84` from the phone and opens `http://192.168.4.1/`: the list shows
   the home network with bars and a lock, preselected; "Other network…" shows the name field; an open network
   (if any) hides the password; **"Scan again" refreshes the list and the phone stays connected**.
3. The user presses Save (same network and token, password empty keeps it), then Restart. Claude flashes the
   release build (`make upload`): the board rejoins the home network with its settings (`/info`, `/settings`).
4. **Setup network left up?** (QA, T038): after step 3, the user checks on the phone that the open network
   `garage-33ad84` is gone once the board runs in normal mode.
5. Open network join, if the user has one (a phone hotspot without password): choose it in Settings and save;
   the board joins it (`wifi_changed`); back to home from the board's page on the hotspot. Otherwise: not checked.
6. A real WiFi drop right after a scan (QA, T039): the board must report `connection lost` and reconnect, not
   stay "up" on `WL_SCAN_COMPLETED`. Needs the access point off for a moment right after a `GET /networks`.
- **If the phone drops during "Scan again"**: `#define SCAN_AGAIN 0` in `firmware/config.h` (no button, no
  `?scan=1`), `make test`, note it in NOTES and the README.
- Record the answers in NOTES (To do 11) and `docs/tasks/T041_*.md`, without real network names.

## Production update to 2.2.0 (the user does it)

After the picker's pull request is merged and the user has published the tag `garage-v2.2.0` (the commit that
set `FW_VERSION` 2.2.0 on `main`):

1. Update the garage board from the platform (the device's Firmware section) or `make update ip=10.1.3.103`.
2. Check: `/info` says 2.2.0; settings unchanged (name, timings, night level, WiFi); `GET /api/v1/networks` with
   the token lists the home network (about 7 s the first time); the Settings section of its page shows the
   picker with the home network preselected.
3. Still to check once, on the bench or the garage: unplug the board's power and see it offline in the
   platform within 90 s (skipped on the bench in T037).

## Next

1. Phone checks of the setup page (above).
2. Night threshold from the logged data (above).
3. Deploy the platform on the user's server: release `platform-v1.1.0` after PR #65 is merged; the package for
   the NAS is in `~/nexus-deploy/` (the user fills `SITE_URL`, `DEVICE_BASE_URL`, SMTP). Later the Home Assistant
   gateway.

## Bench tests with jumpers (still open: WiFi loss, one event per touch with a real button)

| Pin | Function | Idle | Active |
|-----|----------|------|--------|
| 9 | Button | leave open | touch to **GND** = pressed |
| 11 | Door sensor | leave open = not closed | jumper to **GND** = door closed |
| A0 | Light level | jumper to GND = 0, bright (it floats if left open) | jumper to **5V** = 1023, dark |

Pins 2 (light relay) and 3 (door relay) are outputs: measure them, never jumper them to 5V or GND.

| Check | Action | Expected |
|-------|--------|----------|
| No double presses | several touches, more than 1.2 s apart | exactly one event per touch |
| WiFi loss | switch the router/AP off for a minute | the button still pulses the relay; `wifi_down` / `wifi_up` in the log |
