# Next session

Hand-off updated on 2026-12-19. Read [NOTES.md](NOTES.md) first for the full context and decisions.
The user wants answers in Spanish (code and repository text in English).

## Where we are

- **Garage board** (`garage-3562d4`, `http://10.1.3.103/`): in production with the new wiring, runs **2.1.0**
  (release `garage-v2.1.0`, updated by Claude at the user's request on 2026-12-18; settings unchanged, `hub_url`
  empty: push off until a platform with an IPv4 `DEVICE_BASE_URL` is deployed). Installation checks: NOTES,
  "Garage installation".
- **Bench board** (`garage-33ad84`, `/dev/ttyACM0`, `http://10.1.3.114/`, DHCP): nothing wired, A0 floating
  (~200). Door commands can be tested freely. Runs **2.2.0** from the `feat/wifi-network-picker` branch (network
  picker, all checks done on 2026-12-19, phone included), on the home network, `hub_url` empty (cleared for
  the T041 polling check).
- Updates: from the platform (`platform/`, the Firmware section of a device's page), `tools/update.sh <ip>` over the
  network (token from `$GARAGE_TOKEN` or asked), or USB for the bench. The platform's update was checked
  on the bench board on 2026-12-03 (2.0.6 → test build → 2.0.6), after a fix: the WiFi module needs the
  download's `Content-Length` header spelled exactly so (README, "Limits of the WiFi module firmware").
- **Light level logger**: `build/lightlog/log_light.sh` (every 30 s) writes `build/lightlog/light.csv`, in the
  container `garage-lightlog` (`--restart unless-stopped`), but only while this computer is on: on 2026-12-18 it
  had no midday data; on 2026-12-19 it has a full day (numbers in "Next"). Decide the night level with the
  user (700 now; higher = darker) and set it from the web, or use the platform's history once deployed.
  Then `docker rm -f garage-lightlog`.
- `firmware/secrets.h` is no longer used; the git-ignored file may still exist with old credentials: do not
  print it.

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

1. Night threshold from the logged data (above): on 2026-12-19 the logger has a full day (door closed, light
   off): 1023 at night, about 900 at 11 h, 550-720 from 12 to 15 h, 826 at 16 h, 930-950 at 17-18 h.
2. Deploy the platform on the user's server: release `platform-v1.1.0` after PR #65 is merged; the package for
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
