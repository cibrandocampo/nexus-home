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

## Execution evidence
**Date**: 2026-12-24
| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | ruff check, ruff format, full suite in 4 shards | `T070/backend.txt` | clean, 1218 passed |

### Decisions
- What is remembered per board and its status live in a new module, `app/devices/link.py`.
- The `""` step is skipped when this process has written the URL for the revision: that board pushes by itself, so a wrong address costs one write.
- `device_base_url_unconfirmed` carries `can_accept`: true only for a board that cannot prove the address, the one case `unconfirmed_address` skips.
- A restart of the board tries again at once, also after `invalid_hub_url`: once per restart.
- A board that points here but says that its push is `off` shows `checking`, then `failing`.

## QA — RETURNED (round 1)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | ruff check and format | `docs/tasks/evidence/T070/qa/lint.txt` | PASS |
| 2 | Tests of the touched areas (235) | `docs/tasks/evidence/T070/qa/targeted.txt` | PASS |
| 3 | Full backend suite, 1218 | `docs/tasks/evidence/T070/qa/full-backend.txt` | PASS |
| 4 | Coverage: every file of this task 100 % | `docs/tasks/evidence/T070/qa/coverage.txt` | PASS |
| 5 | Firmware host tests; simulator lint and 186 tests | `docs/tasks/evidence/T070/qa/{firmware,simulator}.txt` | PASS |
| 6 | Frontend lint and 517 tests | `docs/tasks/evidence/T070/qa/frontend.txt` | PASS |
| 7 | Production image; end to end, 62 tests | `docs/tasks/evidence/T070/qa/{image-build,e2e}.txt` | PASS |
| 8 | Real app and simulator: good, wrong (nothing there; a server that answers 200 to all), corrected and emptied address; updates refused, then installed | `docs/tasks/evidence/T070/qa/{live,live-commands}.txt` | PASS |
| 9 | A push that arrives during the `""` step | `docs/tasks/evidence/T070/qa/probe-races.txt` (`test_probe.py`, PROBE1) | FAIL (B1) |
| 10 | A save while a poll is reading the board | `probe-races.txt` (PROBE2), `live-race.txt`, `live-race2.txt` | FAIL (B2) |

### Blockers
- **B1**: `app/devices/provision.py` `_apply` (the `""` step) with `poller.py` `_provision_due` — a board can be left with an empty `hub_url` and nothing
  writes it back. A push through the current URL that is authenticated after `db.refresh(device)` and before the board takes the `""` confirms the
  device; `entry.settled()` then clears `tries`, so on later reads the device is `own`, evaluated and confirmed, and `_provision_due` is false.
  Expected (step 3): `""`, "then the URL on the next read". Found: 40 simulated minutes later the board's `hub_url` is still `""` and its status `failing`;
  only a restart of the board or of the platform, a take-over or a new save writes it. Reproduced on the real handler and poller code with the push placed in that gap; not seen
  in 210 double saves on the live stack. The write-back must be due whether or not the board is confirmed. Needs a test.
