# Tasks

## Series T001–T005 — Platform, phase 1: base
Plan: [docs/plans/platform-middleware.md](../plans/platform-middleware.md) · Branch: `feat/platform-base`

| ID | Title | Depends on | Status | QA |
|----|-------|------------|--------|----|
| T001 | Template into `platform/` | — | Completed | Approved |
| T002 | Platform CI, Dependabot and image publishing | T001 | Completed | Approved |
| T003 | Platform skills and project docs | T002 | Completed | Approved |
| T004 | Firmware toolchain in Docker | T003 | Completed (DoD 4–5 done on the bench board, 2026-11-27) | Approved |
| T005 | Garage device simulator | T001 | Completed | Approved |

```
T001 ──► T002 ──► T003 ──► T004
  └────► T005
```

## Series T006–T015 — Platform, phase 2: devices
Plan: [docs/plans/platform-middleware.md](../plans/platform-middleware.md) · Branch: `feat/platform-devices`

| ID | Title | Depends on | Status | QA |
|----|-------|------------|--------|----|
| T006 | Device registry, token encryption and the device client | — | Completed | Approved |
| T007 | Discovery scan | T006 | Completed (DoD 3: bench board unplugged) | Approved |
| T008 | Polling, online/offline, event bus | T006 | Completed | Approved |
| T009 | Event history | T008 | Completed | Approved |
| T010 | Commands and their audit | T009 | Completed (DoD 3: bench board unplugged) | Approved |
| T011 | Device settings, restart and token rotation | T006 | Completed (DoD 3: bench board unplugged) | Approved |
| T012 | Frontend: dashboard and device page | T010 | Completed | Approved |
| T013 | Frontend: event history | T012 | Completed | Approved |
| T014 | Frontend: scan, add, remove and device settings (admin) | T012, T007, T011 | Completed | Approved |
| T015 | End-to-end tests, bench-board checks, docs | T013, T014 | Completed (DoD 3: bench board unplugged) | Approved |

```
T006 ─┬─► T007 ───────────────────────────────┐
      ├─► T008 ──► T009 ──► T010 ──► T012 ─┬──┼─► T014 ──► T015
      └─► T011 ────────────────────────────┼──┘             ▲
                                           └─► T013 ────────┘
```

## Series T016–T022 — Platform, phase 3: firmware
Plan: [docs/plans/platform-middleware.md](../plans/platform-middleware.md) · Branch: `feat/platform-firmware`

| ID | Title | Depends on | Status | QA |
|----|-------|------------|--------|----|
| T016 | Firmware release workflow | — | Completed (DoD 2 after push; DoD 4: user) | Approved |
| T017 | `.bin` → `.ota` converter in the platform | — | Completed | Approved |
| T018 | Firmware catalogue: GitHub sync and uploads | T017 | Completed | Approved |
| T019 | Simulator: firmware updates | — | Completed | Approved |
| T020 | Firmware updates from the platform | T018, T019 | Completed | Approved |
| T021 | Frontend: firmware | T020 | Completed | Approved |
| T022 | Firmware end-to-end, deployment docs, a real OTA on the bench board | T016, T021 | Completed | Approved (bench: 2026-12-03) |

```
T016 ───────────────────────────────────────┐
T017 ──► T018 ─┐                            ▼
T019 ──────────┴─► T020 ──► T021 ──────────► T022
```

## Series T023–T029 — Navigation and device pages (phase A)
Plan: [docs/plans/navigation-and-push.md](../plans/navigation-and-push.md) · Branch: `feat/navigation-and-push-a`

| ID | Title | Depends on | Status | QA |
|----|-------|------------|--------|----|
| T023 | Device refresh endpoint | — | Completed | Approved |
| T024 | Firmware sync status and `GET /api/system/status` | — | Completed | Approved |
| T025 | Routes, redirects and the new bottom bar | — | Completed | Approved |
| T026 | One device page, dashboard card header and refresh buttons | T023, T025 | Completed | Approved |
| T027 | Devices list for every user, catalogue under Devices | T023, T025, T026 | Completed | Approved |
| T028 | Settings page: platform status and users | T024, T025 | Completed | Approved |
| T029 | Phase A end-to-end tests and docs | T026, T027, T028 | Completed | Approved |

```
T023 ─────────┬─► T026 ──► T027 ─┐
T025 ─┬───────┘                  ├─► T029
      └─► T028 ──────────────────┘
T024 ────► T028
```

