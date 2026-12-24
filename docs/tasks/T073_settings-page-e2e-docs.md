# T073 — Settings page: end to end, bench board and docs

**Plan**: docs/plans/settings-page.md · **Depends on**: T072

## Objective
The whole change is proven on the production image and on a real board, and documented for whoever updates.

## Steps
1. **Simulator** (`platform/simulator`): check that it pushes at once to a new `hub_url`, forgets its last push while it is empty and otherwise repeats
   nothing, as `devices/garage-iot-controller/firmware/push.cpp`; correct it if not.
2. **New spec `network-settings.spec.js`**: change the networks and scan with them; save the same address again (a new revision) and see the boards
   confirmed; a wrong address: the row says so, the door still opens and closes, the update is
   refused; back, and confirmed again. `afterEach` restores both values through the API and waits until both
   boards are confirmed (the `push` spec counts them).
3. Adapt `navigation`, `email-settings` and `push` specs to the page.
4. **Upgrade by hand** on throwaway containers: a real 1.4.0 with boards → this image: values imported, no `hub_url` written; → change the address →
   `alembic downgrade d2b7f04e9c61` and 1.4.0 again: the boards push to the plain URL.
5. **Bench board** (`garage-33ad84`, free to use; never `garage-3562d4`): registered on a throwaway platform on the LAN: change the address, see it
   confirmed; to a web server that answers 200 to everything, see it reported and the update refused (**never update it from there**); back. Leave its
   settings as they were.
6. **Docs**: `docs/configuration.md`, `docs/deployment.md`, `README.md`, `.env.example` (both lines go), `CHANGELOG.md` Unreleased with upgrading and going
   back to 1.4.0, `platform-*` skills, `dev-workflow` if the dev address changes meaning.

## DoD
1. The full e2e suite green on the production image, twice for the new spec.
2. Steps 4 and 5 with their output in the evidence.
3. Docs name no variable that is no longer read, except as the import.
4. NEEDS USER: the page on a phone; on the NAS, both values imported.

## Evidence
| # | Check | Command | File | PASS when |
|---|-------|---------|------|-----------|
| 1 | End to end | Playwright | `docs/tasks/evidence/T073/e2e.txt` | all green |
| 2 | Upgrade and back | docker | `docs/tasks/evidence/T073/upgrade.txt` | as step 4 |
| 3 | Bench | platform and board | `docs/tasks/evidence/T073/bench.txt` | as step 5 |

## Files
| File | Action |
|------|--------|
| `platform/e2e/tests/` | New spec, three changed |
| `platform/simulator/` | Only if step 1 finds a difference |
| `platform/{CHANGELOG,README}.md`, `platform/docs/`, `platform/.env.example`, `.claude/skills/` | Docs |

## Execution evidence
**Date**: 2026-12-24
| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | Simulator against `push.cpp` | code read | no difference: a new `hub_url` or token is pushed to at once, and turning it off forgets the last push |
| 2 | End to end, production image, two stacks | `T073/e2e.txt` | see the file |
| 3 | 1.4.0 with two boards → this image → another address → downgrade → 1.4.0 | `T073/upgrade.txt` | values imported, the same `hub_url` on the boards; confirmed through the new address in 6 s; back on 1.4.0 the boards take the plain URL by themselves |
| 4 | Bench board `garage-33ad84` | `T073/bench.txt` | confirmed in 2 s; with a server that answers 200 to everything the board says `ok` and the platform says `failing` after 31 s, and refuses the update; back in 2 s |

### Decisions
- The bench board's token is not known to Claude: a bench-only build worked on a copy of its settings in unused flash blocks, with a throwaway token.
  The copy was erased and the released firmware loaded again: it answers with its own settings and token (the throwaway one gets a 401).
- From QA of T071: a test for the click outside with changes, and Escape right after opening no longer throws.
- **User**: the page on a phone; on the NAS, both values imported.

## QA — RETURNED (round 1)

**Date**: 2026-12-24

