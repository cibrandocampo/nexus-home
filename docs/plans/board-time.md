# Board time: real dates in the device API

Status: approved by the user on 2026-12-24.

> **Implemented** (2026-12-24, T055–T065, `feat/board-time`). Deviations and additions: the network list is sent in parts to free RAM
> (T065, asked by the user); after a firmware update the platform reads the board at once (found on the bench, T063). Not released:
> the steps are in the garage's `NEXT_SESSION.md`. Still open: a power cut and `/health` in setup mode on the bench board, and production.

## Context

The garage board has no clock. Everything its API reports is relative to a 100 Hz tick counter that runs
about 0.11 % slow: `uptime_s`, the door's `since_s`, the light's `remaining_s`, each log event's `t`, the
network list's `age_s`. Every client turns those ages into dates on its own. The platform also uses them
to tell restarts apart and to order states. On 2026-12-23 that froze the production board's stored state
for good: after the NAS's nightly 7 h outage, the board's uptime was 25–60 s behind the platform's
expectation, every read looked like a restart, and every write was turned down. PR #87 patches that one
rule. This plan removes the cause.

The full investigation is in [board-time-context.md](board-time-context.md): the incident, the code
paths, a first design that was dropped, the refutation findings that still apply, and every decision
taken with the user on 2026-12-23.

**Principle (user):** no API communication without a real date. Instants are UTC ISO 8601, stamped by
the board when they happen. Counters may travel alongside as information, never as a timestamp.
Restarts and order never depend on any clock.

## Decisions confirmed with the user

| Topic | Decision | Why |
|-------|----------|-----|
| Who stamps | The board stamps each event when it happens. The platform stamps what it receives with its own clock (`state_at`, `last_seen_at`, receipt). | Only the board is there when something happens: an event at 03:00 with the NAS off is read at 08:00. |
| Time source | Every request the platform makes to the board carries its time in a header. The board corrects when off by more than 2 s. | Pushes happen only on changes and can be days apart; the 60 s heartbeat never stops while the platform is up. |
| Browser time | The board's web page sends the browser's time in the same header, with the token. | A board without a platform gets dates as soon as someone opens its page. |
| Token everywhere (2026-12-24) | **Every API endpoint needs the token, GET or not. Only a new `GET /health` works without it.** | Reading the door's state and history is private too. |
| Trust in the time (2026-12-24) | A valid token is enough: its time is trusted, whoever sends it. No priority between platform and browser. | Simpler; whoever holds the token can already open the door. |
| No source | No NTP client of any kind. A board that has received no time has null dates. The only case without a date is a board used only by API clients that send no time. | NTP by name blocks the board 10–15 s per failed lookup; the module's NTP has a fixed server. |
| What the API carries | Both: each instant as a date (null while the board has no date) and the existing counter fields, unchanged. | The board's page shows relative times from the counters, with or without a date. |
| The board's page | Relative times only ("5 min ago", "3 h ago", "2 d ago"), never clock times. | They work with or without a date and the counter is accurate over minutes. |
| Before the first date | Events, the door change and the boot are dated once, backwards from the counter, when the first time arrives. Pushes do not wait for a date. | The error is 0.11 % of the wait, and the user accepts it. |
| Residual error | The user accepts approximate dates before the first sync and between syncs. | |
| Restart and order | Restart is a changed `boot_id`; order within a boot is `rev`; log entries carry a per-boot `seq`. Dates never decide which state is newer. | Clocks drift and jump; counters in RAM do not lie about their own boot. |
| Log de-duplication | By `boot_id` and `seq`: the platform stores the entries after the last `seq` it has. | Exact; replaces today's content-overlap heuristic. |
| Old firmware | Required: the new platform drops all uptime logic. A board on 2.2.0 or older is shown as "firmware update needed", its state is still shown, and nothing else is tracked until it is updated. | Two boards exist; one code path. |
| Order of work | This plan before finishing the email settings. | It fixes the data the platform stores. |
| Home Assistant | Not in this plan. The board's dates will be available to it. | Later work. |

Decided by Claude (no user question needed; reasons given):

