# Navigation, device pages and state push

## Context

The platform works end to end (phases 1–3 of [platform-middleware](platform-middleware.md)), but trying
it on a phone showed three problems:

1. **The bottom bar jumps.** It uses an "expanding label" style: the current tab grows from 54 px to
   ~105 px to show its label and `justify-content: space-around` pushes the other four tabs up to 40 px
   sideways on every change (measured frame by frame with a Playwright probe at 390 px). On the first
   visit to a lazy page the change is not even animated. nudge had the same problem and solved it with
   fixed slots (nudge T151, `frontend/src/components/Layout.jsx` and `Layout.module.css`).
2. **The navigation does not follow how the app is used.** Tabs today: Home, History, Profile, Devices
   (admin), Users (admin). A device has two pages, `/devices/:id` (state, actions, info, any user) and
   `/admin/devices/:id` (settings, connection, token, restart, firmware, admins), and the dashboard card
   only links to the first one from its name, which is easy to miss. There is no place that tells whether
   the platform itself is healthy.
3. **The platform polls every board every 2 s** (`GET /api/v1/state`, `POLL_INTERVAL_S`): about 43 000
   requests a day per board, each a new TCP connection (the board answers `Connection: close`), and
   99 % of them answer "nothing changed" (same `rev`). The bandwidth is negligible on the LAN, but it is
   constant work for a single-threaded board whose WiFi module sits behind a UART, it scales badly with
   more devices, and Home Assistant favours push devices (`local_push`) anyway.

## Decisions confirmed with the user

| Topic | Decision | Why |
|-------|----------|-----|
| Delivery (2026-12-10) | One plan, two phases, one PR each: **A** navigation and pages (platform only), **B** state push and heartbeat (firmware 2.1.0 + platform) | A is independent and ships now; B needs a firmware release and the bench board |
| Bottom bar (2026-12-10) | Rebuilt like nudge's: equal-width slots, icon and label always visible in place, one tile that slides to the current tab; nothing else moves | Removes the jump at its cause (tabs that change width) |
| Tab order (2026-12-10) | Resumen (overview), Dispositivos, Historial, Perfil, Ajustes | The user's order; most used first |
| "Perfil" (2026-12-10) | The user's own profile (name, password, language, theme, time zone), as today | — |
| Devices tab (2026-12-10) | Visible to every user (`user` and `admin`): device list and detail. Scan, add and remove only for admins; the firmware catalogue stays under Devices, admins only | Any user must be able to see a device's information |
| Device page (2026-12-10) | One page `/devices/:id` for everyone, in sections, scrolled; admin sections inline and only for admins; `/admin/devices/:id` goes away | One place per device; a normal user does not land on an `/admin` URL |
| Always visible device info (2026-12-10) | Online and last seen, uptime, firmware version, modem firmware, IP, MAC, network (SSID), WiFi signal (RSSI as quality + dBm), device id, reset reason | The user wants this for every user, not only admins |
| Dashboard card (2026-12-10) | Its whole header (name, status, chevron ›) opens the device page; the door and light buttons keep working on their own | The name link alone went unnoticed |
| Settings tab (2026-12-10) | A platform status block for every user; for admins also user management (moved from `/admin/users`) | The user's request |
| Status block content (2026-12-10) | Version and running since; devices online / total and how they are followed (polling or push); firmware catalogue last check, its result and the latest version; for admins also database, email, scan ranges and `DEVICE_BASE_URL` | Recommended set, accepted |
| Refresh (2026-12-10) | A clear "Actualizar" button that asks the board for its state right now (through the platform) | With a 60 s heartbeat (phase B) the user must be able to force a fresh read |
| State push (2026-12-10) | Option A: on every change the board sends its **complete** `/state` to the platform | One request per change, immediate, no fast-poll policy to tune. Option B (board only says "something changed", platform then polls fast) costs the same outgoing connection plus extra polls and a round trip |
| Heartbeat (2026-12-10) | The platform reads the full `/state` every 60 s; it also repairs any lost push (a jump in `rev`) | No clock logic in the firmware; one safety net for lost pushes and online/offline |
| Network name (2026-12-10) | The firmware adds `ssid` to `wifi` in `/state` (phase B); until a board runs 2.1.0 the page shows IP and signal only | `/state` is open to any user; `/settings` needs the device token |
| RSSI and push status (2026-12-10) | Do not bump `rev` and do not trigger a push, like `light_level` | RSSI changes all the time |
| Polling today | Kept for boards that do not support push (firmware < 2.1.0) | Nothing breaks during the transition |
| Ticking values (2026-12-10) | The browser advances `door.since_s`, `light.remaining_s` and `uptime_s` every second from the last state and when it was read | With a 60 s heartbeat they would freeze and jump (refutation O6); no extra board traffic |
| One platform per board (2026-12-10) | A platform sets `hub_url` only when it is empty or already points to it; otherwise the device page says the board pushes to another platform and an admin can "Take over"; the other platform falls back to 2 s polling | Two platforms (dev and production) must not keep overwriting each other |