- **B2**: `app/devices/poller.py` `poll_once` — `link.seen(device, config)` uses the settings loaded before the board was read, while `provision()` loads
  them again. With a save in between, `provision` writes the new URL and sets `written` on the new revision's `Link`; `seen` then replaces that `Link` with one of the old
  revision, and the next poll starts a new one with `written=False`. It takes the board for a quiet one and writes `""` and the URL again: three writes for one
  address, against the rule that the `""` step is only for a board that already held the URL (and the decision "skipped when this process has
  written the URL"). It also opens the gap of B1 just when the board is pushing to its new URL. Reproduced in a test and on the live stack (repeated URLs with a `""` between them).
  Needs a test.

### Observations
- `test_two_saves_while_the_board_answers` saves inside `_write`, after `provision` has loaded the settings, so it does not cover B2.
- `docs/configuration.md` and `deployment.md` still describe `DEVICE_BASE_URL` as read: planned for T073.
- Not covered here: the firmware was not compiled (no change under `devices/`), and no real board was used (T073).

## Fixes after round 1

- **B1**: the link remembers that the URL was taken off to be written again (`emptied`, set before the write); while it does, the next read
  provisions, confirmed or not. `test_a_board_confirmed_while_its_url_is_taken_off_gets_it_back`.
- **B2**: `link()` never replaces a newer revision's memory when asked with an older one: a read that started before the save leaves it alone.
  `test_a_save_while_a_poll_reads_the_board_writes_once`.
- Both tests fail on the code of round 1. Backend suite after the fixes: 1216 passed on the tree with T071 and T072, which removes some tests.

## QA — RETURNED (round 2)

**Date**: 2026-12-24. Evidence in `docs/tasks/evidence/T070/qa/round2/`.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1 of round 1: the URL is written back; also with the answer to `""` lost, the write-back failing for a while, the board offline or its settings unreadable, a new save, an emptied address | `probes.txt`, `test_probe.py` | PASS |
| 2 | B2 of round 1: one write per address | `probes.txt`; `live-race.txt` (120 double saves on the live stack: no `""` written; it was 86 in 210) | PASS |
| 3 | The two new tests fail without their fix | `mutants.txt` | PASS |
| 4 | ruff check and format | `lint.txt` | PASS |
| 5 | Full backend suite, 1220 | `full-backend.txt` | PASS |
| 6 | Live: 25 times removed and added again, a wrong address, corrected, emptied | `live-race.txt`, `live-server-errors.txt` | PASS |
| 7 | End to end, 62 tests | `e2e.txt` | PASS |
| 8 | Changed files 100 % covered (DoD 1) | `coverage.txt`, `line167.txt` | FAIL (B3) |

Firmware, simulator and frontend: no change since round 1, not run again.

### Blockers
- **B3**: `app/devices/poller.py:166-167` (`own` and not confirmed: due) — no test reaches it since the fix of B1 (`entry.tries or entry.emptied` answers
  first). Expected: 100 % (DoD 1; it was in round 1). Found: with both lines deleted, the 171 tests of address, provisioning, push and poller still pass.
  The lines are needed: after a take-over whose write fails on an unconfirmed board, `take_over` has forgotten the pauses, and without them the board is left
  with an empty `hub_url` (`test_probe_line167_failed_take_over_unconfirmed` passes with them, fails without). Add that test, or make the lines
  unnecessary and remove them (next point).

### Observations
- A take-over whose write fails, made in the gap of B1 (the board confirmed while its URL is off, before the next read), still leaves the board with an empty `hub_url`:
  `take_over` forgets `emptied` and records no try (`test_probe_a_failed_take_over_in_the_gap`). Not a blocker: it needs a race of milliseconds, a click within one
  poll and a failed write, and the admin gets an error and can press again. `entry.again()` when the write of `take_over` fails should solve it
  and B3 together.

## Fixes after round 2

- **B3**, as QA suggested: a take-over that fails leaves its pause (`entry.again()`), so the poller sees to the board, confirmed or not. The two
  lines of `_provision_due` are gone: nothing needs them now. `test_a_failed_take_over_is_seen_to_by_the_poller` (both cases) fails without it.

## QA — APPROVED (round 3)

**Date**: 2026-12-24. Evidence in `docs/tasks/evidence/T070/qa/round3/`.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B3: every file of this task 100 % covered by the whole suite | `coverage.txt` | PASS |
| 2 | Its test fails, in both cases, without `entry.again()` in `take_over` | `restart-and-mutant.txt` | PASS |
| 3 | No unconfirmed board without a next try: 40 random sequences of 45 steps (saves, polls, pushes, failed and lost writes, offline, take-overs, another platform, restarts), checked after each step | `probes.txt`, `test_probe3.py` | PASS, but see the observation |
| 4 | Probes of rounds 1 and 2, with the failed take-over in the gap of B1 | `probes.txt` | PASS |
| 5 | ruff check and format | `lint.txt` | PASS |
| 6 | Full backend suite, 1222 | `full-backend.txt` | PASS |

End to end, live stack, firmware, simulator and frontend: not run again; the change is internal to a failed take-over and the poller's triggers.

### Blockers
None.

### Observations
- One case is left without a next try since the two lines were removed: `poll_once` sets `self.provisioned = True` before `provision()`. If that raises something other than
  `DeviceError` or `AppError` (a database error) on the first read after the platform restarts, a board already evaluated and not confirmed is not looked at again until it or
  the platform restarts, or a new save or take-over (`test_probe_unexpected_error_on_the_first_read_after_a_restart`). Not a blocker: it needs a database failure within
  milliseconds of a query that worked, right after a restart, and the board's own next push still confirms it. Setting `provisioned` after `provision()` returns fixes it; the
  address, provisioning and poller tests pass with that change.
- `app/core/config.py:125-126` is not covered; it is older code that this task does not touch.