- **Header**: `Nexus-Time: 2026-12-23T17:00:00.123Z` (UTC, milliseconds). `Date` cannot be set from a browser's
  `fetch` and has 1 s resolution; the `X-` prefix is deprecated (RFC 6648).
- **`boot_id`**: 8 lowercase hex characters from the hardware random source (`SATSE.random`), drawn at
  boot. A string avoids the signed 32-bit database limit and any JSON number handling.
- **Dates in answers have whole seconds** (`2026-12-23T17:00:00Z`), like today's counters; the header
  has milliseconds so the board's comparison is not rounded twice.
- **Corrections are steps**, not slews: a date stamped before a correction keeps its value. Dates of one
  boot may therefore go back by a few seconds around a correction; order comes from `seq` and `rev`.
- **The board logs large corrections** as a `clock_set` event (see Design), so clock trouble shows in the
  history without a new channel.
- **The network list's `scanned_at`** is computed when the answer is built (current date minus the
  list's age). The list is seconds old and is not an event that is stored.
- **The light's `off_at`** is a prediction (current date plus `remaining_s`), null when the light is not
  timed or the board has no date.
- **The platform's own pages keep their counters** for the live "for 5 min" displays (`since_s`,
  `state_age_s`): they are relative and need no date. Stored history uses the board's dates.
- **Firmware 3.0.0, not 2.3.0**: requiring the token on reads breaks older clients, platform 1.2.x included. The
  path stays `/api/v1`; everything else in the answers is additive.
- **`/health` content** (user, 2026-12-24): `{"status": "ok", "id": "garage-ddeeff"}` and nothing else. The `id` identifies the
  board before a token is sent to it, and its prefix gives the device type.
- **Two things that are not endpoints of the normal API stay open**: the page's HTML at `/` (it holds no data and
  has to ask for the token), and setup mode (it needs the jumper on the board, and is where the token is created).
- **A board with no token stored** answers only `/health` and `POST /settings`, so the platform can still give it
  its first token (user decision of 2026-11-27).

## Design

```
 platform ── every request: token + Nexus-Time ──► board ── clock::offer() ──► stamps events
    ▲        (/state every 60 s, /log, commands…)   │ ▲
    └───────── push on change: boot_id, dates ──────┘ │
 browser (board's page) ── token + Nexus-Time ────────┘
 anyone ── GET /health, no token: identity only
```

### Board (firmware 3.0.0)

- **Token on every endpoint** (`http.cpp`): one check at the top of `handle()`, before any branch, instead of one
  per endpoint. Without a valid token the answer is 401. Exceptions: `GET /health`, the page at `/`, setup mode, and
  `POST /settings` on a board that has no token.
- **Clock module** (`clock.cpp`/`.h`, new). Keeps a 64-bit offset (`epoch_ms − ticks × 10`). The main loop writes the
  offset, and fills in missing dates, inside one interrupt lock; the timer interrupt only reads it.
- **Which times are accepted** (`offer(epoch_ms)`, called right after the token check, so that same answer already
  carries dates). The sender is always trusted; these rules only handle **delay in the network**:
  - no date yet: accepted, and everything without a date is dated backwards from its ticks;
  - more than 2 s **ahead** of the board: accepted at once. A header arrives late, never early, and the board's
    counter runs slow;
  - more than 2 s **behind** the board: accepted when the next header agrees with it (within 2 s). A request that
    waited behind a WiFi scan (6.7 s) or a page load (up to 5.7 s) carries an old time, and one alone must not
    move the clock back.
- **`clock_set` event**: logged for the first date after a boot, and for corrections of 10 s or more at most once an hour,
  with the correction in seconds as `value` and `api` as `source`. It does not change `rev`. Routine corrections (about 48
  a day at 0.11 %) are not logged: they would fill the 64-entry log.
- **`boot_id` never repeats**: read with `SATSE.random` once the WiFi module is up and before the server starts. The call
  returns 0 and leaves the buffer untouched on failure, so the result is checked and retried. If it still fails, the id
  comes from a boot counter in its own data flash block, written only in that case.
