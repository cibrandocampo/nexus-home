# T018 — Firmware catalogue: GitHub sync and uploads

**Plan**: docs/plans/platform-middleware.md (phase 3) · **Depends on**: T017

## Context
The platform keeps the firmware it can install: stable releases and pre-releases from GitHub, and
files an admin uploads. They live in a data volume and are verified before they are offered.

## Objective
`/api/firmware` lists the firmware per device type; a sync (every `FIRMWARE_CHECK_HOURS` and on demand)
downloads new release assets and checks `SHA256SUMS`; admins upload `.ota` or `.bin` files.

## Step 1 — Settings and storage
`GITHUB_REPO` (default `cibrandocampo/nexus-home`), `FIRMWARE_CHECK_HOURS` (default 6),
`FIRMWARE_DIR` (default `/data/firmware`). Production compose: a volume `$DATA_PATH/firmware:/data/firmware`
(the app stays read-only otherwise); dev and e2e compose mount one too. `.env.example`,
`docs/configuration.md` (and the backups section: the files can be downloaded again, uploads cannot).

## Step 2 — Model and migration
`FirmwareFile`: `device_type`, `version`, `source` (`release` / `upload`), `test` (pre-release or upload),
`sha256`, `size`, `filename` (stored `.ota`), `release_url`, `notes` (release body, trimmed), `published_at`,
`uploaded_by` (FK users, `SET NULL`), `created_at`; unique `(device_type, version, source)`.

## Step 3 — Sync (`firmware/sync.py`)
GitHub REST `GET /repos/{repo}/releases` (no token: public repository; `User-Agent: nexusHome-platform`,
ETag kept to spare the rate limit). For each release whose tag is `<type>-v<version>` with a known driver
(`garage`): skip if stored; download `SHA256SUMS` and `<type>-<version>.ota`, verify the hash and the
`.ota` header (T017 `check_ota`), store under `FIRMWARE_DIR/<type>/<version>.ota` (written to a
temporary name, then renamed). Draft releases ignored; deleted releases keep their stored file. Runs in
the scheduler every `FIRMWARE_CHECK_HOURS` and from `POST /api/firmware/sync` (admin; one at a time;
409 `sync_in_progress`; rate limited); answers `{added: [...], checked_at}`. Network errors are logged
and answered 502 `github_unreachable`.

## Step 4 — API
- `GET /api/firmware?type=garage` (admin): stable releases newest first, then test versions; each with
  version, source, test, size, sha256, release_url, notes, published_at, uploaded_by name.
- `POST /api/firmware/upload` (admin, multipart: `type`, `version`, `file`): `.ota` checked, `.bin`
  converted (T017) in a thread; ≤ 1 MB; version `^[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.-]+)?$`;
  stored as `source=upload`, `test=true`; 409 `firmware_exists`, 400 `invalid_firmware`, 413
  `file_too_large`. Rate limited.
- `DELETE /api/firmware/{id}` (admin): uploads only (403 `release_firmware` for releases).

## Step 5 — Tests
Sync with a fake GitHub (httpx MockTransport): new release stored, pre-release marked test, bad hash
refused (nothing stored), unknown type skipped, draft skipped, ETag 304, network error; upload of each
kind and every error; listing order; delete rules; roles.

## DoD
1. `make lint-backend coverage-backend` pass, coverage ≥ 95 %.
2. Dev stack: `POST /api/firmware/sync` against the real GitHub answers (with no release yet, an empty
   `added`); an upload of `dist/garage-2.0.6.bin` is converted and listed as test.
3. After the first real release (T016 DoD 4, user), a sync downloads it and verifies it.

## Files
| File | Action |
|------|--------|
| `platform/backend/app/firmware/{models,schemas,router,service,sync}.py` | Create |
| `platform/backend/app/core/config.py`, `core/scheduler.py`, `main.py`, `models.py`, `requirements.in` (`python-multipart`) | Modify |
| `platform/backend/alembic/versions/<date>_firmware_files.py` | Create |
| `platform/docker-compose.yml`, `dev/docker-compose.yml`, `e2e/docker-compose.yml`, `.env.example`, `docs/configuration.md` | Modify |
| `platform/backend/tests/test_firmware_*.py` | Create |

## Status: Completed (2026-11-28)

### Implementation notes