The tree changed three times during the review (fixes of T070 and T072). "Final" below is the tree with all of them; other rows say which one they ran on.

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | ruff, eslint, prettier (frontend, e2e, simulator) | `docs/tasks/evidence/T073/qa/lint-*.txt` | PASS |
| 2 | Backend suite, 1221 passed; only `config.py:125-126` uncovered, not of this change (final) | `docs/tasks/evidence/T073/qa/backend.txt` | PASS |
| 3 | Frontend suite, 560 passed, and build (final) | `docs/tasks/evidence/T073/qa/frontend.txt` | PASS |
| 4 | Simulator, 186 passed; firmware host tests and build | `docs/tasks/evidence/T073/qa/simulator.txt`, `firmware.txt` | PASS |
| 5 | End to end, devices to restarts, 29 passed, three times: first tree, with T070's fix, with T072's fixes (not the last change of the address dialog's sentence) | `docs/tasks/evidence/T073/qa/e2e-a.txt`, `e2e-a-final.txt`, `e2e-final-tree.txt` | PASS |
| 6 | End to end, the rest and pwa, 45 passed (first tree) | `docs/tasks/evidence/T073/qa/e2e-b.txt` | PASS |
| 7 | Changelog steps with the shipped `docker-compose.yml`: 1.4.0 → new → lines deleted → address changed → lines written again, downgrade, 1.4.0 → new again (with T070's fix, before T072's) | `docs/tasks/evidence/T073/qa/upgrade.txt` | PASS |
| 8 | Nothing written on the boards by the upgrade (commands table) | `docs/tasks/evidence/T073/qa/upgrade.txt` | PASS |
| 9 | Simulator against `push.cpp` | code read | PASS |
| 10 | Bench board, from the implementer's file | `docs/tasks/evidence/T073/bench.txt` | PASS (see O1) |
| 11 | Docs against the code; variables named only as the import | grep and code read | PASS (see O2, O3) |
| 12 | Step 2, "change the networks and scan with them" | `platform/e2e/tests/network-settings.spec.js:68-86` | FAIL (B1) |
| 13 | The Escape fix has a test | `docs/tasks/evidence/T073/qa/mutation-guard.txt`, `probe-guard.txt` | FAIL (B2) |
| 14 | The page on a phone; on the NAS, both values imported | — | NEEDS USER |

### Blockers
- **B1**: `platform/e2e/tests/network-settings.spec.js:80-85`. Step 2 asks to scan with the changed networks, and the test is called "the next scan looks at
  the networks an administrator saves". It presses the scan button but then only checks the text of the "Network ranges" field, which is there without any
  scan: a scan that failed or looked elsewhere would pass. Expected: wait for the field, scan, and check the result (2 devices found among 2 addresses).
  The button's `|Add a device` alternative and `.first()` are not needed: `/devices` has one "Scan the network" button.
- **B2**: `platform/frontend/src/pages/admin/EmailDialog.jsx:318`. The fix "Escape right after opening no longer throws" has no test: with `guard.current?.`
  back to `guard.current.`, `EmailDialog.test.jsx` and `SettingsPage.test.jsx` stay green (50 passed). It can be tested: render `EmailDialog` closed,
  rerender it open and send Escape before the form is mounted. That probe passes with the fix, and without it gives
  `TypeError: Cannot read properties of null (reading 'isDirty')` and `onClose` is not called.

### Observations
- **O1**: in `bench.txt` the "light" request was malformed (`validation_error`), so the bench does not show that commands work with a wrong address. The
  end-to-end spec does, for the door. The file does not show the settings being equal before and after, only that the throwaway token gets a 401.
- **O2**: "Settings → Email" in `configuration.md`, `deployment.md`, `.env.example` and `platform-backend` is now a row of Settings → Services, opened with its pencil.
- **O3**: `.env.example` says "those two lines" without naming them; `SCAN_RANGES` and `DEVICE_BASE_URL` would help whoever has an older file.
- **O4**: the implementer's `e2e.txt` has the new spec once, and DoD 1 asks for twice; rows 5 cover it.

## Fixes after round 1

- **B1**: the spec waits for the field, scans and checks "2 devices found among 2 addresses".
- **B2**: a test sends Escape between the opening of the dialog and the mounting of its form (`renderWithProviders` takes `env`, to have Mantine's
  transitions on, as in a browser). Without the fix the run fails with the `TypeError`.
- **O2, O3**: the docs say "Settings → Services → Email"; `.env.example` names both variables.
- **O1**: noted: the bench file does not show commands with a wrong address (the request was malformed); the end-to-end spec does, for the door.

## QA — APPROVED (round 2)

**Date**: 2026-12-24

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | B1: the spec scans with the saved networks and checks "2 devices found among 2 addresses" | `docs/tasks/evidence/T073/qa/round2/e2e-a.txt`, `e2e-b.txt` | PASS |
| 2 | B2: without the fix the email dialog's run fails (exit 1, the `TypeError` as an unhandled error) | `docs/tasks/evidence/T073/qa/round2/mutation-guard.txt` | PASS |
| 3 | Devices and network-settings end to end, two stacks on the production image, 12 passed in each | `docs/tasks/evidence/T073/qa/round2/e2e-a.txt`, `e2e-b.txt` | PASS |
| 4 | Frontend lint, suite (561 passed) and build; e2e format | `docs/tasks/evidence/T073/qa/round2/frontend.txt`, `lint-e2e.txt` | PASS |
| 5 | Backend lint and suite, 1221 passed | `docs/tasks/evidence/T073/qa/round2/backend.txt` | PASS |
| 6 | O2, O3: docs say "Settings → Services → Email"; `.env.example` names both variables | read | PASS |
| 7 | The page on a phone; on the NAS, both values imported | — | NEEDS USER |

Not repeated: the other end-to-end specs (the implementer runs the whole suite), the simulator, the firmware and the upgrade rehearsal of round 1.

### Observations
- The new Escape test passes by itself without the fix; what fails is the run, through vitest's unhandled error. Enough for CI, not visible as a failed test.