- **Garage core** (`garage.cpp`): each log entry gains `at` (epoch seconds, `uint32`, 0 = unknown), stamped
  in `record()`. The door's last change and the boot get a stamp too. **`seq` is not stored**: one counter
  of all entries since the boot gives it (the newest entry is `total`, the one before `total − 1`).
- **Answers** (fields are only added):
  - `/state` and the push body: `boot_id`, `time`, `booted_at`, `door.changed_at`, `light.off_at`;
  - `/log`: `boot_id`, `time`, and per entry `seq` and `at`;
  - `/networks`: `scanned_at`. `/info` is unchanged.
- **RAM is the tight constraint.** The 2.2.0 build has only **576 bytes** free between the fixed 8 KB heap and
  the stack (measured with a link test; the "69 %" in NOTES misses the heap). So `/log` is **streamed**:
  entries are copied one by one by `seq` under a short lock, formatted into the existing `body` buffer and
  sent as it fills, with no `Content-Length` (the closed connection ends the answer). An entry overwritten
  meanwhile ends the list.

  | Change | Bytes |
  |--------|-------|
  | `at` in 64 log entries | +256 |
  | Push request buffer (needs about 690 of body, has 672) | +256 |
  | HTTP request buffer (the new header is about 56) | +128 |
  | Clock state, stamps, counter | about +80 |
  | Static 64-entry copy in `respondLog()`, removed | −768 |

  The link itself is the check: the build fails when it does not fit. NOTES' RAM figures are corrected.
- **Formatting**: the board's `printf` (newlib-nano) has no 64-bit support, which a host test would not
  notice. Dates are formatted from 32-bit parts. JSON keys are written only in `http.cpp` and `api.cpp`, where
  the contract test looks for them.
- **Web page** (`web.h`): without a stored token it shows a form that asks for it, once, instead of data; today's
  `prompt()` would come back with every poll. A refused token brings the form back. Every `fetch` then sends the
  token and `Nexus-Time`. Times become relative only, computed from the counters.
- **Setup mode**: no token, so no time. Nothing changes. A board without a token answers 401 with the code `no_token`
  (`unauthorized` otherwise), so its page points to the platform or the setup mode instead of asking for one.

### Platform (1.3.0)

- **`client.py`**: every request to a registered board carries its token and `Nexus-Time`; today `state()`, `log()`
  and `info()` carry neither. The time is stamped **after** taking the host's lock, so it does not age in the queue.
- **Identity through `/health`**: the scan, "is it still there" and changing the address use it instead of `/info`. An
  answer counts as a board only when `id` has the form of a known device type. On a 404 or 405 (2.2.0 answers 405) all fall back
  to `/info`. The scan shows only the `id` of a new 3.0.0 board; name, model and version come from the database for
  registered ones, and from `/info` once the board is added.
- **Adding a device**: `/health`, then the token, then `/info` with it. Without a token from the admin, the platform tries
  to give the board its first one (`POST /settings`); a 401 means it already has one, and the admin is asked for it.
- **The token only goes to the right board**: `client.py` checks the `id` in `/health` before sending a token to a host
  that is not confirmed. Any failed or refused request clears the confirmation, so polls, history, commands,
  settings and updates are all covered.
  The check and the request it guards go inside one hold of the host lock, which cannot be taken twice (it would hang
  every request to that board). A wrong `id` raises `device_mismatch` and nothing is sent.
- **A refused token is not "offline"**: a 401 keeps the device online and marks it `token_refused`, and the page asks
  for the token to be entered again. The next accepted read clears the mark. It is not set while a rotation is in
  progress; with an unconfirmed rotation, the poller settles the token first (`settle_token`).
- **`state.store_state`** is the only judge, under the row lock, and uses **no clock**. Every answer and push gets a
  number from an in-memory counter when it is received (the platform runs as one process):
  - received before the stored state: a late answer, dropped. After a platform start there is no order to compare
    with; the rules below still apply;
  - same `boot_id`, `rev` not older: stored;
  - another `boot_id`: a new boot;
  - same `boot_id`, lower `rev`: two answers may have crossed on the network, so the poller reads once more. Still
    lower: a new boot (this covers a repeated `boot_id`).
  Nothing here can freeze: a fresh read by the poller always ends up stored.