## Series T030–T037 — State push and heartbeat (phase B)
Plan: [docs/plans/navigation-and-push.md](../plans/navigation-and-push.md) · Branch: `feat/navigation-and-push-b`
(from `main` after phase A is merged; the `fwupdate.cpp` `/fix` merged before T031)

| ID | Title | Depends on | Status | QA |
|----|-------|------------|--------|----|
| T030 | Firmware: `hub_url` (GAR3), `/info.push`, `wifi.ssid`, `push` in `/state` | — | Completed | Approved |
| T031 | Firmware: the push loop (2.1.0) | T030, fwupdate fix | Completed | Approved |
| T032 | Simulator: the push contract | T030 | Completed | Approved |
| T033 | Backend: one conditional write of a board's state | T023 | Completed | Approved |
| T034 | Backend: instance id, push endpoint and the device wake event | T033, T032 | Completed | Approved |
| T035 | Backend: heartbeat, `hub_url` provisioning, take-over, fixed stack addresses | T034, T032 | Completed | Approved |
| T036 | Frontend: push status, take over and ticking values | T035 | Completed | Approved |
| T037 | Phase B end-to-end, release 2.1.0 and bench checks | T031, T036 | Completed | Approved |

```
T030 ─┬─► T031 ──────────────────────────┐
      └─► T032 ─┬─► T034 ─► T035 ─► T036 ─┴─► T037
T033 ───────────┘
```

Status: `Pending` → `In progress` → `Completed`. QA: `—` → `Approved` / `Returned (B1…)`.

