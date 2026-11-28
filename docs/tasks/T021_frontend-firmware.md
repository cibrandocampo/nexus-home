# T021 — Frontend: firmware

**Plan**: docs/plans/platform-middleware.md (phase 3) · **Depends on**: T020

## Objective
Admins see each device's firmware (installed, latest, update available), install a version (test
versions apart, a downgrade warned), follow it to the end, and manage the catalogue (sync, upload,
delete uploads). Users see the installed version and, when one exists, that an update is available.

## Steps
- Device settings page: a "Firmware" section: installed and latest version with release notes link;
  "Install…" dialog: stable versions, then a "Test versions" group; a downgrade or a test version says
  so before confirming; progress while it runs (polling the device's firmware every 2 s), result
  message, last update shown.
- `/admin/firmware`: the catalogue per type (version, release or upload, test badge, size, date, notes
  link), "Check GitHub now", upload (type, version, `.ota` / `.bin`), delete uploads.
- Dashboard / device page: "Update available" badge for admins next to the version.
- All new error codes translated; tests for each flow; `make e2e` still green.

## DoD
1. `make lint-frontend test-frontend build-frontend` pass; `make e2e` passes.
2. Dev stack in the browser: upload a build, install it on a simulator, watch it finish; screenshots.

## Status: Completed (2026-11-28)

### Implementation notes

- `src/firmware/`: `firmwareApi.js` (`useDeviceFirmware` — every 2 s while `in_progress`, else every
  minute; `useCatalogue`, `useInstall`, `useSync`, `useUpload` (multipart), `useDeleteFirmware`; errors
  shown where they happen), `version.js` (semver order, as the backend's `version_key`),
  `UpdateBadge.jsx`, `results.js` (an update's result in words: `firmware.results.*`, a failure's code
  through `firmware.failures.<code>`, else `errors.<code>`, else generic).
- `api/client.js`: a `FormData` body is sent as multipart.
- Device settings (`FirmwareSection.jsx`): installed and latest version, release notes link and summary,
  "Install a version…" (disabled while updating or offline); the dialog lists releases, then "Test
  versions" (pre-releases and uploads), preselects the latest release, warns for a test version and for
  an older version, says a reinstall is one; one persistent `role="status"` shows the running update
  (spinner, as the guidance prefers for indeterminate progress) and then its result, who and when.
- `/admin/firmware` (`FirmwarePage.jsx`, lazy, linked from the devices page, the Devices tab stays
  current): the catalogue per device type (version, test and source badges, size, notes link, date,
  uploader), "Check GitHub now" (toast with the count), upload dialog (type, version validated as the
  backend does, `.ota`/`.bin`, 1 MB), delete uploads after confirming (releases have no delete).
- Dashboard card: admins see "Update available: x" linking to the device's settings (the firmware is
  only asked for admins); device page: the badge next to the version for everyone.
- `devices/Section.jsx` shared by the three device pages. Translations en/es/gl, error codes checked.
- An uploader or updater without a name is "an account with no name"; only a missing one is "a removed
  account".

### Evidence

- `make lint-frontend test-frontend build-frontend`: 242 passed, coverage 99.72 / 97.29 / 99.51 / 100.
- `make e2e`: 22 passed.
- DoD 2 (dev stack, Chrome, a code-login test admin `firmware-qa@example.com` created in the dev
  database): uploaded `garage-2.0.6.bin` as `2.4.0-bench` from the dialog (real multipart), installed it
  on Garage A (sim-garage-a, 2.3.0-bench): the test-version warning, "Installing 2.4.0-bench…", then
  "Installed 2.4.0-bench (was 2.3.0-bench) … by Firmware QA" about 20 s later. Light, dark and 390 px
  screenshots in `docs/tasks/evidence/T021/`.

## QA — APPROVED (round 1)

**Date**: 2026-11-28

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint-frontend` (ESLint + jsx-a11y, Prettier) | `docs/tasks/evidence/T021/qa/lint.txt` | PASS |
| 2 | `make test-frontend`: 23 files, 242 tests, coverage 99.72 / 97.29 / 99.51 / 100 (i18n parity and error-code tests included) | `docs/tasks/evidence/T021/qa/test.txt` | PASS |
| 3 | `make build-frontend` (FirmwarePage its own lazy chunk) | `docs/tasks/evidence/T021/qa/build.txt` | PASS |
| 4 | `make e2e`: 22 passed | `docs/tasks/evidence/T021/qa/e2e.txt` | PASS |
| 5 | Backend contract: `DeviceFirmwareOut`, `UpdateOut`, `FirmwareOut`, `SyncOut`, `UpdateIn {version, source}` fields used as defined; every `AppError` code of `app/firmware` and `update_in_progress` translated; board/simulator failure codes (`fwupdate.cpp`, `sim/firmware.py`) in `firmware.failures.*`; version order matches `store.version_key` | review | PASS |
| 6 | Test versions never latest (latest from the backend's stable releases; dialog preselects a non-test release, test ones in their own group), test and downgrade warnings before confirming, `release_url` only github.com (backend `RELEASE_PAGE`), notes as text (no `dangerouslySetInnerHTML`) | review | PASS |
| 7 | Dev stack: `GET /api/devices/5/firmware` matches the implementer's run (2.3.0-bench → 2.4.0-bench ok, by Firmware QA); QA's own install of 2.3.0-bench (upload) on Garage B (sim-garage-b) via the API: `in_progress` true ~20 s, then `ok`, installed 2.3.0-bench | `docs/tasks/evidence/T021/qa/api-device-firmware.txt`, `docs/tasks/evidence/T021/qa/dev-install-sim-b.txt` | PASS |
| 8 | Screenshots (dark dialog with test warning, installed result, catalogue dark, mobile light): palette only slate/red/teal/gray, sentence-case badges, no new filled component needing a dark-mode rule | `docs/tasks/evidence/T021/*.jpg` | PASS |

### Observations (non-blocking)
- `FirmwareSection.jsx:177-183`: after a successful install the dialog returns focus to "Install a version…", which becomes disabled once the refetch reports `in_progress`, so the focus is lost to the page (the persistent `role="status"` still announces progress). A stable fallback (the section heading, or the status) would match the skill's dialog rule better.
- `FirmwarePage.jsx:157-159`: a failed catalogue request shows "No firmware yet. Check GitHub, or upload a file." under the error toast; an error state would be more accurate.
- `01-catalogue-after-upload-dark.jpg` predates the "an account with no name" wording (it still shows "a removed account" for uploader id 1 with no name); the code and tests and `06-mobile.jpg` have the new wording.
- Garage B (sim-garage-b) in the dev stack now runs 2.3.0-bench (QA's install).
- Backend and simulator suites not re-run: no file of theirs changed in this task.

## After QA round 1

- Observation 1: after an install the dialog does not hand the focus back to the trigger (disabled while
  the update runs); it goes to the "Installed: …" line (`tabIndex=-1`). Tested.
- Observation 2: a catalogue that could not be read shows only the error toast, not "No firmware yet".
  Tested.
- 243 frontend tests, coverage 99.72 / 97.29 / 99.52 / 100; lint and build pass.