- **Only the poller stores a new boot** (`store_state` has a flag that only it sets). It reads `/info` first (identity,
  `sw_version`), then stores, applies the info, publishes `Rebooted` and decides provisioning. A push (202) or a
  command's answer that looks like a new boot is not stored: it wakes the poller. The first state ever stored for a
  device is not a restart: no `Rebooted`. `poller.restarted`, `REBOOT_SLACK_S` and all uptime arithmetic go away.
- **Boots**: every new boot creates a `device_boots` row, and the poller creates it if it is ever missing for the
  current `boot_id`. The column is not unique, so even a repeated id gets its own row.
  `started_at` is the board's `booted_at`, filled in by a later read when the first one had none.
- **History**: a log goes to the newest boot row with its `boot_id`, so a log of the previous boot that was on its way
  during a restart is not lost. History never creates a row: a log of an unknown boot waits for the poller. Entries
  above `last_seq` are stored oldest first, **stopping at the first one without a date**, so `last_seq` never passes
  an entry that was not stored.
- **Command attribution**: a command may now be up to 4 s after its event (2 s today): the board may be 2 s
  behind, and dates have whole seconds.
- **Firmware updates**: the watcher reads `/state` just before the POST and takes its `boot_id` (none on 2.2.0). The board
  is back when it answers with a different one; going from one to none (back to 2.2.0) or from none to one counts. An
  update between two versions older than 3.0.0 is no longer followed.
- **Old firmware** (no `boot_id`): the last answer received wins and `devices.boot_id` is cleared, `firmware_outdated` is
  set in the API, the pages show "Firmware update needed" with the update available, and history skips the device.
- **Clock disagreement**: a push whose `time` is more than 10 s from the platform's clock is logged as a warning.
- **Migration**: `devices.boot_id`; `device_boots.board_boot_id` and `last_seq` (nullable), `started_at` nullable;
  `device_events.seq` (nullable). `last_uptime_s` and `last_read_at` are dropped; the downgrade recreates them
  with values that make 1.2.x start a new boot. Old rows stay as they are.
- **Simulator and fake board**: the same rules, dates, `seq` and `clock_set`.

### Deployment order

1. Platform 1.3.0 on the NAS. Both boards are on 2.2.0: they show "Firmware update needed" and their
   state keeps updating; history pauses.
2. Bench board to 3.0.0 from the platform (Claude may do it). Checks below.
3. Production board to 3.0.0: the user runs it (from the platform or `tools/update.sh`). The update
   restarts the board, so its first `boot_id` is new to the platform and no event is stored twice.

PR #87 may be merged and released before this; this plan removes its code.

## Scope

### Included

- Firmware 3.0.0: clock module, header handling, dates and `boot_id` in every answer, `seq`, `clock_set`,
  streamed `/log`, the web page's header and relative times, README and NOTES.
- Platform 1.3.0: `boot_id`-based storage and restarts, the header on every request, history by
  `seq`, updates by `boot_id`, old-firmware mode, migration, simulator, fake board, pages
  ("Firmware update needed"), docs.
- Host tests, simulator and backend tests, the end-to-end suite where it covers devices, bench checks.

### Not included

- Home Assistant integration.
- NTP of any kind; showing clock times on the board's page.
- Changing the platform's live "for 5 min" displays.
- Rewriting history stored before the migration.
- Email settings and the door-open PIN (separate plans).

## Affected areas

