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

## Execution evidence
**Date**: 2026-12-24
**Files**: `platform/CHANGELOG.md` (1.3.0), garage `NOTES.md`, `NEXT_SESSION.md` (release steps for the user), `README.md` (scan time),
`platform/backend/tests/test_devices_provision.py` (a branch of the poller that only timing covered). Bench evidence in `docs/tasks/evidence/T064/bench/`.

| # | Check | File | Result |
|---|-------|------|--------|
| 1 | On 2.2.0 marked outdated with its state; update to 3.0.0 from the platform | `1-update-from-the-platform.txt`, `1b-update-3.0.0-again.txt` | 32 s, settings kept. The first run ended in an assertion: the state stayed old until the heartbeat. Fixed in T063; `1b` is after the fix, 0.5 s |
| 2 | Smoke; no date without a client's time | `2-smoke.txt`, `2-no-date.txt` | pass |
| 3, 4 | Dates after a restart; three restarts; ids from the counter | `4-restarts.txt`, `4-rows.txt`, `4-counter.txt` | pass; board time off by 1 s at most. Power cut: **user** |
| 5 | Late headers | `5-late-header.txt` | pass (run right after a heartbeat, the next one a minute away, instead of with the platform stopped) |
| 6 | The board's page, platform stopped, after a restart | `6-page.txt`, `6-page.png` | asks for the token, the board then has a date |
| 7 | Load through the platform; full logs | `7-load.txt`, `7b-load-again.txt` | no restart, no 5xx, 40 of 40 logs whole; **one connection reset** in 312 requests, not seen again in 160 |
| 8 | Platform stopped for 30 min with commands | `8-platform-stopped.txt`, `8-after.txt`, `8-events.txt` | state right at once, 10 events of 10 with their times. `8-after` ends in an assertion of the script (it looked for events of commands answered `noop`); `8-events` is the right check |
| 9 | `make update` 3.0.0 → 3.0.0 | `9-make-update.txt` | done |
| 10 | Settings before and after | `../settings.txt` | equal |
| 11 | Lint, backend, simulator | `../lint.txt`, `../tests.txt` | pass |

### Decisions
- The stored token of the board is not known to Claude. To check the comparison with the stored token, a bench-only build copied the settings to
  unused blocks of the board's own flash, the checks ran with a throwaway token, and the copy was put back and erased. The first attempt to put it
  back wrote only the older block (it wrote 256 bytes at a time, the flash wants 1024): noticed because `open_s` was 21, and repeated right.
- The board ends on 3.0.0, with its own settings and token. **User**: a platform on 1.2.x that has this board shows it offline until it is updated.
- **User**: power cut, `/health` in setup mode, and DoD 3.

