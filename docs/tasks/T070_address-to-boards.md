# T070 — A new address reaches the boards and proves itself

**Plan**: docs/plans/settings-page.md, "Changing the address for the boards" (read it whole) · **Depends on**: T069

## Context
After T069 an admin can save a new address, but boards only get it after a restart, and a wrong one is dangerous: a firmware update from it
can hang a board until its power is cut, and each push carries the board's token.

## Objective
A saved address is written on every board that pushes here, is confirmed only by a push that arrives through it, and no board is updated from an
address that has not been confirmed.

## Step 1 — The URL
`push_url(network)`: revision 0 → today's `http://<address>/api/devices/push/<instance>`; otherwise `http://<address>/r/<revision>/api/devices/push/<instance>`.
Second route `POST /r/{revision}/api/devices/push/{instance}` with the same handler, registered in `main.py` before `mount_spa`, outside the
OpenAPI prefix rules of `/api` but with the same limits, body cap and error envelope. `is_own` stays as it is (it looks at the end of the URL).

## Step 2 — Confirming
In the push handler, right after `_authenticate` and the device's rate limit and before any 202: when the revision equals the stored one and the
device's `hub_confirmed` differs, store it (committed on its own, so that no later branch loses it). Any other revision is not recorded.
`confirmed(device, network)`: revision 0, or `hub_confirmed == revision`.

## Step 3 — Writing it (`provision.py`, `poller.py`)
Per device, in memory in its poller (the platform is one process): the pause, the `invalid_hub_url` stop, `unconfirmed_since`, and whether the
`""` step was done. **A new revision clears all four.**
- `PATCH` with an address wakes every poller after its commit.
- `_provision_due` also when `hub_evaluated != revision`. `hub_evaluated` is set to the revision read before contacting the board, once the
  board has answered (written, already right, elsewhere). Boards that push elsewhere then follow today's rules.
- Failures and the re-check of an unconfirmed board share the pause: 5 s, doubled up to 300 s. `400 invalid_hub_url` stops until the revision
  changes; every other error is temporary. The first write on a new board at revision 0 is retried the same way, apart from today's
  `provisioned` flag. Only the first failure of a run adds a `DeviceCommand`.
- The re-check reads the board's settings: taken by another platform → `elsewhere`; another URL of ours → write.
- **The `""` step**, for a board that already holds the current URL and is quiet (removed and added again): only when the board reports `ok`, is
  unconfirmed and the revision is not 0: write `""`, then the URL on the next read. **Once per revision**: a board that fails retries by itself,
  and each write costs flash and an entry of the board's 64-entry log. A take-over may do it again.
- `interval()`: `poll_interval_s` while a board that should push here is unconfirmed; `poll_once` loads the network settings with the device and
  passes them (`interval(device, config)`).
- Emptying the address (a revision other than 0): boards whose `hub_url` is this platform's get `""`, with the same pauses; target `none`;
  nothing to confirm. At revision 0 nothing is written.
- `take_over` uses the same write and clears the four values.
- A push that arrives with a body that does not say `ok` (the board writes it before knowing the result) is stored and wakes the poller, so
  that a stale `failing` does not last until the next heartbeat.

## Step 4 — Updates
`updates.start`, with the address and the device row read together, after `BASE_URL_MISSING`:
- A board that should push here, `push_capable` **and** (target `own` **or** `hub_evaluated != revision`): 409 `device_base_url_unconfirmed`
  when it is unconfirmed or reports 3 or more failed pushes in a row. One failed push is normal and refuses nothing.
- A board that cannot confirm (no push, or `elsewhere`): allowed at revision 0 or when any device has confirmed the revision; otherwise the same
  409 unless `UpdateIn.unconfirmed_address` is true.
- An imported address that is a name (always revision 0): as in 1.4.0, no new check.

## Step 5 — What the page shows
- `GET /api/settings/devices` gains `boards`: `[{id, name, status}]`. The first that applies:
  1. `offline`
  2. `off`: no usable address (`push_blocked`)
  3. `polled`: firmware that cannot push
  4. `refused`: the board refuses the stored token
  5. `elsewhere`
  6. `failing`: 3 failed pushes in a row, or unconfirmed for 30 s or more since `unconfirmed_since` (first read online and unconfirmed)
  7. `checking`: unconfirmed for less, or not read yet
  8. `sending`
- `GET /api/system/status`: `devices.push_failing`, the number of `failing` ones, for everybody; `devices.push` counts only confirmed boards.
- `DeviceOut.push_confirmed`.

## DoD
1. Ruff clean, full backend suite green, changed files 100 % covered.
2. A test for each of these, on the real handler and poller code: a push with the old revision between the save and the write; a lost answer,
   then going back to the first address; a new revision while the pause is long; a first push answered 202 (update running; `suspect` state); a board taken by another platform while
   unconfirmed; a refused token fixed later; `invalid_hub_url` stops and a new save starts again; two saves in a row while the board answers; a
   board removed and added again; a take-over; emptying, with a board of another platform left alone; an upgrade at revision 0 that sends no
   write, also with no address in `.env`; downgrade and upgrade with a board that holds an old revision; pauses that grow; an `elsewhere` board not asked on every read.
3. Tests of the update check: each row of step 4, one failed push that refuses nothing, and that a running update keeps its URL. A test per status of
   step 5, in its order; an emptied address leaves no problem on show.
4. The longest URL (75 characters) fits the firmware's 95: `test/garage_test.cpp` already has a case of 95; a backend test keeps ours under it.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | Lint and tests | ruff, pytest | `docs/tasks/evidence/T070/backend.txt` | all green |

## Files
| File | Action |
|------|--------|
| `platform/backend/app/devices/{push,provision,poller,network,network_router}.py`, `app/firmware/{updates,schemas}.py`, `app/devices/{schemas,router}.py`, `app/system.py`, `app/main.py` | Change |
| `platform/backend/tests/test_device_address.py` | New |
| `.claude/skills/{platform-api,platform-security,platform-backend}/SKILL.md` | The route, the codes, the rule |