## Series T038–T041 — WiFi network picker
Plan: [docs/plans/wifi-network-picker.md](../plans/wifi-network-picker.md) · Branch: `feat/wifi-network-picker`
(after PR #43, firmware 2.1.0, is merged: `main` merged into the branch first)

| ID | Title | Depends on | Status | QA |
|----|-------|------------|--------|----|
| T038 | `FORCE_SETUP` test flag and the WiFi scan probe | — | Completed | Approved |
| T039 | Firmware: the scan module and `GET /api/v1/networks` (2.2.0) | T038 | Completed | Approved |
| T040 | The network picker on the setup page and in Settings | T039 | Completed | Approved |
| T041 | Docs, bench checks and release prep for 2.2.0 | T040 | Completed | Approved |

```
T038 ─► T039 ─► T040 ─► T041
```

## Series T042–T047 — Installable platform (PWA)
Plan: [docs/plans/pwa.md](../plans/pwa.md) · Branch: `feat/pwa`

| ID | Title | Depends on | Status | QA |
|----|-------|------------|--------|----|
| T042 | Logo, icons and the new brand mark | — | Completed | Approved |
| T043 | Backend: serve `/icons/*` and the PWA files with the right types and caching | T042 | Completed | Approved |
| T044 | Manifest, service worker, registration and immediate updates | T042, T043 | Completed | Approved |
| T045 | Connection detection: suspicion, health check, recovery and toasts | — | Completed | Approved |
| T046 | The connection layer and the cold start | T042, T045 | Completed | Approved |
| T047 | PWA end-to-end specs, installability, docs and the user's check | T044, T046 | Completed | Approved |

```
T042 ─► T043 ─► T044 ──────────┐
  │                            ├─► T047
  └──────────► T046 ◄── T045 ──┘
```

## Series T048–T050 — Install banner
Plan: [docs/plans/install-banner.md](../plans/install-banner.md) · Branch: `feat/install-banner`

| ID | Title | Depends on | Status | QA |
|----|-------|------------|--------|----|
| T048 | Install detection and dismissal | — | Completed | Approved |
| T049 | The install banner and the instructions sheet | T048 | Completed | Approved |
| T050 | Install banner end to end, docs and the user's check | T049 | Completed | Approved |

```
T048 ─► T049 ─► T050
```

## Series T051–T054 — Email settings in the web
Plan: [docs/plans/email-settings-in-web.md](../plans/email-settings-in-web.md) · Branch: `feat/email-settings`

| ID | Title | Depends on | Status | QA |
|----|-------|------------|--------|----|
| T051 | Email settings in the database: storage, import, sender | — | Completed | Approved |
| T052 | Email settings API: read, save, send a test | T051 | Completed | Approved |
| T053 | The Email section in Settings | T052 | Completed | Approved |
| T054 | Email settings end to end, docs and the move off .env | T053 | Completed | Approved |

```
T051 ─► T052 ─► T053 ─► T054
```

## Series T055–T065 — Board time
Plan: [docs/plans/board-time.md](../plans/board-time.md) · Branch: `feat/board-time`

| ID | Title | Depends on | Status | QA |
|----|-------|------------|--------|----|
| T055 | Firmware: clock module, dated events and boot id | — | Completed | Approved |
| T056 | Platform: token and time on every request, identity through /health | — | Completed | Approved |
| T057 | Firmware and simulator: token on every endpoint, /health | T055, T056 | Completed | Approved |
| T058 | Firmware and simulator: dates, boot_id and seq in the answers | T055, T057 | Completed | Approved |
| T059 | Board web page: ask for the token, send the time, relative times | T058 | Completed | Approved |
| T060 | Platform: state and restarts by boot_id, no clocks | T056, T058 | Completed | Approved |
| T061 | Platform: history by boot and seq, with the board's dates | T060 | Completed | Approved |
| T062 | Platform pages: outdated firmware, refused token, clock events | T060, T061 | Completed | Approved |
| T063 | End to end and documentation | T059, T062 | Completed | Approved |
| T065 | Firmware: free RAM for what comes next | T063 | Completed | Approved |
| T064 | Bench board and release preparation | T065 | Completed | Approved |

```
T055 ─┬─► T057 ─► T058 ─┬─► T059 ─────────────────┬─► T063 ─► T065 ─► T064
T056 ─┘                 └─► T060 ─► T061 ─► T062 ─┘
```

## Series T066–T068 — PIN to open the door
Plan: [docs/plans/door-open-pin.md](../plans/door-open-pin.md) · Branch: `feat/door-open-pin`

| ID | Title | Depends on | Status | QA |
|----|-------|------------|--------|----|
| T066 | Door PIN: storage, API and the check before opening | T054 | Completed | Approved |
| T067 | Door PIN: opening, creating and changing it in the web | T066 | Completed | Approved |
| T068 | Door PIN: end to end and docs | T067 | Completed | Approved |

```
T066 ─► T067 ─► T068
```

## Series T069–T073 — Settings page
Plan: [docs/plans/settings-page.md](../plans/settings-page.md) · Branch: `feat/settings-page`

| ID | Title | Depends on | Status | QA |
|----|-------|------------|--------|----|
| T069 | Networks and address for the boards: storage, import, API | — | Completed | Approved |
| T070 | A new address reaches the boards and proves itself | T069 | Completed | Approved |
| T071 | Settings page: order, short status, services with a pencil | T070 | Completed | Approved |
| T072 | Networks and address for the boards in the web | T071 | Completed | Approved |
| T073 | Settings page: end to end, bench board and docs | T072 | Completed | Approved |

```
T069 ─► T070 ─► T071 ─► T072 ─► T073
```

## Series T074–T079 — Sign-in methods and accounts
Plan: [docs/plans/sign-in-and-accounts.md](../plans/sign-in-and-accounts.md) · Branch: `feat/sign-in-and-accounts-accounts`

| ID | Title | Depends on | Status | QA |
|----|-------|------------|--------|----|
| T074 | Account states, access table and migration | — | Completed | Approved |
| T075 | Activation link, first administrator and way back in | T074 | Completed | Approved |
| T076 | Users and access API for administrators | T075 | Completed | Approved |
| T077 | Web: sign in, wait, set up and activate | T076 | Completed | Approved |
| T078 | Web: users and ways to sign in | T077 | Completed | Approved |
| T079 | Accounts: end to end, upgrade rehearsal and docs | T078 | Completed | Approved |

```
T074 ─► T075 ─► T076 ─► T077 ─► T078 ─► T079
```

## Series T080–T083 — Sign in with Synology (SSO)
Plan: [docs/plans/sign-in-and-accounts.md](../plans/sign-in-and-accounts.md) · Branch: `feat/sign-in-and-accounts-sso`

| ID | Title | Depends on | Status | QA |
|----|-------|------------|--------|----|
| T080 | OpenID Connect core and fake NAS | T079 | Completed | Approved |
| T081 | SSO: trip, registration, linking and door PIN | T080 | Completed | Approved |
| T082 | Web: sign in with Synology | T081 | Completed | Approved |
| T083 | SSO: end to end, guide and docs | T082 | Completed | Approved |

```
T080 ─► T081 ─► T082 ─► T083
```
