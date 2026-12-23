# T064 — Bench board and release preparation

**Plan**: docs/plans/board-time.md · **Depends on**: T065

## Context
No host test compiles `http.cpp` or the board's page, so the bench board (`garage-33ad84`, 10.2.3.114, `/dev/ttyACM0`) proves them. The
production board (`garage-3562d4`, 10.1.3.103) is **not** touched: the user updates it. Publishing any tag needs the user's OK.

## Objective
3.0.0 works on a real board with the real platform, and both releases are ready to publish.

## Step 1 — Set-up
Dev stack reachable from the LAN: `DEV_DEVICE_BASE_URL=http://<this computer's LAN IP>:18000` in `platform/.env` (local; undo it afterwards). Note
the bench board's settings before starting. If it does not answer, ask the user to plug it in.

## Step 2 — Checks
1. On 2.2.0: the platform shows "Firmware update needed" and its state. Update to 3.0.0 from the platform: completes, settings kept.
2. `make smoke ip=10.2.3.114`. Without a token only `/health` answers; `curl` with the token but no time after a restart, with the platform
   stopped, gives null dates.
3. The next platform read gives it the date: `time` within 2 s; `booted_at` and the first events right within 2 s.
4. A build with `-DBOOT_ID_COUNTER=1` over USB: ids `00000001`, `00000002`… across two restarts and a power cut, settings intact; then
   the normal build again. Three restarts: three different `boot_id`, each restart seen once, no repeated events (count by `boot` and `seq` in the database).
5. A late header: during a WiFi scan (`GET /networks`), the platform's reads do not set the clock back.
6. The board's page, with the platform stopped and after a restart: asks for the token, and the board then has a date.
7. Load, as T031: 5 min of light commands, page loads and platform reads: no watchdog reset, no 5xx. `GET /log` with 64 entries is
   complete JSON in 20 reads out of 20.
8. Platform stopped for 30 min, with commands sent to the board meanwhile: afterwards the state is right and the events have their real
   times.

## Step 3 — Release notes
`garage-v3.0.0`: every endpoint needs the token, needs platform 1.3.0 **first**. `platform-v1.3.0`: order of deployment, how to go back
(1.2.x needs the boards on 2.2.0). Move the Unreleased entries to 1.3.0 in `platform/CHANGELOG.md`, as commit 4fd4a98 did. Steps for the user in
`NEXT_SESSION.md`: platform on the NAS, bench, production, and what to look at the next morning.

## Constraints (from the refutation; they win over the steps above)
- Check 5 is done with `curl`, not by waiting for a scan to coincide with a read, and with the platform stopped: one header 5 s old does not move
  `time`; two in a row do; a correct one restores it.
- `make update ip=10.2.3.114` (3.0.0 → 3.0.0) completes: `tools/update.sh` changed and is one of the user's two ways to update production.
- `/health` in setup mode answers, checked with a `FORCE_SETUP` build or, if that needs hands on the board, listed for the user.
- If the bench board is registered on the NAS platform (1.2.x), it shows there as offline from this task until the NAS runs 1.3.0. Tell the user.

## DoD
1. All checks of Step 2 pass on the bench board, which ends with its original settings.
2. Release notes and the user's steps are written; no tag pushed.
3. **User**: production update, and the state and night events right the morning after.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Bench checks | Step 2 | `docs/tasks/evidence/T064/bench/` | one file per check, all pass |
| 2 | Settings restored | `GET /settings` before and after | `docs/tasks/evidence/T064/settings.txt` | equal, no token in the file |

## Files
| File | Action |
|------|--------|
| `devices/garage-iot-controller/{NOTES.md,NEXT_SESSION.md}` | Modify |
| `platform/CHANGELOG.md` | Modify |