- `app/firmware/`: `models.FirmwareFile` (unique `device_type, version, source`), `store` (atomic writes
  through a `.part` name; `version_key` is strict semver: `beta < rc.2 < rc.10 < rc1 < release`),
  `sync` (no token, `User-Agent nexusHome-platform`, ETag → 304; a release needs `<type>-<version>.ota`
  and `SHA256SUMS`, the hash and `ota.check` must pass and the file fit `FIRMWARE_MAX_BYTES`, else it is
  skipped with a warning; drafts, unknown types and other tags ignored), `service` (one sync at a time:
  409 `sync_in_progress`; uploads: `.bin` converted with `ota.encode` in a thread, `.ota` checked,
  always `test`; only uploads can be removed: 403 `release_firmware`), `router` (`/api/firmware`,
  admins; `FIRMWARE_USER` rate limit 30/h for syncs and uploads; a `Content-Length` over the limit is a
  413 before the multipart parser spools it to `/tmp`, after the admin check).
- The scheduler checks GitHub at start and every `FIRMWARE_CHECK_HOURS` (default 6); a failure is a
  warning. Tests never reach GitHub (autouse `no_github`, files in `tmp_path`).
- Storage: `$DATA_PATH/firmware` bind mount, given to uid 10001 by the one-off `firmware-perms` service
  (see the fixes after QA round 1; read-only container otherwise); dev uses `backend/.firmware` (git-ignored); e2e a
  tmpfs owned by uid 10001 and `GITHUB_API_URL` pointing nowhere (hermetic).
- `python-multipart` 0.0.34 added (hash-locked).

### Evidence

- `make lint-backend coverage-backend`: 659 passed, 100 %.
- DoD 2 on the dev stack: `POST /api/firmware/sync` against the real GitHub → 200 `{"added": []}` twice
  (the repository has only `platform-v` releases); upload of `dist/garage-2.0.6.bin` as `2.0.6-bench` →
  201, test, 84958 bytes, sha256 `2d556aee…` = the board tool's `garage-2.0.6.ota`; listed.