| Area | Impact |
|------|--------|
| `devices/garage-iot-controller/firmware` | New `clock` module; `garage` log entry and door stamp; `http` header handling and buffers; `api` JSON; `push` buffer; `web.h` header and relative times; `config.h` 3.0.0 |
| `devices/garage-iot-controller/test` | Host tests: clock parsing and formatting, the offer rules (2 s, two that agree), back-dating, `seq`, maximum-width answers |
| `devices/garage-iot-controller` docs | README API (examples with the new fields, the header), NOTES (decisions), NEXT_SESSION |
| `platform/backend/app/devices` | `state`, `poller`, `push`, `client`, `history`, `commands` (wider window), `models`, `schemas` (`firmware_outdated`) |
| `platform/backend/app/firmware/updates.py` | Return after an update by `boot_id` |
| `platform/backend/alembic` | One migration |
| `platform/backend/tests` | `fakeboard`, state store, poller, push, history, commands, updates |
| `platform/simulator` | Board behaviour and contract test |
| `platform/frontend` | "Firmware update needed" on the device page and list; `clock_set` in `eventLabels.js`; "token refused"; i18n (en, es, gl) |
| `tools/update.sh`, `test/api_smoke.sh` | Token on every read, `/info` included (2.2.0 accepts it too) |
| `platform/dev`, `platform/e2e` | Health checks that call a board endpoint move to `/health` |
| `platform-security` skill, README "Security" | "GET requests are always open" no longer holds |
| docs | Platform README / skills where they describe restarts and history |

## Implementation order