## Design

### Phase A — Navigation and pages

**Routes** (lazy pages as today; the tab is current on its own sub-pages):

| Tab | Route | Who | Content |
|-----|-------|-----|---------|
| Resumen | `/` | user+ | Dashboard: cards with state and quick actions |
| Dispositivos | `/devices` | user+ | Device list; admins also scan, add, remove and a link to the catalogue |
| | `/devices/:id` | user+ | The device page (below) |
| | `/devices/:id/history` | user+ | The device's history (as today) |
| | `/devices/firmware` | admin | Firmware catalogue (moved from `/admin/firmware`) |
| Historial | `/history` | user+ | As today |
| Perfil | `/profile` | none+ | As today |
| Ajustes | `/settings` | user+ | Platform status; admins: link to user management |
| | `/settings/users` | admin | User management (moved from `/admin/users`) |

The old `/admin/devices`, `/admin/devices/:id`, `/admin/firmware` and `/admin/users` redirect to their
new routes (bookmarks keep working). Nothing outside the frontend links to them (emails do not).
A `none` account still sees only Perfil, so it gets no bar (a single tab is not navigation, as today).

**Bottom bar.** Five equal slots (`flex: 1`), each with its icon and its label under it, always
rendered and never resized. One tile, a fifth of the bar wide, slides to the current slot with
`transform: translateX(index × 100%)`; it is hidden when no tab is current. The current tab is marked
by the tile, its colour and a heavier icon stroke (lucide has no filled variants; nudge's outline/filled
pair comes from its own sprite). `aria-current="page"` stays on the current link. Reduced motion: no
slide. The bar keeps `--nav-h`, the safe area, the keyboard rule and `scroll-padding` as today. The
anchor-positioning pill and the `useSlidingPill` measurement go away.

**Device page `/devices/:id`**, one column, top to bottom:

1. Header: name, online status, **Actualizar** button.
2. Controls: door and light (as today).
3. **Información** (everyone): online / last seen, uptime, firmware version (with the update badge for
   admins), modem firmware, IP (and the registered host when different), MAC, network (SSID, once the
   board sends it), signal (quality word from RSSI — e.g. excellent ≥ −55, good ≥ −67, weak ≥ −80,
   poor below — plus the dBm), device id, reset reason; after phase B also how it is followed (push or
   polling).
4. Recent history link (as today).
5. Admin only: **Ajustes** (board settings form), **Firmware** (install a release/build, follow the
   update), **Conexión y token** (host, token, show, rotate), **Reiniciar** (last, as a danger zone).

The admin sections are the ones from `DeviceSettingsPage` (moved, not rewritten); its settings query
(`GET /devices/{id}/settings`, admin) only runs for admins.

**Dashboard card.** The header row (name, status, chevron) is one link to the device page; the actions
below stay separate controls (no nested interactive elements). The admin update badge links to the
device page's firmware section.

