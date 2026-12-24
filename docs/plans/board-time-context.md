# Board time: the problem, what was found, and the open design

Context document, not an approved plan. It records the 2026-12-23 investigation so a later session
can write the plan (`/dev-1-plan`) without re-deriving anything. Status at the end.

## 1. The incident (2026-12-23)

- The production garage board (`garage-3562d4`, 10.1.3.103, firmware 2.2.0) showed the door **open** for
  5 h (opened with the push button). The platform (NAS, https://nexus.naseira.es, image 1.2.0) showed it
  **closed** for 16 h ("moved by the app"), with the device **online**.
- The board pushed its state successfully the whole time (`push.state ok`, `fails 0`). The platform
  received every push and stored none of them.
- The production database confirmed it:
  - last accepted state at **00:00:02 UTC** (01:00 local), with `rev` 235 and `uptime_s` 118065;
  - the board was at `rev` 283;
  - `last_seen_at` kept moving (that is why it showed online), but `state` and `state_at` did not.
- The NAS rebooted that morning at about 08:00 local (`uptime` and the Docker socket's timestamp).
- **The NAS is switched off every night from 01:00 to 08:00** (user). The boards keep running, so the
  platform has a ~7 h gap without reads every day.

### Root cause

The board has no clock. The platform infers restarts from its uptime (`app/devices/poller.restarted`):

- A restart is when the uptime went down, **or** is behind "stored uptime + time since the stored read"
  by more than `REBOOT_SLACK_S` = 5 s.
- The board's tick counter runs slow: about **0.11 %** (measured three times on 2026-12-23: −1 s in 812 s,
  −1 s in 868 s, and **60 s behind over 15 h** against the production row).
- After the night gap the uptime was 25–60 s behind the expectation, so every read looked like a restart.
- A restart write is accepted only if the stored state was read **before** the computed boot
  (`app/devices/state.accepts`). Here it was read long after, so the write was turned down.
- A turned-down write never updates `uptime_s` or `state_at`. The gap therefore only grew, and every
  later read and push was turned down too. The state was **frozen for good**.
- The push path (`app/devices/push.receive_push`) answered 202 and woke the poller, which hit the same
  rejection. Nothing was logged: the "restarted" log line is only written for accepted restarts.

It happened every morning since the NAS started switching off. It was noticed on 2026-12-23.

### What was done the same day

- **Production unfrozen by hand**: `UPDATE devices SET state_at = NULL WHERE device_id = 'garage-3562d4'`.
  The next read was accepted (`rev` 283, door open). It **freezes again every morning** until PR #87 is
  deployed.
- **PR #87** (`fix/restart-after-outage`, CI green, QA approved, waiting for the user's merge):
  - `state.same_boot()` turns a "restart" whose computed boot is before the stored read into an
    ordinary read (`rev` order; an older read of the same `rev` is still turned down);
  - the boot check allows 5 s + 1 % of the uptime for drift. Before, a real restart during the gap on a
    board whose clock runs fast was missed too.
  - After the merge: release `platform-v1.2.1` (ask the user first) and deploy on the NAS.
- **NAS access for Claude**: `ssh -o BatchMode=yes cibran@10.1.0.10`, then `/usr/local/bin/docker` (the
  socket's group is `administrators` through a DSM boot task; `cibran` must not join a docker group).
  Compose project `/volume1/docker/iot/nexus` (`nexus-app`, `nexus-db`). The user allows restarts and
  data loss there when needed, still treating it as production.

## 2. How the board handles time today (firmware 2.2.0)

- **No clock at all.** No RTC battery; it never asks anyone for the time.
- A timer interrupt counts **ticks at 100 Hz** since boot (`garage.cpp`, `uint64_t ticks`: no wrap). It
  runs ~0.11 % slow. All the door, light and button logic counts ticks. That is fine and stays.
- **Everything the API sends is relative to that counter**:
  - `/state` (and the identical push body):
    - `uptime_s`;
    - `door.since_s`: seconds since the door's last change;
    - `light.remaining_s`: seconds left on the light timer.
  - `/log`: `uptime_s` and each event's `t`, the counter's second when it happened. Its age is
    `uptime_s − t`.
  - `/networks`: `age_s`.
- **Every client makes its own dates from those ages**:
  - **The board's web page**: the browser's own clock minus the age. Events under an hour old show as
    "5 min ago"; older ones as a clock time.
  - **The platform** (`app/devices/`):
    - restart detection (`poller.restarted`, `state.accepts`): the bug above;
    - history (`history.py`): a boot starts at "read time − uptime", each event is at "boot + `t`", and a
      log read belongs to the stored boot when that estimate moved less than
      `BOOT_SLACK_S` (10 s) + `DRIFT` (0.1 %) × the time since the last read. **0.1 % is below the
      measured 0.11 %**: a gap of about 28 h would split one boot into two and duplicate up to 64 events.
      In production there is only one boot so far, which is correct;
    - command attribution (`commands.attribute`): which user's command caused which event. It matches by
      time, so it inherits the history's errors;
    - firmware updates (`updating.py`): following the board back after its restart.
  - The platform's **own** clock (`state_at`, `last_seen_at`, offline detection) is fine and stays.

**The user's diagnosis, adopted as a principle** (memory `api-real-timestamps`): the board sends ages
measured with a clock that runs slow, not dates. **No API communication without a real date.**
Instants are UTC ISO 8601. The uptime is only used inside the board while it has no date yet, and may be
reported as information, never as a timestamp.

## 3. First design and why it was dropped

A first plan (`board-clock.md`, drafted and refuted the same day, removed) kept the uptime-based fields.
It added:
- a random `boot_id`;
- `time`, `booted_at` and `clock`;
- `GET /api/time`;
- a configurable `ntp_server` setting with its own SNTP client.

User decisions taken for it:
- restart by `boot_id`;
- UTC ISO times;
- the platform first, then NTP;
- `GET /api/time`;
- `ntp_server` setting, default `pool.ntp.org`;
- the board's page with real times.

The user then stopped it: sending the uptime as a time reference is wrong at the source, so the plan
must be rethought for **everything**.

### Refutation findings to keep (valid for any new design)

- **A fixed `booted_at` plus a slow tick clock drifts.** An event d days after boot is 0.11 % × d early:
  about 16 min after 10 days. Dates must come from a clock that is corrected, and each event must be
  stamped when it happens. Never stamp as "boot + ticks".
- **Restart races.** Today the decision is made in `poller._ask` against a snapshot taken before the
  request, not on the locked row. There are four writers of state: poll, refresh (`_read_now`), push,
  and commands (`commands.py:122`). Any identity rule (`boot_id`) must be applied inside `store_state` on
  the locked row. A **different `boot_id` does not say which boot is newer**: a late read of the old
  boot must be turned down, never stored over the new one.
- **DNS in the WiFi module blocks.** With WiFiS3 and bridge firmware 0.6.0, a name lookup that fails
  waits about 15 s in the module (arduino-esp32 `hostByName`), and any failing modem command waits the
  full 10 s `MODEM_TIMEOUT`. The 2.1.0 plan rejected hostnames for this reason. An own NTP client by
  name would freeze the board's page and API every retry, all night. The user called it "una
  guarrada".
- **The WiFi module already keeps NTP time.** Bridge 0.6.0 calls `configTime(0, 0, "pool.ntp.org")`
  at start and re-syncs in the background. The board reads it with `WiFi.getTime()`: one fast AT
  command, 1 s resolution, 0 before the first sync. It never blocks, but the server is fixed.
- **Random source**: the Renesas core 1.6.0 exposes no RA4M1 TRNG. A hardware random number is
  available through `SoftwareATSE` (`SATSE.random`), which uses the ESP32-S3's `esp_fill_random`.
- **Database**: a 32-bit unsigned id needs `BigInteger` (Postgres INTEGER stops at 2³¹−1).
  `DeviceEvent.boot_id` already exists as an FK to `device_boots.id`: use another name.
- **History migration**: if a board already runs the new firmware when the platform is updated, the
  stored boot has no id. Match it once with the old rule, then adopt the id, or the whole log is
  duplicated.
- **Push buffer**: the body room is 672 bytes; the worst case today is about 515. New fields must fit.
  Add a host test at maximum field widths, because an overflow fails silently forever (push.cpp
  `len + 2 > room`).
- **Simulator contract**: `test_contract.py` reads JSON keys only from `http.cpp` and `api.cpp`. Nullable
  fields need the README example and the simulator's default to agree.
- **NTP seconds wrap in 2036** (before the 2038 Unix-time limit). Use 64-bit times everywhere.
- **`settingsDiff` (api.cpp)** must include any new setting, or a POST that changes only that setting
  answers ok and saves nothing.
- ~~`/api/time` on hub_url's host and port reaches the app.~~ No longer relevant: the board does not ask
  for the time (decision 2 in section 4).

> **Superseded in part (user, 2026-12-24)** by [board-time.md](board-time.md): every board endpoint needs the token
> except a new `/health`, and any request with a valid token is trusted for its time. The one-hour rule and the
> priority of the platform over the browser in decision 3 no longer apply.

## 4. Decisions (user, 2026-12-23) and what is still open

### Decided

1. **Who stamps what.**
   - **The board stamps each event when it happens**, with its corrected clock. Only the board was there:
     an event at 03:00 with the NAS off is read at 08:00, and the platform cannot date it from an age.
     A later correction never rewrites a stamped date.
   - **The platform stamps what it receives** with its own clock: `state_at`, `last_seen_at`, offline
     detection, receipt time. A large disagreement with the board's date is logged; the platform's
     time wins.
2. **The platform sends its time in every request it makes to the board**, in a header (UTC ISO 8601
   with milliseconds; name to fix in the plan, e.g. `X-Nexus-Time`). That covers the heartbeat
   `GET /state` every 60 s (`heartbeat_s`), the 2 s polling of a board that does not push, `/log` reads
   and commands.
   - The board compares it with its own clock and corrects when it is off by more than about 2 s.
   - Only an **authenticated** request may set the clock (a board without a token is open to the LAN
     anyway).
   - **Why not the push answer** (the first idea): the board pushes only on changes, so pushes can be
     days apart (holidays). The heartbeat never stops while the platform is up. This also drops
     `GET /api/time` and any time request from the board.
3. **The board's web page sends the browser's time too**, in the same header, on every authenticated
   request it makes (phones and computers keep NTP time). It is a fallback, so a phone with a wrong
   clock cannot fight the platform:
   - the platform's time always wins;
   - the browser's time is accepted only when the board has had no time from the platform for a while
     (about an hour; exact rule in the plan). That covers a board without a platform and the nights
     with the NAS off.

   No NTP client, not even the WiFi module's. A board that has heard from neither has null dates.
   **In short (user): the only case without a date is a board used only through the API by a client
   that does not send its time** (curl, a script), with no platform and nobody opening its page.
   Every other case carries a date.
   Without a fresh source it free-runs from the last sync (~28 s in 7 h).
4. **The API carries both, per instant: the UTC ISO date and the counter's second.**
   - The date is **null while the board has no date**; the counter value is always there.
   - Pairs: the door's last change, the light's off time, each log event (`t` stays, `at` added), the
     network scan, the boot (`booted_at`), and now (`time` with `uptime_s`). Exact names in the plan.
   - **The platform uses the dates only.** The counter values are information, never a timestamp, and
     never turned into a date by the platform.
   - **The board's own web page shows relative times only** ("5 min ago"), computed from the counter
     (`uptime_s − t`), never clock times. It works the same with or without a date. Over minutes
     the counter is accurate enough (0.11 % of 5 min is 0.3 s); it only fails when turned into dates
     over days.
   - Configured durations (`open_s`, `light_s`, a light command's `duration`) stay in seconds: they are
     settings, not moments.
5. **Events from before the first date** are dated once, when the first date arrives, from the
   counter. With a platform that is within 60 s of the boot. If the platform is down at boot the error
   is 0.11 % of the time waited (~28 s after a night).
6. **Pushes do not wait for a date**: a push before the first sync carries null dates.
7. **Identity and order do not depend on clocks**: restart is a changed `boot_id`; order within a boot is
   `rev`. Dates say when something happened, never which state is newer.

### Still open

1. **Old firmware**: there are only two boards (production and bench) plus the simulators. Require the new
   firmware, with the platform marking older boards "update needed" and dropping all uptime logic? Or
   keep both modes for a while? Claude recommends requiring it.
2. **Home Assistant** (later): use the board's dates (real `last_changed`) or the platform's?
3. **Order of work**: this plan first, or finish the email settings first (see below)?
4. **Header name and format** for the platform's time (decision 2), and the exact field names
   (decision 4): for the plan.

The user asked to think everything through before planning ("Lo pensamos bien, para todo!").

## 5. Other work in flight on 2026-12-23

Checked again later on 2026-12-23: PR #86 is merged. The worktrees `../nexus-fix` and `../nexus-clock`
were gone and the main checkout was clean, with no stash. **The uncommitted T052 and T053 work and the
local door-open PIN plan were not found anywhere** (`origin/feat/email-settings` ends at T051). Unless
the user has them elsewhere, they must be redone. What they contained, for that:

- **PR #87** (the fix above): awaits the user's merge.
- **Email settings in the web** (`feat/email-settings`, plan `docs/plans/email-settings-in-web.md`,
  T051–T054):
  - T051 is committed and pushed.
  - **T052** (admin API) was implemented, uncommitted. QA returned it twice:
    - B1 (fixed): a host label ending in a newline passed the check;
    - **B2 (open)**: an IPv6 scope id (`fe80::1%a\nb`) lets newlines and spaces through, and the test
      endpoint answers 500. Fix: refuse whitespace and control characters in the whole host before the
      IP check. Add `"fe80::1%a\nb"` and `"fe80::1%a b"` to `test_invalid_values`.
  - **T053** (settings page) was started, uncommitted:
    - done: `EmailSection.jsx`, `emailSettingsApi.js`, `ApiError.extra`, i18n, the login message;
    - missing: tests, the browser check and e2e.
    - QA note: an empty port field sends `""` and gets a 422 on `port`, so the form must show it.
- **Door-open PIN** (`feat/door-open-pin`): the plan was committed locally, never pushed. Tasks not
  written yet.
- Worktree: `../nexus-clock` (this document, branch `feat/board-time`).
