# T041 — Docs, bench checks and release prep for 2.2.0

**Plan**: docs/plans/wifi-network-picker.md · **Depends on**: T040

## Context
T038–T040 built the scan, the endpoint and the pickers. This task closes the feature: the checks that need a
real network switch, the platform, or a phone; the user-facing docs; and the hand-off for the release (the user
merges the PR and publishes the tag `garage-v2.2.0`; production is updated by the user, never by Claude).

Bench board `garage-33ad84` only. Docker via `sg docker -c "…"`. Browser scripts: the e2e runner image of T040.
Serial captures: T038's one-container command. The user has three WiFi networks reachable from this computer
(2026-12-17): ask for the second network's name and password with AskUserQuestion at Step 1; never write them
to the repository or evidence.

## Objective
The picker is proven end to end on the bench board (Claude) and on a phone (user); README, NOTES and
NEXT_SESSION describe 2.2.0; the release steps are written for the user.

## Step 1 — Network switch from Settings (Claude, bench board)
- Ask the user which second network to use (name, password, and confirmation it is routed to this computer).
- From the Settings picker (Playwright), choose it, type the password, save: the page shows the switching
  message. Find the board on its new address: ask the user for the address if the network is another subnet, or
  read it from the serial capture (`[net] connected, ip=`), then `GET /api/v1/info` and `/api/v1/log` show
  `wifi_changed`.
- Switch back the same way (home network, password from the user again or "Other network…" with it): second
  `wifi_changed`, the board back at its usual address.
- Recovery if it cannot be reached on the second network: `FORCE_SETUP` build over USB, then the user sets the
  home network from a phone on the setup page (Step 3 flow).