**Devices list `/devices`.** One row per device: name, online, firmware version, IP, signal; the row
opens the device page. Admins also get the scan, add and remove actions (from today's admin page) and a
link to the firmware catalogue.

**Refresh.** `POST /api/devices/{id}/refresh` (role `user`): reads `/state` from the board now, stores
it, publishes on the bus as a poll would, and returns the device (`DeviceOut`). It reuses the poller's
read and apply functions (`_ask` / `_answered`, made shared) and the device client's existing per-host
lock (`client.py`, `host_lock`), so the board never gets two requests at once; it does not go through
the poller task. A per-device in-flight future makes concurrent refreshes of one device share the same
read; a refresh within 1 s of the last successful read returns that read. During a firmware update it
answers 409 `update_in_progress` (as `client_for` already does). Errors use the existing envelope
(`device_unreachable`, `device_timeout`, …); one failed refresh does not mark the board offline (the
poller's rules decide that). It has a per-user rate limit (it reaches a board). The dashboard and the
devices list get an "Actualizar todo" button that refreshes every device (one request per device,
counted by the same limit).

**Platform status.** `GET /api/system/status` (role `user`):

- for everyone: `version`, `started_at`, `devices: {total, online, push}`, `poll_interval_s`,
  `heartbeat_s` (phase B), `firmware: {checked_at, ok, error, latest}` (`latest`: device type → newest
  stable release in the catalogue, e.g. `{"garage": "2.0.6"}`);
- admins also, nested under `admin` (`null` for users): `email_configured`, `scan_ranges`,
  `device_base_url`. (No database field: with the database down the endpoint cannot authenticate
  anyone, so it could never say "error".)

The firmware sync starts recording its last attempt (time, success, error code) in the database, so the
status survives restarts. The Settings page shows the block (refreshed on open and every 30 s) and, for
admins, a "Usuarios" card that opens `/settings/users`.

### Phase B — State push and heartbeat

```
board ──POST <hub_url>  {device_id, state}  Bearer <device token>──► platform   on every rev change
platform ──GET /api/v1/state──────────────────────────────────────► board      heartbeat, every 60 s
platform ──GET /api/v1/log────────────────────────────────────────► board      as today (events)
```

**Firmware 2.1.0** (garage controller):

- New stored setting `hub_url` (empty = push off; `http://<IPv4>[:port]/path` only — a hostname would
  need a DNS lookup that the connect timeout does not bound, and `.local` names do not resolve through
  the module; no spaces or CR/LF, since it goes into a request line and a `Host` header; up to 95
  characters), changed with `POST /settings` like the others and shown by `GET /settings`.
  `handleSettings` must include it in its "anything changed" comparison. The settings format gets a new
  version (GAR3): `begin()` reads GAR3, then GAR2 (2.0.3–2.0.6), and keeps the GAR1 path (2.0.0–2.0.2),
  with `hub_url` empty for the older ones. The record grows from ~204 to ~312 bytes, within the
  1024-byte flash block.
- `/info` adds `"push": true` (capability), so the platform knows the board can push.
- `/state` adds `wifi.ssid` and `push: {"state": "off" | "ok" | "failing", "fails": n}`. Neither bumps
  `rev`. `fails` counts **consecutive** failed pushes, goes back to 0 on the first success and
  saturates instead of wrapping around.
- Push loop, in the main loop (the door logic runs in the 100 Hz timer interrupt and is not affected):
  when `rev` changed and no push is in flight, build the current `/state` and `POST` it to `hub_url`
  with `Authorization: Bearer <token>`. Changes that arrive while a push is pending are folded into the
  next one (the latest state is what is sent).
- How the connection is made (WiFiS3, core 1.6.0, module firmware 0.6.0 — checked by the refutation):
  - one long-lived static `WiFiClient`, `stop()` on **every** path, failed connect included: the module
    has 8 client slots and a failed `connect()` does not free its slot, so a local client that is not
    stopped leaks one per failure until pushes and network updates fail;
  - `setConnectionTimeout(~800 ms)` (sends `+CLIENTCONNECT` with a timeout; plain `connect()` waits up to
    the 10 s modem timeout, as `fwupdate.cpp`'s check does today);
  - **and** `modem.timeout()` cut to that limit plus a margin around `connect()`, then restored: WiFiS3
    1.6.0 does not recognise the module's `ERROR` answer, so without it every failed connect waits the
    full 10 s whatever the connection timeout (found on the bench on 2026-12-15 by the `fwupdate.cpp`
    fix; garage `NOTES.md`, "Library bug");
  - the whole request (headers and JSON) built in one buffer and sent with one `write` (each `print` is
    a separate modem command that may wait up to 10 s);
  - the answer awaited for a bounded time with `watchdog::heartbeat()` inside the wait loop.
  Worst case per attempt: about 1–2 s of main-loop stall (web page and API slower for that moment),
  never a watchdog reset.
- After a failure it backs off (5 s doubling to 60 s) and then **keeps retrying with the current state,
  even when `rev` has not changed, until one push succeeds**: otherwise `push.state` would stay
  `failing` (and the platform would poll that board every 2 s) until the next door or light change.
- Any 2xx answer is a success (the platform answers 202 to pushes it ignores during an update; the first
  push after an update must not start a back-off).
- Push stays `off` without token, without `hub_url`, without WiFi, in setup mode (access point), and
  during a firmware update.
- Separately, `fwupdate.cpp`'s URL check has the same slot leak and unbounded connect today: it gets its
  own `/fix` before phase B.

**Platform:**

- `POST /api/devices/push/<instance id>` (no session; another id answers 404): the body carries `device_id` and the state; the bearer token
  must match the stored (encrypted) token of that device (constant-time compare). When a rotation the
  board did not confirm left a stored previous token, that one is accepted too, and a push signed with
  it settles which token the board holds: the handler writes that swap itself in the database, it does
  **not** call `service.settle_token` (which asks the board). In a normal rotation the board saves the new token and may
  push with it before the platform has stored it: that push gets 401 and the next push or heartbeat
  heals it (tested, not prevented). Small body limit, the body must pass `storable()`, a per-IP rate
  limit before the token check and a per-device one after it (a limit keyed only on the unauthenticated
  `device_id` would let anyone silence a device). Unknown device or bad token: 401, logged without the
  token.
- **The push handler never calls the board** (the board is waiting for its answer and cannot serve a
  request). It applies the state like a poll (`rev` check, store, bus events, online). When the state
  shows a restart (the case where polling re-reads `/info` and forces a lower `rev`), it stores nothing
  and wakes the device's poller task to do the restart read: the supervisor keeps a per-device wake
  event that the task's sleep waits on (a no-op when polling is not running, as in tests). A push that
  arrives while the device is being updated (`is_updating`) is answered 202 and ignored: the update flow
  follows the board itself.
- **Shared apply path** (poll, push, refresh, commands), one conditional update:
  - `state`, `rev`, `uptime_s` and a new `state_at` (when that state was read) are written together,
    only when the stored `rev` is null or **lower or equal** (same-`rev` answers carry the ticking
    values and must keep being stored), or on a forced restart read. A command's slower commit can then
    not overwrite a newer pushed state; with a 60 s heartbeat nothing would heal it for a minute.
  - `last_seen_at` is written on its own (any answer proves the board is there). `uptime_s` is no longer
    written for a rejected state: storing a rebooted board's low uptime from a command answer hides the
    restart from `restarted()` (refutation N5).
  - *Amended 2026-12-23 (fix/restart-after-outage):* a restart whose computed boot is before the stored
    read (with 5 s + 1 % of the uptime for clock drift) is an ordinary read, not a turned-down restart: after
    hours without reads the drift alone made a running board look restarted and froze its state.
  - The forced restart write is guarded too, on when the board booted: it writes only while
    `state_at IS NULL OR state_at < boot + REBOOT_SLACK_S`, with `boot = read time − new uptime_s`,
    i.e. the stored state predates this boot. The slack is **added** (the boot estimate is only
    accurate to a second or two, and the last state before a restart is often read 1–2 s before it);
    the migration fills `state_at` from `last_seen_at` for existing devices, and the null case covers
    any left. A second writer detecting the same restart within the slack can still publish `Rebooted`
    twice: accepted (rare, and it only repeats a "restarted" entry). That covers both of `restarted()`'s cases (lower uptime, and a restart
    while offline longer than the previous uptime), and of a refresh and a poller that both detect one
    restart only the first writes (its `state_at` is after the boot).
  - The row is read with `SELECT … FOR UPDATE` and `populate_existing=True` (or
    `db.refresh(device, with_for_update=True)`) in the same transaction, so the writer compares against
    the current row and not a copy loaded before the board call (the command path keeps its device in
    the session while it waits). The lock is taken **after** the board answered, never while waiting
    for it, so a push never waits behind a command. The writer then knows the previous `rev` and
    whether it changed anything; `StateChanged` / `Rebooted` are published only when this
    write changed `rev` or stored the restart, so two writers carrying the same answer do not both
    report it.
- `Device` gets the board's push capability (`/info.push`) and its last reported `push.state` (columns
  and migration), used by the poller, provisioning and the UI.
- **Platform identity in the push URL.** Each platform generates a random instance id once (16 hex
  characters, so the longest `DEVICE_BASE_URL`, 48, plus `/api/devices/push/` and the id stays within
  the board's 95) and keeps it in the database; its push URL is `DEVICE_BASE_URL + /api/devices/push/<instance id>`. A `hub_url`
  is "own" when it carries this instance id, whatever its host and port, so a changed
  `DEVICE_BASE_URL` (a new NAS address) is simply rewritten. The endpoint answers only its own id.
- **Provisioning `hub_url`**: once per device per process start (on its first successful read) and again
  whenever `/info` is re-read after a restart, if `/info.push` is true the platform reads `/settings`
  and writes its push URL when `hub_url` is empty, is its own (with an outdated address), or the board
  has been failing for a while: `push.fails` ≥ 5 consecutive failures (with the back-off, several
  minutes; one failed push on a weak link is not enough). Otherwise another live platform receives the
  pushes: it leaves it, marks the device "pushes elsewhere" (polled every 2 s) and the device page
  offers admins "Take over" (`POST /api/devices/{id}/push/take-over`). A heartbeat of an "own" device
  that finds a `rev` it did not receive by push also re-checks (the board may have been taken over by
  another platform: it then becomes "elsewhere"). The failing rule is also checked
  on **every** read of a device marked "elsewhere", so when the other platform goes away for good (a dev
  stack that stopped) this one takes the board back within minutes instead of at its next restart. (`online`
  survives platform restarts, so "when it comes back online" would miss a changed `DEVICE_BASE_URL` and
  boards already online at the 2.1.0 upgrade.)
- **Push needs an IPv4 `DEVICE_BASE_URL`** (the board will not resolve names, see the firmware). With a
  hostname the boards stay on polling and the status block says why; `docs/configuration.md` and
  `deployment.md` (which already uses `http://<NAS LAN IP>:<port>`) state it. The dev and E2E compose
  files give the app container a fixed address on their network and set `DEVICE_BASE_URL` to it, so both
  stacks use push. E2E: an address in 172.31.250.16–.127 (outside the scanned 172.31.250.0/28 and the
  Docker `ip_range` 172.31.250.128/25). Dev gets its own network, 172.31.251.0/24, which does not overlap
  E2E's, so both stacks can run at once.
- `DeviceOut` adds `state_age_s` (server-side `now - state_at`), so the browser can advance the ticking
  values from the moment it received the answer, without depending on the phone's clock. A command's
  answer carries a fresh state too: `CommandOut` gets `state_age_s` (0) and the frontend's cache write
  after a command (`useCommand`) uses it, so the counters restart from the command's answer.
- Poller: a board with push enabled and `push.state == "ok"` is read every `HEARTBEAT_S` (60 s,
  configurable); any other board keeps `POLL_INTERVAL_S` (2 s). A failed heartbeat falls back to the
  existing quick retries and offline rule, so an unreachable board is marked offline within about 75 s
  (today about 6 s). A push from a board marks it online at once.
- The event log is still read every `LOG_READ_EVERY_S`, and right after a push or heartbeat that shows a
  new `rev` (as polling does now).
- The simulator implements `hub_url`, `push` and `wifi.ssid`, so the dev stack and the E2E suite use
  push without hardware.

The browser keeps reading the platform as today (that is browser ↔ platform traffic, not the boards').

## Scope

### Included

- Phase A: bottom bar, routes and redirects, device list for all, unified device page, dashboard card
  header, refresh endpoint and buttons, `/api/system/status`, Settings page, users under Settings,
  firmware sync status stored, i18n (es, en, gl), tests and E2E updated.
- Phase B: firmware 2.1.0 (`hub_url`, push loop, `/info.push`, `/state.wifi.ssid`, `/state.push`,
  settings migration, host tests, README/NOTES), platform push endpoint, heartbeat, `hub_url`
  provisioning, simulator, E2E, a release, bench-board checks.

### Not included

- Home Assistant integration (its own plan; push makes it `local_push`).
- Server-sent events or websockets from the platform to the browser.
- Changing the board's HTTP server (`Connection: close`, one connection at a time).
- The sound-system controller.
- Updating the production board: the user does it after the bench checks.

## Affected areas

| Area | Impact |
|------|--------|
| `platform/frontend` | BottomNav rebuilt; routes, redirects; `DevicesPage` and `UsersPage` moved; `DevicePage` absorbs `DeviceSettingsPage`; dashboard card; refresh buttons; new Settings page; i18n; tests |
| `platform/backend` | `POST /devices/{id}/refresh`; `GET /system/status`; firmware sync status (migration); phase B: push endpoint, heartbeat in the poller, `hub_url` provisioning, new settings `HEARTBEAT_S` |
| `platform/simulator` | Phase B: `hub_url`, push, `wifi.ssid`, `/info.push` |
| `platform/e2e` | New routes and labels; bar does not move; refresh; phase B: push against the simulator |
| `devices/garage-iot-controller` | Phase B: firmware 2.1.0, README (API, settings, push), NOTES |
| Docs | Platform README, `docs/configuration.md` (`HEARTBEAT_S`), root README roadmap |

## Implementation order

**Phase A — Navigation and pages** (`feat/navigation-and-push-a`)

> **Implemented** (2026-12-14, T023–T029). Deviations: the devices list keeps a table on wide screens and
> moves firmware, IP and signal under the name on narrow ones; Settings shows a failed status read on the
> page (no repeated toast); `SignalValue` and the time helpers (`formatAgo`) are shared under `devices/`.

1. Backend: refresh endpoint (shared read/apply under the host lock, in-flight future, rate limit);
   firmware sync status stored; `/system/status`.
2. Frontend: routes, redirects and the new bottom bar (order, labels, slots, tile).
3. Frontend: unified device page (info section, admin sections moved, refresh button) and dashboard card
   header.
4. Frontend: devices list for everyone (admin actions kept) and catalogue under Devices.
5. Frontend: Settings page (status block, users under Settings).
6. E2E and docs.

**Phase B — State push and heartbeat** (`feat/navigation-and-push-b`)

> **Implemented** (2026-12-15, T030–T037). Deviations: a restart is always stored as a new state, even
> when it keeps the same `rev` (T033); the firmware has no "update running" off condition, since an update
> runs inside one web-server call and the push loop never runs during it, and it pushes only while the
> web server is idle; a new `hub_url` or token is pushed to at once, without the back-off (T031); the
> browser counts each answer from when it arrived (T036); the simulator's uptime counts real seconds
> whatever `SIM_SPEED`, as a board's does, because the restart rule dates boots from it (found by the
> push E2E spec, T037).

7. Firmware 2.1.0: `hub_url` setting and migration, `/info.push`, `/state.wifi.ssid` and `/state.push`,
   push loop with bounds and back-off; host tests; README and NOTES.
8. Simulator: the same contract.
9. Platform: shared apply path (conditional update, `state_at`, winner publishes), instance id, push
   endpoint, wake event, heartbeat, `hub_url` provisioning and take-over, fixed app address in the dev
   and E2E stacks; status shows push.
10. Frontend: "followed by push / polling / pushes elsewhere" in the device info and the status block,
    "Take over" for admins, ticking values advanced in the browser.
11. E2E, release `garage-v2.1.0`, bench-board checks, docs.

## Testing strategy

- **Backend** (pytest against Postgres and the simulator, an HTTP mock for errors): refresh (role
  checks, coalescing, 1 s reuse, errors do not flip offline, never two requests to one board at once);
  status (fields per role, firmware sync recorded); phase B: push auth (good token, stored previous
  token settles an unconfirmed rotation, the new token pushed before the platform stored it gets 401
  and heals, bad token, unknown device, oversized or unstorable body, per-IP and per-device limits),
  the push handler never calling the board, a restart push waking the task, pushes during an update
  ignored, the `rev` compare-and-set against a slow command commit (a push committed during the
  command's board call is not overwritten; same `rev` still stored; a command after a restart does not
  hide it; a restart while offline longer than the previous uptime is stored; the first restart after
  the migration is stored; a restart right after a state read is stored; only the winner publishes), the token swap written without
  calling the board, the wake event, provisioning by instance id (changed `DEVICE_BASE_URL` rewritten,
  failing board taken over, live other platform left alone, take-over), heartbeat interval switch, lost
  push repaired by the heartbeat, offline timing, `hub_url` provisioning once per process start and
  after a restart, only for `push: true` boards and IPv4 `DEVICE_BASE_URL`.
- **Frontend** (Vitest + Testing Library): tabs per role and their order; current tab on sub-pages;
  slots never change width; device page sections per role; settings query only for admins; refresh
  button states; Settings page per role; redirects.
- **E2E** (Playwright, production image + simulators): navigation through the five tabs at 390 px with
  the link boxes unchanged after each click (the probe that reproduced the jump, as a test); a user sees
  device info but no admin sections; an admin sees them; refresh; Settings status; old URLs redirect;
  phase B: a door command shows up through push with a 60 s heartbeat.
- **Firmware host tests**: settings migration from GAR1 and GAR2; `hub_url` validation and the
  settings "changed" comparison; push scheduling (coalescing, one in flight, back-off, retry with the
  current state until one push succeeds, `fails` consecutive / reset on success / saturating, no push
  without token / URL / WiFi, in setup mode or during an
  update); the client stopped on every path; `rev` unchanged by RSSI and push status; JSON shapes of
  `/state` and `/info` (the simulator's contract test reads them).
- **Bench board** (`garage-33ad84`, must be plugged in): push reaches the platform; the platform
  stopped, firewalled (connect timeout) and slow — the web page and API stay responsive, the push
  backs off, the board never resets by watchdog; a USB → network update from 2.0.6 keeps the settings;
  the heartbeat marks it offline when unplugged. Then the user updates the production board.

## Risks

- **An outgoing connection can stall the board.** The WiFi module serves both the board's server and its
  client over one UART. The library allows a bounded connect (`setConnectionTimeout`, present in core
  1.6.0 and module firmware 0.6.0), and the push follows the rules above (one client, always stopped,
  one write, heartbeat while waiting, back-off). The door logic is in the timer interrupt and the
  main-loop watchdog allows 60 s, so the worst case is a slow web page for a second or two, not a
  stuck door — the bench checks (platform stopped, firewalled, slow) decide phase B.
- **Module hangs and slot leaks.** The module's own download command is known to hang on some failures
  (README, OTA section): the push uses a plain `WiFiClient`. Its 8 client slots are only freed by
  `stop()`: a leak shows as every push and network update failing until a reset (host test and bench
  check after many failures).
- **Offline detection gets slower** (about 75 s instead of 6 s) for push boards. Accepted for a garage
  door; `HEARTBEAT_S` is configurable.
- **Token over plain HTTP** board → platform, as already platform → board; LAN only, documented.
- **Settings format change.** A bad migration would lose the WiFi settings (USB to fix). Host test plus
  a bench update from 2.0.6 before any release.
- **Route move.** Every test and E2E that uses `/admin/*` changes; redirects keep users' bookmarks.

## Refutation

First pass (2026-12-10): **REFUTED**, 11 objections, all resolved in the design above.

| # | Objection | Resolution |
|---|-----------|------------|
| O1 | Copying `fwupdate.cpp`'s connect is neither bounded (10 s modem timeout) nor safe (a failed connect leaks one of 8 module slots); several `print`s multiply the wait; hostnames are not bounded | One static client stopped on every path, `setConnectionTimeout`, one `write`, heartbeat while waiting, IPv4-only `hub_url`. `fwupdate.cpp` gets its own `/fix` |
| O2 | Handling a restart inside the push would call the board while it waits for the answer; pushes during an update undefined | The push handler never calls the board; a restart wakes the poller task; pushes during an update are ignored |
| O3 | "Stops retrying old states" leaves `push.state` failing for hours and the board polled every 2 s | Retry with the current state after the back-off until one push succeeds |
| O4 | Refresh through the poller task is complex (no way to hand it a request; not running in tests) | Shared read/apply under the existing `host_lock`, in-flight future, 409 during updates, per-user rate limit |
| O5 | Provisioning "on coming back online" misses boards already online (`online` survives restarts) and a changed `DEVICE_BASE_URL` | Once per device per process start, and after every restart read |
| O6 | Values that tick without `rev` (`door.since_s`, `light.remaining_s`, `uptime_s`) freeze for 60 s on push boards | The browser advances them (user decision) |
| Q | A board registered in two platforms would have its `hub_url` overwritten back and forth | Set only when empty or own; otherwise "Take over" (user decision) |
| O7 | A command's slow commit can overwrite a newer pushed state, and nothing heals it for 60 s | Compare-and-set on `rev` in the shared apply path |
| O8 | The rotation race goes the other way (new token pushed before stored); rate limit keyed on unauthenticated `device_id`; `storable()` | Documented and tested; per-IP and per-device limits; `storable()` |
| O9 | `hub_url` missing from the "changed" comparison; GAR1/GAR2/GAR3 chain; CR/LF; setup mode | All in the firmware design |
| O10 | A `database` status field can never say "error" | Dropped |
| O11 | `/info.push` has nowhere to live | `Device` columns and migration |

Second pass (2026-12-10): **REFUTED**, the first-pass fixes hold; 10 new objections, resolved:

| # | Objection | Resolution |
|---|-----------|------------|
| N1 | IPv4-only push disables push in the dev and E2E stacks (`DEVICE_BASE_URL` is a hostname there) | Fixed app address in both compose files; docs and status say push needs an IP |
| N2 | "Own URL" by full URL makes the platform's old address look like another platform after `DEVICE_BASE_URL` changes | Instance id in the push path; also take over a board whose push is failing |
| N3 | No correct "read at" time for the browser to advance ticking values | `state_at` stored with the state; `state_age_s` in `DeviceOut` |
| N4 | "Only when lower" would drop same-`rev` answers that carry the ticking values | Lower **or equal**; `state`, `rev`, `uptime_s`, `state_at` written together |
| N5 | A command storing a rebooted board's low uptime hides the restart | `uptime_s` written only with an accepted state; `last_seen_at` on its own |
| N6 | The push handler calling `settle_token` would call the board | The handler writes the swap itself |
| N7 | No mechanism to wake a device task | Per-device wake event in the supervisor; no-op without polling |
| N8 | Refresh and poller could both report one restart | The conditional update reports the winner; only it publishes |
| N9 | Step 1 contradicted the design | Reworded |
| N10 | The board must treat 202 as success | Any 2xx is success |

Third pass (2026-12-10): **REFUTED**, N1–N10 hold; 5 new objections, resolved:

| # | Objection | Resolution |
|---|-----------|------------|
| P1 | Taking over on one failed push lets a dev stack grab the board on a weak link; production, marked "elsewhere", never re-checks and stays on 2 s polling | Failing means `push.fails` ≥ 5; the rule is checked on every read of an "elsewhere" device |
| P2 | Forced restart writes and same-`rev` writes could both "win" and publish twice | Restart write guarded on uptime; previous `rev` read with `FOR UPDATE`; publish only on a real change |
| P3 | Instance id length vs the 95-character `hub_url` | 16 hex characters |
| P4 | Fixed addresses could collide with the E2E scan range / `ip_range`, and a dev subnet with E2E's | E2E app in .16–.127; dev on 172.31.251.0/24 |
| P5 | After a command the browser counts from the old age | `CommandOut.state_age_s` and the `useCommand` cache write |

Fourth pass (2026-12-10): **REFUTED**, P1, P3–P5 hold; 3 objections, resolved:

| # | Objection | Resolution |
|---|-----------|------------|
| Q1 | The uptime guard blocks a restart that happened while offline longer than the previous uptime | Guard on boot time: stored `state_at` earlier than `read time − uptime` |
| Q2 | `FOR UPDATE` alone does not refresh the command's in-session device; a lock held during the board call would delay pushes | `populate_existing` / `refresh(with_for_update)`; lock only after the board answered; test with a push during the command |
| Q3 | `push.fails` semantics undefined | Consecutive, reset on success, saturating; host-tested |

Fifth pass (2026-12-10): **REFUTED**, Q1–Q3 hold in principle; 2 detail objections, answered here
(no structural change, so no further pass):

| # | Objection | Resolution |
|---|-----------|------------|
| R1 | A null `state_at` (existing devices) makes the boot guard refuse their first restart | Guard `state_at IS NULL OR …`; migration fills it from `last_seen_at`; tested |
| R2 | Slack direction: subtracting it refuses ordinary restarts; adding it allows a rare duplicate `Rebooted` | Added; the rare duplicate is accepted and written down |

Phases A and B: the design holds after five passes; every objection is resolved or answered above.
