# Next session

Hand-off updated on 2026-12-16. Read [NOTES.md](NOTES.md) first for the full context and decisions.
The user wants answers in Spanish (code and repository text in English).

## Where we are

- **Garage board** (`garage-3562d4`, `http://10.1.3.103/`): in production with the new wiring, runs 2.0.6
  (release `garage-v2.0.6`). Installation checks: NOTES, "Garage installation".
- **Bench board** (`garage-33ad84`, `/dev/ttyACM0`, `http://10.1.3.114/`, DHCP): nothing wired, A0 floating
  (~200). Door commands can be tested freely. Runs 2.1.0 (the state push, checked there on 2026-12-15; `hub_url`
  empty when the dev stack is down: the dev platform sets it to its Docker-internal address, which the board
  cannot reach, until T037 points `DEV_DEVICE_BASE_URL` at this computer).
- Updates: from the platform (`platform/`, the Firmware section of a device's page), `tools/update.sh <ip>` over the
  network (token from `$GARAGE_TOKEN` or asked), or USB for the bench. The platform's update was checked
  on the bench board on 2026-12-03 (2.0.6 → test build → 2.0.6), after a fix: the WiFi module needs the
  download's `Content-Length` header spelled exactly so (README, "Limits of the WiFi module firmware").
- **Light level logger**: `build/lightlog/log_light.sh` (every 30 s) writes `build/lightlog/light.csv`. The
  first run (host shell) died after two hours on 2026-11-19, with no midday data; restarted on 2026-12-17 in the
  container `garage-lightlog` (`--restart unless-stopped`). In a few days: read the midday level with the door
  closed and adjust the night level (700 now) from the web. Then `docker rm -f garage-lightlog`.
- `firmware/secrets.h` is no longer used; the git-ignored file may still exist with old credentials: do not
  print it.

## Production update to 2.1.0 (the user does it)

After the phase B pull request is merged and the user has published the tag `garage-v2.1.0`:

1. Platform first (its image from that merge, `DEVICE_BASE_URL` an IPv4 address): a 2.1.0 board on an
   older platform, or with `DEVICE_BASE_URL` empty or a hostname, simply keeps being polled.
2. Update the garage board: from the platform (the device's Firmware section, "Install 2.1.0") or
   `make update ip=10.1.3.103`. No way back to 2.0.x without the setup page or USB (README, "Stored
   settings"): try nothing older on it.
3. Check: same settings (name, timings, night level, WiFi); `/info` says 2.1.0 and `push: true`; the device
   page says "Push (heartbeat every 60 s)" within a minute; a light toggle from the board's own page shows
   in the platform at once.
4. Still to check once, on the bench or the garage: unplug the board's power and see it offline in the
   platform within 90 s (skipped on the bench in T037).

## Next

1. Night threshold from the logged data (above).
2. WiFi network picker (NOTES, To do 11).
3. Deploy the platform on the user's server (`platform/docs/deployment.md`), later the Home Assistant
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
