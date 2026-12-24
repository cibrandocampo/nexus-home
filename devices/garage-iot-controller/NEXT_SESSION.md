# Next session

Hand-off updated on 2026-12-24. Read [NOTES.md](NOTES.md) first for the full context and decisions.
The user wants answers in Spanish (code and repository text in English).

## Where we are

- **Firmware 3.0.0** (branch `feat/board-time`, plan `docs/plans/board-time.md`, not released): token on every endpoint, `/health`, dates from
  the clients' `Nexus-Time`, `boot_id`, `seq`. It goes with platform 1.3.0, which needs it to keep the history.
  **Order in production: the platform first, then the board** (1.3.0 can still read and update a 2.2.0 board; 1.2.x cannot
  read a 3.0.0 one). Steps in "Next".
- **Garage board** (`garage-3562d4`, `http://10.1.3.103/`): in production with the new wiring, runs **2.2.0**
  (release `garage-v2.2.0`, the WiFi network picker; updated by Claude at the user's request on 2026-12-21 with
  `make update`: settings unchanged, `GET /networks` lists the home network in 6.7 s). `hub_url` empty: push off
  until a platform with an IPv4 address for the boards is deployed. Installation checks: NOTES, "Garage installation".
- **Bench board** (`garage-33ad84`, `/dev/ttyACM0`, DHCP: `http://10.2.3.114/` on 2026-12-24): nothing wired, A0 floating
  (~200). Door commands can be tested freely. Runs **3.0.0** since 2026-12-24 (the checks of T064, in NOTES "Time and dates"), on the
  home network, with the settings and token it had, `hub_url` empty. A platform on 1.2.x shows it offline.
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

- Unplug a board's power and see it offline in the platform within 90 s (skipped on the bench in T037). With 3.0.0, on return: a new
  `boot_id`, and the events with their dates.
- `/health` in setup mode (jumper on the setup pin): it answers without a token.

## Next

1. **Release 3.0.0 with platform 1.3.0** (user), once the PR of `feat/board-time` is merged. In this order:
   1. Publish the GitHub **release** `platform-v1.3.0` on the merge commit (the tag alone builds no image), with the 1.3.0 section of
      `platform/CHANGELOG.md` as its text. Wait for its Platform run to end green: it publishes the images `1.3.0` and `stable`.
   2. On the NAS: dump the database (`platform/docs/configuration.md`, Backups), then `docker compose pull && docker compose up -d` (with
      `DOCKER_NEXUS_VERSION` on `stable` or `1.3.0`). **Check that the platform runs 1.3.0 before going on**: the garage board must
      show "Firmware update needed". It works as before, but its history pauses until step 4.
   3. Tag `garage-v3.0.0` on the same commit and push it. As soon as its workflow has published the release, put our text in it (the platform keeps
      the text it first reads):
      `gh release edit garage-v3.0.0 --notes-file devices/garage-iot-controller/release-notes/3.0.0.md`. In the platform: Firmware → Check GitHub.
   4. With the door closed and somebody near: device page → Firmware → install 3.0.0 (about a minute). It must end in "Installed 3.0.0", and the
      notice go away. `tools/update.sh 10.1.3.103 3.0.0` does the same from a computer, run from a checkout of
      `garage-v3.0.0`: the script builds the source it finds, its version argument is only the label.
   5. The board's own page now asks for the access token once per browser.
   6. The next morning: the state is the real one, and the night's events (light level, WiFi) are in the history with their times.

   To go back: 2.2.0 on the board first (device page → Firmware → install a version). Then the platform, **with the 1.3.0 image still in
   place**, because 1.2.0 does not start on the migrated database:
   `docker compose stop app && docker compose run --rm --entrypoint alembic app downgrade c41f6a8d2e57`; then `DOCKER_NEXUS_VERSION=1.2.0` in
   `.env` and `docker compose pull && docker compose up -d`.
2. Later: the platform's email settings, and the Home Assistant gateway.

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