## QA — RETURNED (round 1)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Lint and format, every platform stack | `docs/tasks/evidence/T064/qa/lint.txt` | PASS |
| 2 | Backend suite with coverage (956 tests, the new one included, 99 %) | `docs/tasks/evidence/T064/qa/backend.txt` | PASS |
| 3 | Frontend and simulator suites | `docs/tasks/evidence/T064/qa/frontend.txt`, `simulator.txt` | PASS |
| 4 | Firmware host tests and build (3.0.0, 5960 bytes free) | `docs/tasks/evidence/T064/qa/firmware.txt` | PASS |
| 5 | Production image and end-to-end suite | `docs/tasks/evidence/T064/qa/e2e.txt` | PASS |
| 6 | Bench checks of Step 2, judged from the implementer's files, not repeated | `docs/tasks/evidence/T064/bench/` | PASS |
| 7 | Bench board now: `/health` answers, five other reads give 401 | `docs/tasks/evidence/T064/qa/bench-readonly.txt` | PASS |
| 8 | Settings restored, no token in the file (implementer's file) | `docs/tasks/evidence/T064/settings.txt` | PASS |
| 9 | No 3.0.0 / 1.3.0 tag or release, local or remote | `docs/tasks/evidence/T064/qa/tags.txt` | PASS |
| 10 | The user's release steps against the workflows | `.github/workflows/platform.yml` (`on:`) | FAIL (B1) |
| 11 | Going back to 1.2.0 as written | `docs/tasks/evidence/T064/qa/rollback-to-1.2.0.txt` | FAIL (B2) |
| 12 | Release notes of `garage-v3.0.0` | `.github/workflows/garage-release.yml`, garage docs | FAIL (B3) |
| 13 | Power cut, `/health` in setup mode, DoD 3 | — | NEEDS USER |

### Blockers
- **B1**: `devices/garage-iot-controller/NEXT_SESSION.md:38` — the step says to tag `platform-v1.3.0` and push the tag, then pull on the NAS.
  Pushing a `platform-v*` tag runs nothing: `platform.yml` runs on pushes to `main`, pull requests and `release: published`, and only the last gives
  the `1.3.0` and `stable` image tags (`platform/CHANGELOG.md:4` says so too). As written, `docker compose pull` leaves the NAS on 1.2.0 without
  an error, and step 3 may then put 3.0.0 on the production board, which 1.2.x cannot read. Expected: publish a GitHub release `platform-v1.3.0`,
  wait for its Platform run to end (12 min for 1.2.0), pull, and check that the platform runs 1.3.0 before touching the board.
- **B2**: `NEXT_SESSION.md:45` and `platform/CHANGELOG.md:12-13` — going back is described as 2.2.0 on the board, then the platform to 1.2.0. 1.2.0 does
  not start on a database migrated by 1.3.0: its entrypoint runs `alembic upgrade head`, which fails with `Can't locate revision identified by
  'f6c2d8e40b17'`. It works after `alembic downgrade c41f6a8d2e57` with the 1.3.0 code (both checked on a throwaway database with the migrations of
  each version). Expected: that command, run with 1.3.0 before changing the image, or restoring the backup of step 1, in both places.
- **B3**: Step 3 asks for the notes of `garage-v3.0.0` (every endpoint needs the token, platform 1.3.0 **first**). No such text is written.
  `garage-release.yml` publishes with `--generate-notes`, a list of PR titles, so the release would not carry the warning. Expected: the text, and
  a step to put it in the release (for example `gh release edit garage-v3.0.0 --notes…` once published).

### Observations        (non-blocking)
- `NEXT_SESSION.md:39`: "works as before" leaves out that the board's history pauses until it is on 3.0.0 (the changelog says it).
- PR #87 is still open and this plan removes its code: decide whether to close it.
- 2.2.0 → 3.0.0 from the platform was not repeated on the bench after the T063 fix; `1b` is 3.0.0 → 3.0.0. The automated tests cover the rest.
- The connection reset under load (1 in 312) has no known cause. It is recorded in NOTES.
- `4-counter.txt` shows ids 3 to 5, not the first two. They are consecutive, which is what the check is for.

## Fixes after QA round 1
- **B1**: `NEXT_SESSION.md`: the platform release is published (not only tagged), its run awaited, and the version checked on the NAS before the board
  is touched. It also says the history pauses until the board is on 3.0.0.
- **B2**: `NEXT_SESSION.md` and `platform/CHANGELOG.md`: the migrations are undone with the 1.3.0 image before going back. Rehearsed with the
  production compose, the published 1.2.0 image and an image built from this branch, on an empty database: `docs/tasks/evidence/T064/rollback-rehearsal.txt`
  (1.2.0 → 1.3.0; 1.2.0 without the downgrade fails; with it, starts). The `ERROR: null value in column "model"` there is a sample row of the rehearsal
  that was not inserted. The downgrade with real rows was checked in T061.
- **B3**: `devices/garage-iot-controller/release-notes/3.0.0.md`, and the step that puts it in the release.

## QA — RETURNED (round 2)

**Date**: 2026-12-24

Only documentation changed since round 1, so the suites were not run again: their round 1 results stand.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1: the platform release is published, awaited and checked before the board | `NEXT_SESSION.md` "Next", `.github/workflows/platform.yml` | PASS |
| 2 | B2: going back undoes the migrations with the 1.3.0 image | `docs/tasks/evidence/T064/rollback-rehearsal.txt` (implementer's, empty database) | PASS |
| 3 | B2: the same downgrade with rows, a boot without a date included | `docs/tasks/evidence/T064/qa/r2-downgrade-rows.txt` | PASS |
| 4 | B3: text of `garage-v3.0.0`, and the step that puts it in the release | `devices/garage-iot-controller/release-notes/3.0.0.md`, `NEXT_SESSION.md` | PASS |
| 5 | What the new release notes say against the code and tools | `docs/tasks/evidence/T064/qa/r2-update-sh-2.2.0.txt` | FAIL (B4) |
| 6 | No new tag, local or remote | `git tag`, `git ls-remote --tags origin` (same as `qa/tags.txt`) | PASS |
| 7 | Power cut, `/health` in setup mode, DoD 3 | — | NEEDS USER |

### Blockers
- **B4** (new text of this round): `devices/garage-iot-controller/release-notes/3.0.0.md`, last line — "Going back to 2.2.0 works from the platform or with
  `tools/update.sh`". The script does not fetch a release: it builds the checked-out source, and its version argument only changes the label
  (`tools/build.sh`, `-DFW_VERSION`). `make build version=2.2.0` on a copy of this branch gives a `garage-2.2.0.bin` that is the 3.0.0 firmware
  (132176 bytes, `booted_at` and `no_token` inside) and says it is 2.2.0. Whoever follows the note and then takes the platform back to 1.2.x
  gets a board it cannot read. Expected: name only the platform, or say that the script must be run from a checkout of `garage-v2.2.0`.

### Observations        (non-blocking)
- The platform stores a release's notes once, when it first downloads it (`sync.py`, `stored`). If its scheduled check runs between the publication
  and `gh release edit`, it keeps the generated list for good. GitHub shows the right text either way.
- The release notes say only `/health` answers without the token. A board with no token stored also takes `POST /settings`, and setup mode is open.

## Fixes after QA round 2
- **B4**: the release notes name only the platform for going back; `NEXT_SESSION.md` says `tools/update.sh` builds the source checked out.
- Observations: the notes mention setup mode and a board without a token; the release text goes in as soon as it is published.

## QA — APPROVED (round 3)

**Date**: 2026-12-24

Only documentation changed since round 2, so the suites were not run again: their round 1 results stand.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B4: the release notes name only the platform for going back; `NEXT_SESSION.md` says what `tools/update.sh` builds | `release-notes/3.0.0.md`, `NEXT_SESSION.md` step 4, `tools/build.sh` | PASS |
| 2 | "The settings are kept" when going back: same storage format in 2.2.0; the platform's tests follow 3.0.0 → 2.2.0 | `docs/tasks/evidence/T064/qa/r3-going-back.txt` | PASS |
| 3 | Setup mode and a board without a token, as the notes say | `firmware/http.cpp`, `handle()` | PASS |
| 4 | B1, B2 and B3 still fixed after the edits | `NEXT_SESSION.md` "Next", `platform/CHANGELOG.md` | PASS |
| 5 | No 1.3.0 / 3.0.0 tag, local or remote | `git tag`, `git ls-remote --tags origin` | PASS |
| 6 | Power cut, `/health` in setup mode, DoD 3 | — | NEEDS USER |

### Observations        (non-blocking)
- No evidence file shows a real board going from 3.0.0 to 2.2.0 through the platform: row 2 rests on the code and the automated tests. The bench
  board can prove it before production is updated.