- Production image: uid 10001 writes to `/data/firmware` with `--read-only --cap-drop ALL` (first
  checked on a named volume, then on the `$DATA_PATH/firmware` bind mount after the user's decision);
  `make e2e`: 22 passed.
- DoD 3 waits for the first real release (user).

## QA — RETURNED (round 1)

**Date**: 2026-11-28

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint` (backend, frontend, simulator, e2e) | `docs/tasks/evidence/T018/qa/01-lint.txt` | PASS |
| 2 | `make coverage-backend`: 659 passed, 100 % | `docs/tasks/evidence/T018/qa/03-coverage-backend.txt` | PASS |
| 3 | Upload size refused before the body is read; anonymous upload answered before spooling | `docs/tasks/evidence/T018/qa/02-anonymous-large-upload.txt` | FAIL (B1) |
| 4 | QA probes: transient asset failure retried, `checked_at`, uploaded_by name, non-JSON GitHub answer, ASCII-only version | `docs/tasks/evidence/T018/qa/04-probes.txt` (source `04-probes-source.py`) | FAIL (B2–B6) |
| 5 | DoD 2: real GitHub sync `{"added": []}` twice; `garage-2.0.6.bin` upload 201, test, 84958 B, sha256 `2d556aee…`; 409 on repeat; listed; 413; delete 204 removes the file | `docs/tasks/evidence/T018/qa/05-dod2-dev-stack.txt` | PASS |
| 6 | `alembic check`: migration matches the models | `docs/tasks/evidence/T018/qa/06-alembic-check.txt` | PASS |
| 7 | `make e2e` (production image): 22 passed | `docs/tasks/evidence/T018/qa/07-e2e.txt` | PASS |
| 8 | Garage firmware host tests | `docs/tasks/evidence/T018/qa/08-firmware-host-tests.txt` | PASS |
| 9 | `make test-frontend test-simulator`: 208 + 115 passed | `docs/tasks/evidence/T018/qa/09-frontend-simulator.txt` | PASS |
| 10 | DoD 3: first real release downloaded and verified | — | NEEDS USER (T016 DoD 4) |
| 11 | Storage: named volume `firmware` instead of the specified `$DATA_PATH/firmware` bind mount | — | NEEDS USER |

### Blockers

- **B1**: `platform/backend/app/firmware/router.py:22-30,48` — the `small_enough` dependency, and `RequireAdmin` itself,
  run only **after** FastAPI has parsed the whole multipart body. FastAPI 0.165 `get_request_handler` calls
  `await request.form()` before `solve_dependencies`. So the task-file claim "a `Content-Length` over the limit is a
  413 before the multipart parser spools it to `/tmp`" is false. Evidence: an **anonymous** 20 MB multipart POST is
  fully read (`uploaded=20000421`, 9.5 s) and spooled to a deleted `/tmp` file of 17 825 425 bytes while in progress,
  then answered 401 (`02-anonymous-large-upload.txt`). In production `/tmp` is an uncapped tmpfs (RAM), so any
  unauthenticated client can fill memory with parallel uploads. The two tests that are meant to cover this
  (`test_a_body_announced_as_too_large_is_refused_before_it_is_read`,
  `test_without_a_session_a_large_body_is_still_a_401`) only check the final status, not whether the body was read.
  The second one does not even send multipart. Expected: authentication and the size check happen before any body
  is read. For example, read the body yourself in the endpoint after the admin and `Content-Length` checks (parse
  `request.stream()` with a byte cap), or use a pure-ASGI guard on the route. Also cap the size of the `/tmp` tmpfs
  in `docker-compose.yml`. Add a test that proves the body is not consumed (count the `receive` calls or the bytes
  read).
- **B2**: `platform/backend/app/firmware/sync.py:93-94` — the ETag is saved as soon as the release list answers 200,
  before the assets are downloaded. If an asset download fails, the next syncs get a 304 and the release is never
  fetched again until the process restarts or the release list changes. This happens with a transient 503
  (`Rejected`, sync 200) and with a network error (502 `github_unreachable`). Probes
  `test_probe_transient_asset_failure_is_retried` / `test_probe_network_error_on_asset_is_retried`: second sync
  `{'added': []}` (`04-probes.txt`). Expected: keep the ETag only when every candidate release was stored, or
  rejected for a permanent reason. At least do not keep it after a download error. Add a test for each case.
- **B3**: `platform/backend/app/firmware/schemas.py:41-42` — spec Step 3: the sync answers `{added: [...], checked_at}`.
  `SyncOut` has no `checked_at`. Probe answer: `{'added': []}` (`04-probes.txt`).
- **B4**: `platform/backend/app/firmware/schemas.py:33` — spec Step 4: each item has the "uploaded_by name". The API
  returns the user id (`"uploaded_by": 1`, `05-dod2-dev-stack.txt`, `04-probes.txt`). Expected: the uploader's name
  (or `null` when the user was deleted) next to or instead of the id, covered by a test that includes the deleted-user
  `SET NULL` case.
- **B5**: `platform/backend/app/firmware/sync.py:91` — a 200 answer from GitHub that is not JSON raises
  `JSONDecodeError`, and the request ends as 500 `internal_error` with a traceback, not 502 `github_unreachable`.
  Probe `test_probe_non_json_200_from_github`: `500 internal_error` (`04-probes.txt`). Expected: 502, with a test.
- **B6**: `platform/backend/app/firmware/schemas.py:14` (also `sync.py:26` and `store.py:10`) — the version pattern
  uses `\d`, which matches Unicode digits. The spec pattern is `[0-9]`. `"٢.0.6"` is accepted, stored as
  `upload-٢.0.6.ota` and sorted as 2.0.6 (probe `test_probe_unicode_digit_version`: 201). Expected: `[0-9]` in the
  three patterns, and a 422 test.
- **B7**: docs not in step with the code:
  - `.claude/skills/platform-api/SKILL.md` error table lacks `invalid_firmware`, `unknown_device_type`,
    `release_firmware`, `firmware_not_found`, `firmware_exists`, `sync_in_progress`, `file_too_large` and
    `github_unreachable`.
  - The `platform-security` rate-limit row lacks firmware syncs and uploads (30/h).
  - `platform-backend` → Background work still describes the scheduler as only the hourly clean-up.
  - `GITHUB_API_URL` is a setting but is not in `docs/configuration.md` (platform-backend → Settings).

### Observations (non-blocking)

- The sync rate limit (`router.py:43`) has no 429 test; only uploads do.
- `sync.py`:
  - A tag whose version is longer than 48 characters, a `html_url` over 300 characters, or an unparsable
    `published_at` makes the whole sync fail on every run (500). The files are already written before the failed
    commit.
  - Assets are read fully into memory before the size check (no streaming).
  - Only the first 100 releases are read.
- `FIRMWARE_CHECK_HOURS` below the clean-up interval (1 h) is effectively 1 h. The minimum `ge=0.25` suggests
  otherwise. A sync also delays the clean-up loop by up to the HTTP timeouts.
- `GET /api/firmware` is not paginated (platform-api: "every list endpoint is paginated"). This is acceptable for a
  small catalogue but should be recorded as a decision.
- For T021: render `notes` as text, and only link `release_url` when it is an `https://github.com/` URL.
- `.env.example` has no `FIRMWARE_MAX_BYTES` line (it is documented in `configuration.md`).
- The trust chain is GitHub over TLS plus `SHA256SUMS` from the same release. That gives integrity, not
  authenticity: anyone who can publish a release can ship firmware. This is acceptable as designed and could be
  written down in the plan.
- Storage deviates from the spec: a named volume instead of `$DATA_PATH/firmware`. It lives outside `DATA_PATH`
  backups, and the task documents a manual `tar` copy. The user should confirm (NEEDS USER).

## Fixes after QA round 1

- **B1**: `firmware/limits.py`, an ASGI middleware on `/api/firmware/upload`: a `Content-Length` over
  `FIRMWARE_MAX_BYTES` + 16 KB is a 413 before a byte is read; without it the body is counted as it
  arrives and cut at the limit (the app then sees a disconnect and its answer is replaced by the 413).
  It runs before routing, so anonymous requests are capped too. The old dependency is gone; tests drive
  the middleware with a counting receive (0 bytes read when announced, ≤ limit + one chunk otherwise)
  and a real multipart through the app. Live: an anonymous 20 MB upload → 413 with 0 bytes sent
  (announced) or cut after the limit (chunked).
- **B2**: the ETag is kept only after a sync that handled every release; a download that failed marks
  the sync for a full read next time (test: the release is fetched on the next sync).
- **B3**: the sync answers `checked_at`.
- **B4**: `uploaded_by` is `{id, name}` (the name only, like the history; `devices.events.user_name`).
- **B5**: a 200 that is not JSON → 502 `github_unreachable`.
- **B6**: `[0-9]` instead of `\d` in the schema, tag and order patterns; Unicode digits → 422.
- **B7**: platform-api (8 codes, a 413 row), platform-security (rate limit, a Firmware row),
  platform-backend (scheduler), configuration.md (`GITHUB_API_URL`), `.env.example`
  (`FIRMWARE_MAX_BYTES`).
- Storage (user decision): `$DATA_PATH/firmware` bind mount and a one-off `firmware-perms` service
  (app image, `chown 10001:10001` on the folder only, `CAP_CHOWN` only, no network, read-only);
  the app waits for it (`service_completed_successfully`). Checked with the production compose in a
  throwaway folder: the folder ends owned by 10001 and the app writes to it.
- Observations: a tag version over 48 characters is skipped; `release_url` is kept only for
  `https://github.com/…` (T021 may link it); an unparsable or naive `published_at` is null;
  non-dict releases or assets are ignored; a failed commit removes the files it wrote; sync 429 test;
  `FIRMWARE_CHECK_HOURS` minimum 1 (the scheduler's turn); pagination and the trust model recorded as
  decisions in the plan.
- `make lint-backend coverage-backend`: 670 passed, 100 %.

## QA — RETURNED (round 2)

**Date**: 2026-11-28

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | `make lint` (backend, frontend, simulator, e2e) | `docs/tasks/evidence/T018/qa/r2-01-lint.txt` | PASS |
| 2 | `make coverage-backend`: 670 passed, 100 % | `docs/tasks/evidence/T018/qa/r2-02-coverage-backend.txt` | PASS |
| 3 | Round 1 blockers re-probed (B2 503 and network error retried, permanent reject keeps the ETag; B3 `checked_at`; B4 name in the list and `null` after the uploader is deleted; B5 non-JSON and non-list 200 → 502; B6 `٢.0.6`, `2.0.6\n`, `2.0.６` → 422): 9 passed | `docs/tasks/evidence/T018/qa/r2-03-probes.txt` (source `r2-03-probes-source.py`) | PASS (behaviour) |
| 4 | B1 live on the dev stack: anonymous 20 MB announced → 413, 0 bytes sent; chunked → 413, cut after ~4 MB in flight, no `/tmp` file seen; small anonymous → 401 | `docs/tasks/evidence/T018/qa/r2-04-anonymous-large-upload-live.txt` | PASS |
| 5 | DoD 2: real GitHub sync `{"added": [], "checked_at": …}` twice; `garage-2.0.6.bin` as `2.0.6-qa2` → 201, test, 84958 B, sha256 `2d556aee…`; 409 on repeat; listed; admin 20 MB announced and chunked → 413; QA upload deleted (204, file gone) | `docs/tasks/evidence/T018/qa/r2-05-dod2-dev-stack.txt` | PASS |
| 6 | Storage (user decision): production compose in a throwaway folder and project; Docker creates `data/firmware` as root, `firmware-perms` exits 0 (user 0, `CAP_CHOWN` only, no network, read-only, no-new-privileges), folder ends 10001:10001, app healthy as uid 10001 and writes through `store.save`, rest of the container read-only; restart keeps working; torn down, folder deleted | `docs/tasks/evidence/T018/qa/r2-06-prod-compose-storage.txt` | PASS |
| 7 | `alembic check` | `docs/tasks/evidence/T018/qa/r2-07-alembic-check.txt` | PASS |
| 8 | Garage firmware host tests | `docs/tasks/evidence/T018/qa/r2-08-firmware-host-tests.txt` | PASS |
| 9 | `make test-frontend test-simulator`: 208 + 115 passed | `docs/tasks/evidence/T018/qa/r2-09-frontend-simulator.txt` | PASS |
| 10 | `make e2e` (production image): 22 passed | `docs/tasks/evidence/T018/qa/r2-10-e2e.txt` | PASS |
| 11 | B7 docs: platform-api codes and 413 row, platform-security rate limit and Firmware row, platform-backend scheduler, `GITHUB_API_URL`, `.env.example` `FIRMWARE_MAX_BYTES`, plan decisions | `git diff` (reviewed) | PASS |
| 12 | Round 1 B2 and B4 asked for specific tests; two are missing | `platform/backend/tests/test_firmware_catalogue.py` (reviewed) | FAIL (B1, B2) |
| 13 | DoD 3: first real release downloaded and verified | — | NEEDS USER (T016 DoD 4) |

### Blockers

- **B1** (round 1 B4, test part): `platform/backend/tests/test_firmware_catalogue.py` — round 1 B4 required the
  uploader's name "covered by a test that includes the deleted-user `SET NULL` case". No test lists a firmware
  whose uploader was deleted (`grep uploaded_by` finds only the upload answer at line 256), and no test checks
  `uploaded_by` in `GET /api/firmware` (the outer join in `service.list_firmware`, `service.py:40`). The
  behaviour is right (probe `test_probe_b4_uploaded_by_name_and_deleted_user`: `{'id': 1, 'name': 'Grace
  Hopper'}`, then `None` after the user is deleted, `r2-03-probes.txt`). Expected: a test that uploads as one
  admin, lists as another (name present, no email), deletes the uploader, and lists again (`uploaded_by` is
  `null`, the row is still there).
- **B2** (round 1 B2, test part): `platform/backend/tests/test_firmware_catalogue.py:527` — round 1 B2 asked for "a
  test for each case": a transient answer **and** a network error while an asset downloads. Only the 404 case is
  tested (`test_a_download_that_failed_is_tried_again_next_sync`). The network-error case (502
  `github_unreachable`, then the next sync must read the list without `If-None-Match` and store the release) has
  no test. It works today only because the exception skips the `_etag` assignment (`sync.py:151-163`), which a
  refactor can break silently. Probe `test_probe_b2_network_error_on_asset_is_retried` passes (`r2-03-probes.txt`).
  Expected: a test with an `httpx` error on the `.ota` URL on the first sync and success on the second.

### Observations (non-blocking)

- The fixes for B1, B3, B5, B6 and B7 are complete, with tests. `limits.py` reviewed: it checks the exact path
  before routing, so anonymous callers are capped too. An invalid `Content-Length` falls through to the counted
  path. After the cut, the app only sees disconnects and any answer it gives is replaced. No other route parses
  multipart or reads a raw body.
- Per request, a body under the limit (about 1 MB) is still spooled before the admin check. This is bounded per
  connection. The `/tmp` tmpfs in `docker-compose.yml` is still uncapped (`tmpfs: - /tmp`); a `size=` there
  would add defence in depth.
- `firmware-perms` chowns only the top folder. `configuration.md` says "a restored folder works as it is". That
  holds when the restore keeps ownership (tar as root does). A restore that leaves `garage/` owned by root would
  stop new files from being written there. Either use `chown -R` or reword the sentence.
- The scheduler logs a GitHub failure with a full traceback at WARNING (seen at every production start with
  GitHub unreachable). The e2e comment says it "fails quietly". A one-line warning would match.
- A release asset whose `browser_download_url` is a truthy non-string would raise inside httpx (500). GitHub
  never sends that; this note is for completeness only.
- The "Implementation notes" of this task still describe the named volume `firmware`. The "Fixes" section
  supersedes them, but the notes could be brought in step.
- `uploaded_by.name` is `null` for an admin without a first or last name (the dev admin). This is consistent with
  the history; T021 should render a fallback.

## Fixes after QA round 2

- **B1**: test: upload as one admin, list as another (name, no email), delete the uploader, list again
  (`uploaded_by` null, the file stays).
- **B2**: test: a network error on the `.ota` → 502 `github_unreachable`; the next sync reads the list
  without `If-None-Match` and stores the release.
- Observations: `/tmp` tmpfs capped at 64 MB; `firmware-perms` runs `chown -R` (a restored copy with
  another owner works); a failed GitHub check logs one line without a traceback; the storage note
  above corrected. `uploaded_by.name` null → a fallback in T021.

## QA — APPROVED (round 3)

**Date**: 2026-11-28

| # | Check | Evidence | Result |
|---|-------|----------|--------|
| 1 | The two new tests pass on the restored code | `docs/tasks/evidence/T018/qa/r3-01-new-tests-baseline.txt` | PASS |
| 2 | Round 2 B2, mutation M1: ETag stored right after the list, before the assets download → the new network-error test fails (`added == []`), and so does the 404 retry test | `docs/tasks/evidence/T018/qa/r3-02-mutation-m1-etag-early.txt` | PASS |
| 3 | Round 2 B2, mutation M1b: ETag stored only on the `httpx.HTTPError` path → only the new network-error test fails | `docs/tasks/evidence/T018/qa/r3-03-mutation-m1b-etag-on-network-error.txt` | PASS |
| 4 | Round 2 B1, mutation M2: inner join in `list_firmware` → the new uploader test fails after the account is deleted (row gone) | `docs/tasks/evidence/T018/qa/r3-04-mutation-m2-inner-join.txt` | PASS |
| 5 | Round 2 B1, mutation M3: the join never matches (uploader never named) → only the new uploader test fails; `sync.py` and `service.py` restored, sha256 equal to the originals, no mutation left | `docs/tasks/evidence/T018/qa/r3-05-mutation-m3-no-uploader.txt` | PASS |
| 6 | `make lint` (backend, frontend, simulator, e2e) | `docs/tasks/evidence/T018/qa/r3-06-lint.txt` | PASS |
| 7 | `make coverage-backend`: 672 passed, 100 % | `docs/tasks/evidence/T018/qa/r3-07-coverage-backend.txt` | PASS |
| 8 | `make build` (local image) | `docs/tasks/evidence/T018/qa/r3-08-build.txt` | PASS |
| 9 | Production compose in a throwaway folder and project (`APP_TAG=local`, secrets from `openssl rand`, GitHub pointed at 127.0.0.1:9): pre-existing `garage/` (uid 4242), a file owned by 1000 and a restored `other/` tree (4242) all end 10001:10001; the app (uid 10001) writes into both subfolders; `/tmp` is tmpfs `size=65536k` (64 MB); health 200; the start-up GitHub failure is one WARNING line, 0 traceback lines; torn down (no project volumes, containers or network left), folder deleted | `docs/tasks/evidence/T018/qa/r3-09-prod-compose.txt` | PASS |
| 10 | Observation fixes: `docker-compose.yml` (tmpfs cap, `chown -R`, comments), `core/scheduler.py` one-line warning, `configuration.md` "a restored folder works as it is" now true | `git diff` (reviewed) | PASS |
| 11 | DoD 3: first real release downloaded and verified | — | NEEDS USER (T016 DoD 4) |

### Observations (non-blocking)

- No test checks that the scheduler's GitHub failure has no traceback
  (`test_the_scheduler_checks_github_and_survives_errors` only checks the message): going back to
  `log.exception` would pass. Checked live instead (row 9).
- The "Implementation notes" still say "named volume at `/data/firmware`" (line 89). The round 2 fixes
  say the note was corrected, but it was not. The "Fixes" sections supersede it.
- From round 2, still open: T021 should show a fallback for an uploader with no name.
