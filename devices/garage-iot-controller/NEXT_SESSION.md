# Next session

Hand-off updated on 2026-12-24. Read [NOTES.md](NOTES.md) first for the full context and decisions.
The user wants answers in Spanish (code and repository text in English).

## Where we are

- **Firmware 3.0.0** (branch `feat/board-time`, plan `docs/plans/board-time.md`, not released): token on every endpoint, `/health`, dates from
  the clients' `Nexus-Time`, `boot_id`, `seq`. It goes with platform 1.3.0, which needs it to keep the history.
  **Order in production: the platform first, then the board** (1.3.0 can still read and update a 2.2.0 board; 1.2.x cannot
  read a 3.0.0 one).

- **Garage board** (`garage-3562d4`, `http://10.1.3.103/`): in production with the new wiring, runs **2.2.0**
  (release `garage-v2.2.0`, the WiFi network picker; updated by Claude at the user's request on 2026-12-21 with
  `make update`: settings unchanged, `GET /networks` lists the home network in 6.7 s). `hub_url` empty: push off
  until a platform with an IPv4 `DEVICE_BASE_URL` is deployed. Installation checks: NOTES, "Garage installation".
- **Bench board** (`garage-33ad84`, `/dev/ttyACM0`, DHCP: `http://10.2.3.114/` on 2026-12-24): nothing wired, A0 floating
  (~200). Door commands can be tested freely. Runs **2.2.0** (the picker's checks, phone included, done on
  2026-12-19), on the home network, `hub_url` empty (cleared for the T041 polling check).
- Updates: from the platform (`platform/`, the Firmware section of a device's page), `tools/update.sh <ip>` over the
  network (token from `$GARAGE_TOKEN` or asked), or USB for the bench. The platform's update was checked
  on the bench board on 2026-12-03 (2.0.6 → test build → 2.0.6), after a fix: the WiFi module needs the
  download's `Content-Length` header spelled exactly so (README, "Limits of the WiFi module firmware").
- **Night level**: 950 since 2026-12-21, chosen by the user from a day of logged data (2026-12-19, door closed,
  light off: 1023 at night, about 900 at 11 h, 550-720 from 12 to 15 h, 826 at 16 h, 930-950 at 17-18 h). The
  logger container was removed; `build/lightlog/light.csv` keeps the data.
- `firmware/secrets.h` is no longer used; the git-ignored file may still exist with old credentials: do not
  print it.

## Still to check once

- Unplug a board's power and see it offline in the platform within 90 s (skipped on the bench in T037).

## Next

1. Deploy the platform on the user's NAS: image `platform-v1.1.0` (its release is redone on the commit that
   fixes the end-to-end suite, see the platform's fix PR); the package is in `~/nexus-deploy/`, `.env` filled in
   on 2026-12-21 (LAN only over plain HTTP, no email yet). Later the Home Assistant gateway.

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