1. Firmware clock module and host tests (parse, format, offer rules, back-dating).
2. Firmware answers, header handling, `seq`, `clock_set`, streamed log, link check, maximum-width tests; README contract.
3. Firmware web page; bench check; release 3.0.0 build (tag only with the user's approval).
4. Simulator and contract test on the new answers.
5. Platform: migration and models; `client` header; `store_state` by `boot_id`; poller and push.
6. Platform: history by `seq`; updates by `boot_id`; old-firmware mode; frontend; docs.
7. End to end against the simulator. Then free RAM on the board (user, 2026-12-24): at least 4 KB, checked by every build.
8. Bench checks and deploy steps (platform release only with the user's approval).

## Testing strategy

- **Firmware host tests**: the clock (ISO parsing of valid and malformed headers, leap years, 2036 and
  2038 passed with 64-bit values, formatting), the offer rules (no date → accept; under 2 s → ignore;
  behind → only when two agree), 401 on every endpoint but `/health`, back-dating of entries,
  door stamp and `booted_at`, `seq` per boot, a refused request not setting the clock, maximum-width
  `/log` and push bodies.
- **Simulator tests and contract**: keys against `http.cpp`/`api.cpp`, README examples, header rules.
- **Backend tests**: same `boot_id` by `rev`; a new `boot_id` is a restart once (concurrent writers: only
  one is reported); a late answer of an old boot turned down after the new boot; push with a new `boot_id`
  wakes the poller; history stores only `seq` above the last and nothing twice across reads and
  restarts; an entry without a date is stored by a later read, not lost; attribution with board dates; update follow-back by
  `boot_id` from a board without one; old-firmware mode stores state and skips history; every request
  carries the header.
- **Backend, from the reviews**: a push or a command from a new boot is not stored and wakes the poller; a repeated
  `boot_id` with a lower `rev` becomes a new boot and its events are stored; crossed answers do not; late answers are
  dropped; the first state is not a restart; a 401 keeps the device online; polling during a token rotation; no token
  is sent to a host whose `id` does not match; `/health` 404 or 405 falls back to `/info`; updates to and from 2.2.0.
- **Simulator and host tests**: `clock_set` limits, 401 everywhere but `/health`.
- **End to end**: device pages and history against the simulator.
- **Bench board** (Claude): after the update, `/state` from the platform carries dates; a `curl` without
  the header (with the token) shows null dates after a restart until the platform's next request; the board's page with
  the token gives it a date when the platform is stopped; without the token every
  endpoint but `/health` answers 401; a restart gives a new `boot_id` and the platform logs one restart; history after
  several restarts has no duplicates; 2.2.0 → 3.0.0 update from the platform completes.
- **Production board** (the user): the update, then the morning after a NAS night: state not frozen,
  events from the night dated at their real time (within the night's drift).

## Risks

- **RAM**: 576 bytes free today; the design ends about even (table in Design), with little left for later features.
- **The token travels in clear on the LAN with every poll**, where it went only with commands and settings. The
  `/health` check avoids sending it to another device by accident, not to one that copies the `id` on purpose.
- **A token the board refuses** stops state and history from that board until it is re-entered. Today reads still
  worked. The page says so instead of showing it offline.
- **Drift between syncs**: ~95 s per day without any source, accepted by the user.
- **A phone with a wrong clock** and the board's page open makes the board's date swing between its time and the
  platform's, or follow the phone, until the page is closed. It follows from trusting every token holder. Order and
  state are not affected.
- **A board on 3.0.0 before the platform 1.3.0** stops working with it: 1.2.x reads without a token. The platform
  must go first, and going back to 1.2.x needs the boards back on 2.2.0.
- **Old firmware mode** stores states newest-write-wins: a late old answer could show briefly until the
  next read. Only until the board is updated.

## Refutation

First review (2026-12-24): **refuted**, 13 objections. All were accepted and the design was changed.

| # | Objection | Resolution |
|---|-----------|------------|
| O1 | Only 576 bytes of RAM are free; the plan needed 3-4 KB | `/log` streamed, no static copy, `seq` computed; the link is the check |
| O2 | The platform sends no token on `/state`, `/log`, `/info`, so its time would be ignored | Token on every request to a registered board; time stamped after the host lock |
| O3 | "A known `boot_id` is an old one" could freeze the state for good again | Late means received before the stored state (later replaced by the order of arrival); history never creates boots |
| O4 | A restart stored by a push would skip `/info` | Only the poller stores a new boot |
| O5 | A failed random read repeats the `boot_id` | Checked, retried; a boot counter in flash as fallback |
| O6 | A request that waited would set the clock back | A step back needs two headers that agree |
| O7 | About 48 `clock_set` a day would fill the log | Only the first date and corrections of 10 s or more; no `rev` change |
| O8 | The browser's hour must restart with every platform header | Stated in the rules |
| O9 | `last_seq` could pass entries without a date | Storing stops at the first one |
| O10 | The attribution window is too short | 2 s becomes 4 s |
| O11 | The update watcher could compare with a stale `boot_id` | Read just before the POST |
| O12 | No 64-bit `printf` on the board; contract keys; request buffer | 32-bit formatting; keys only in the two files; +128 bytes |
| O13 | Labels, translations, simulator and downgrade missing | Added |

Then the user simplified the design (2026-12-24): token on every endpoint except `/health`, and any valid token is
trusted for its time. This removes the browser's one-hour wait and the time's source (O8), and closes O2 at the root.

Second review (2026-12-24): **refuted**, 9 objections, all accepted. RAM was checked by linking a copy with the plan's
sizes: it fits, with about 608 bytes free. Streaming `/log` holds.

| # | Objection | Resolution |
|---|-----------|------------|
| 1 | The 10 s rule let a push store a new boot without `/info` | Only the poller may store a new boot |
| 2 | A repeated `boot_id` would make history skip new events | A new boot row every time; the column is not unique |
| 3 | `/health` cannot replace `/info` when adding a device | `/health`, token, `/info`; a board is recognised by its `id` |
| 4 | Only the poller checked who receives the token | The check is in `client.py`, for every request |
| 5 | A phone with a wrong clock makes the date swing and floods the log | `clock_set` at most once an hour; the swing is a stated risk |
| 6 | The 10 s rule ordered answers by a clock | Replaced by the order of arrival |
| 7 | The last events before a restart could be lost | A log goes to the row of its own `boot_id` |
| 8 | A token rotation could look like a refused token | Not marked during a rotation; cleared by the next good read |
| 9 | Missing tests and contradictions | Fixed |

Third review (2026-12-24), only of the parts changed after the second: **3 objections**, all accepted with the fix the
reviewer proposed. No further review was run after these fixes. No sequence that freezes the state was found.

| # | Objection | Resolution |
|---|-----------|------------|
| 1 | A repeated `boot_id` could hide a restart if `rev` had caught up | The id never repeats: boot counter in flash as fallback |
| 2 | "The first answer is stored" could skip the new-boot rules after a platform start | Only the order check is skipped; the boot row always exists |
| 3 | The `/health` check could deadlock on the host lock | Check and request inside one hold of the lock |