## Step 2 — Platform polling during a scan (Claude)
The platform polls only boards that do not push to it. Precondition: dev stack (`platform/`, `make dev-up`, see
`dev-workflow`) started with `DEV_DEVICE_BASE_URL=http://localhost:8000` in `platform/.env` (the file the
Makefile passes with `--env-file`; an **empty** value does not work: compose's `:-` default replaces it). A
non-IPv4 host makes push unavailable: the platform does not provision `hub_url` and keeps polling every 2 s.
Prove it before the scans: `GET /api/system/status` (as admin) says `push_ready: false` with
`device_base_url_not_ipv4`, and the backend log shows polls of the bench board every ~2 s. Clear the board's `hub_url` first if it holds the dev stack's address (`POST /settings {"hub_url":""}`).
Then three scans ≥ 15 s apart (`curl` with the token, each `age_s` 0–1). Record from the backend log and the
device's events: failed polls per scan, offline or not. Afterwards restore `.env` and note the board's
`hub_url` state in NEXT_SESSION.

## Step 3 — Phone checks (user)
Ask the user with AskUserQuestion, with these steps; record the answers in NOTES (no real SSIDs):
1. Claude flashes a `FORCE_SETUP` build on the bench board.
2. User joins the open network `garage-33ad84` from a phone and opens `http://192.168.4.1/` (or the address in the
   serial capture): the list shows the home network with bars and lock, preselected; an open network (if any)
   hides the password; "Other network…" shows the text field; with `SCAN_AGAIN`, "Scan again" refreshes the list
   **and the phone stays connected**.
3. User presses Save (same network and token; password empty keeps it), then Restart. Claude flashes the release
   build (`make upload`): the board rejoins the home network with its settings (`/info`, `/settings`).
4. Open network join: if the user has an open network (e.g. a phone hotspot without password) choose it in
   Settings and save: the board joins it (`wifi_changed`, the user reads the board's address on the LED matrix or
   the hotspot's client list); back to home: the user opens the board's page on the hotspot and picks the home
   network (or the Step 1 recovery). If none, record it as not checked.
- **If the phone drops during "Scan again"** (2): set `#define SCAN_AGAIN 0` in `firmware/config.h` (the button
  and `?scan=1` go away: `web_setup.h` and `scan.cpp` already depend on it), re-run `make test`, record it in
  NOTES and the README.

## Step 4 — Docs
- `README.md`: "First setup" step 3 describes the list ("pick your network; Other network… for a hidden one");
  the Settings paragraph mentions the picker; the API section (T039) consistent with what was measured here.
- `NOTES.md`: "To do" 11 marked `[x]` with the date and a summary; results of Steps 1–3; status line.
- `NEXT_SESSION.md`: bench board on 2.2.0; "Production update to 2.2.0 (the user does it)": after the PR is merged
  and the tag `garage-v2.2.0` published, update the garage board from the platform or `make update
  ip=10.1.3.103`; check `/info` 2.2.0, settings unchanged, `GET /api/v1/networks` with the token lists the home
  network. Remove "WiFi network picker" from "Next".
- `docs/tasks/INDEX.md`: statuses of T038–T041.

## DoD
1. `make test` passes.
2. Step 1: two `wifi_changed` in `/api/v1/log` evidence (or the recovery used, recorded).
3. Step 2: precondition proven (push not ready, 2 s polls in the log); failed polls per scan recorded in NOTES;
   README's blocking paragraph matches.
4. Step 3 answers in NOTES; bench board back on the release 2.2.0 build, `/info` says 2.2.0.
5. `grep -n "Other network" devices/garage-iot-controller/README.md` matches; NOTES "To do" 11 is `[x]`;
   NEXT_SESSION has the 2.2.0 production steps; INDEX lists T038–T041 completed.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Tests | `make test` | evidence/T041/test.log | exit 0 |
| 2 | Network switch | Playwright + `/api/v1/log` | evidence/T041/switch.log | two `wifi_changed` |
| 3 | Polling during scans | system status, backend log, curl | evidence/T041/polling.log | precondition + numbers |
| 4 | Phone checks | user answers | evidence/T041/phone.md | answers recorded |
| 5 | Docs | greps above | evidence/T041/docs.log | all found |

## Files
| File | Action |
|------|--------|
| devices/garage-iot-controller/README.md | Edit |
| devices/garage-iot-controller/NOTES.md | Edit |
| devices/garage-iot-controller/NEXT_SESSION.md | Edit |
| devices/garage-iot-controller/firmware/config.h | Edit only if the phone check fails (`SCAN_AGAIN`) |
| docs/tasks/INDEX.md | Edit |

## Execution evidence
**Date**: 2026-12-18
**Files**:
- `README.md` — "First setup" step 3 (list, Scan again, Other network…), Settings paragraph, new "Choosing the WiFi network" (password rules, fallback), blocking paragraph with the polling numbers, `web_picker.h` in the layout.
- `firmware/web_picker.h` — header comment points to "Choosing the WiFi network" (comment only).
- `NOTES.md` — To do 11 `[x]` with the bench results and what is still to do with the phone.
- `NEXT_SESSION.md` — boards' state (garage on 2.1.0, bench on 2.2.0), "Phone checks of the setup page" (pending), "Production update to 2.2.0", Next.
- `docs/tasks/INDEX.md` — statuses.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make test` | evidence/T041/test.log | PASS (exit 0) |
| 2 | Network switch from the Settings picker | evidence/T041/switch.log (+ serial lines, names redacted) | PASS: to the mesh's second WPA2 network (`POST /settings` answered `"result":"testing_wifi"`; serial `new network saved`), same IP, `wifi.ssid` the second network; back home `wifi.ssid` the home network; `/log`: 2 × `wifi_changed`. Also 2 × `wifi_change_failed` (two tries back with a wrong password from the user: back to the stored network after 60 s by itself) |
| 3 | Platform polling during scans | evidence/T041/polling.log | PASS: precondition `push_ready:false`, `device_base_url_not_ipv4`, `poll_interval_s` 2, board `hub_url` ""; three scans (`age_s` 0, 6.8-7.0 s): state 7.5 / 8.5 / 7.1 s old at most, never `online:false` (sampled every 0.5 s); 1.29 s mean between scans. `.env` restored, dev stack stopped |
| 4 | Phone checks | evidence/T041/phone.md | PASS on 2026-12-19 with the user: list, "Other network…", "Scan again" with the phone staying connected, Save + Restart keeping the settings and token, setup network gone in normal mode. Not checked by the user's choice: open network join, real WiFi drop after a scan |
| 5 | Docs | evidence/T041/docs.log | PASS: "Other network" in README, NOTES 11 `[x]`, NEXT_SESSION 2.2.0 steps, INDEX T038-T040 completed (T041 completed with this commit) |

### Decisions
- Polls are not logged one by one by the backend, so the polling check samples the device's `state_age_s` and
  `online` from `GET /api/devices/9` every 0.5 s instead of reading the log.
- The README's blocking paragraph now gives the measured numbers instead of "one or two failed polls".
- Phone checks (Step 3) done with the user on 2026-12-19: `SCAN_AGAIN` stays 1. Open networks stay selectable (user decision: the user will not use one, and chose not to block them in the firmware).
- QA observations from T038/T039 that need hardware the user controls (setup network left up after a restart,
  a real WiFi drop right after a scan) are in the NEXT_SESSION phone checks.

## QA — APPROVED (round 1)

**Date**: 2026-12-18

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Firmware host tests (`make test`, exit 0) | `docs/tasks/evidence/T041/qa/test.txt` | PASS |
| 2 | Firmware build (`make build`: tests + compile, `dist/garage-2.2.0.bin` 126056 bytes) | `docs/tasks/evidence/T041/qa/build.txt` | PASS |
| 3 | Simulator suite, contract against the edited README API section (`make test-simulator`: 158 passed, 99 %) | `docs/tasks/evidence/T041/qa/simulator.txt` | PASS |
| 4 | Bench board state: `/info` 2.2.0, mode normal; `hub_url` ""; `GET /networks` 200 in 6.85 s, `age_s` 0, 3 networks | `docs/tasks/evidence/T041/qa/bench.txt` | PASS |
| 5 | Step 1, two `wifi_changed` (DoD 2): the board was reflashed since (FORCE_SETUP, then release), so its RAM log now holds only `boot`/`door_open`/`wifi_up`; QA may not switch the network. Implementer's `switch.log` and serial lines read and consistent (2 × `wifi_changed`, 2 × `wifi_change_failed`, back on the home network) | `docs/tasks/evidence/T041/qa/bench.txt`, `docs/tasks/evidence/T041/switch.log` | NEEDS USER (not re-executable under QA constraints) |
| 6 | Step 2 polling (DoD 3): precondition and samples read (`push_ready:false`, `device_base_url_not_ipv4`, 2 s sawtooth, peaks 7.5/8.5/7.1 s, always online); README blocking paragraph matches and its "three failed polls" matches `poll_offline_after` default 3 (`platform/backend/app/core/config.py:77`); `platform/.env` has no `DEV_DEVICE_BASE_URL`, no dev stack running | `docs/tasks/evidence/T041/polling.log`, `docs/tasks/evidence/T041/qa/simulator.txt` | PASS |
| 7 | Step 3 phone checks (DoD 4) | `docs/tasks/evidence/T041/phone.md` | NEEDS USER |
| 8 | Docs greps (DoD 5) and no real network names: none of the 3 scanned SSIDs appears in the working-tree diff, the branch diff or the evidence | `docs/tasks/evidence/T041/qa/docs.txt` | PASS |
| 9 | Docs vs code: password rules in "Choosing the WiFi network" match `web_picker.h` (`k.check`, `k.body`) and `http.cpp:276-282`; Settings scan pause matches `web.h:256`; "Scan again" gated by `SCAN_AGAIN` (`web_setup.h:47,89`) | code read | PASS |

### Observations        (non-blocking)
- Execution evidence row 2 reads "to the mesh's second WPA2 network `testing_wifi`": `testing_wifi` is the
  `POST /settings` result code, not a network name. Reword it before commit so nobody takes it for an SSID.
- DoD 4 (phone checks) is still open, so T041 is not fully done: keep the status honest (e.g. "Completed,
  phone checks pending" or leave the task open) and make sure the PR description lists the pending phone checks.
  NOTES "To do" 11 is `[x]` but says what is still to do: acceptable.
- `firmware/web_picker.h` was not in the task's Files list; the change is a comment pointer to the new README
  section, justified.
- NEXT_SESSION also updates the light-logger, production-board (2.1.0) and platform deployment lines; hand-off
  upkeep, not verified against the production board (QA does not touch it).
- NEXT_SESSION phone step 1 could use `make upload flags=-DFORCE_SETUP=1` (the Makefile supports it) instead
  of pointing to T038's one-container command, if no serial capture is needed.
- Platform backend/frontend suites not run: the branch touches nothing under `platform/`; the only coupling
  (the simulator's README contract) was run.
