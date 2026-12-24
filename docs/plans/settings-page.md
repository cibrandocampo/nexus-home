# Settings page: order, short status, editable services

Platform 1.5.0. No firmware change.

## Context

The settings page mixes three things: who can use the platform, how it is doing, and how it is configured. On a phone the user
management is at the very bottom, below ten rows of status that hardly anybody needs and below the whole email form, which is always
open. The service values (the networks to scan, the address for the boards) can be read there but only changed in `.env`, on the NAS,
with a restart. Long values break badly on a phone (`http://10.1.0.10:9` / `100`).

## Decisions confirmed with the user (2026-12-24)

| Topic | Decision | Why |
|-------|----------|-----|
| Order | Users, then status, then services | The user's request: what is used first |
| Status | Basic fields, and "Show more" for the rest | The user's request |
| Services | Its fields can be edited there | The user's request |
| Which fields | Email server, networks to scan, address for the boards | The rest is rarely touched, or can lock the admin out |
| Address for the boards | An IPv4 address with a port, and a confirmation | Boards cannot resolve names |
| Old `.env` values | Imported once, like the email settings | One place to look at afterwards |
| Version | 1.5.0; 1.4.0 stays as published | |

## Design

### The page

1. **Users** (admins): one full-width link row, "Users: who can get in and what each account can do", to `/settings/users`.
2. **Platform status** (everyone):
   - Always visible: version, devices online, newest firmware per device type.
   - "Show more" / "Show less" (a button with `aria-expanded`): running since, push, tracking, last firmware check and its result.
     Closed on every visit.
   - A problem is never hidden behind it. A line shows above the button when the last firmware check failed, and when an online board that
     should push here has failed 3 times in a row (a single failed push is normal).
3. **Services** (admins): one row per service, with its name, its value below it (so long values fit a phone), and a pencil:

   | Row | Value | The pencil opens |
   |-----|-------|------------------|
   | Email | The server, "Not set up", or "The saved password can no longer be read" | Today's email form and its test, in a dialog |
   | Networks to scan | The ranges, or "Not set" | One text field, comma-separated |
   | Address for the boards | The address, or "Not set", and below it what the boards do with it (see below) | One text field |

   Dialogs follow the visual system: named close button, Cancel and Save on the right, focus on the first field and back to the pencil.
   The email form keeps its fields, rules and "Send test email"; it loses its section title and gains Cancel. Its values are loaded before
   the pencil works, so that the focus lands on the first field. With unsaved changes, neither a click outside nor Escape closes it.

"Push from the boards" stops being a row. It is not a setting but the consequence of the address, so it is a line under it.

### Storage

One-row table `device_network` (same shape and lock as `email_settings`): `scan_ranges` (text), `device_base_url` (48 characters, as
today), `address_revision`, `updated_at`, `updated_by`. The revision is 0 for the imported address and, on every save of it, the time in Unix
seconds (always above the previous one), so that a revision is never used twice, not even after a downgrade or a restored backup. Two new
columns in `devices`, both 0 by default: `hub_evaluated`, the last revision the poller dealt with on that board, set only once the board has
answered and to the revision read before contacting it; and `hub_confirmed`, the current revision once a push has arrived with it (a push
with any other revision is not recorded).

- On start, if the table is empty, it is filled from `SCAN_RANGES` and `DEVICE_BASE_URL`. After that those variables are not read.
  Ranges that do not parse, or hold more than 1024 addresses, are imported as empty with a warning in the log; the row then says "Not
  set" and a scan without ranges answers that they are missing. An address with a name, or outside the private networks, is kept as it
  works today, and the page says what is wrong with it. An impossible port (0, 99999) is not imported.
- Every reader goes through one module, `app/devices/network.py`, with a database session: the scan, `push_url`, `push_blocked`,
  provisioning, firmware updates and the status. No cache. The address is read before the board is contacted.
- No recovery command: a wrong value never locks anybody out of the page that corrects it.

### API (admins only)

- `GET /api/settings/devices` → `{scan_ranges: [..], device_base_url, address_problem, boards, updated_at}`; `boards` lists each one with what
  it does with the address: `sending`, `checking`, `failing`, `elsewhere`, `refused` (the token), `polled` (old firmware), `off`, `offline`.
- `PATCH /api/settings/devices` with only the field being changed, under the row's lock, so that two admins editing different rows do not
  undo each other.
  - `scan_ranges`: 1 or more IPv4 ranges or addresses, 1024 addresses in all. Errors `invalid_scan_ranges`, `scan_too_large`.
  - `device_base_url`: `http://<IPv4>:<port>`, port 1–65535; `10.1.0.10:9100` is accepted and completed. The address must be in a private network (10/8, 172.16/12, 192.168/16): **each push carries the board's access token, which
    opens the door**, so a typo must not send it to the Internet. Anything else: 422 `invalid_device_address` with a `reason`. Empty turns off updates and push.
- `GET /api/system/status` gains `devices.push_failing`; its `admin` block goes once the page no longer uses it.
- `GET /api/devices/scan-ranges` stays: the Devices page uses it.

### Changing the address for the boards

The platform writes the address on each board, so with a wrong one it still reads the boards, still sends commands, and can write the
right one later. Two things do need care:

- **A firmware update from a wrong address can hang a board until its power is cut**: the WiFi module's download does not survive some
  answers, and the board's own check only looks for a `200`, which any other web app on the NAS can give.
- **The board's token goes to that address.**

So a new address has to prove itself:

1. The dialog says which boards will be told, that they send their key to that address, and asks to confirm.
2. Every save of the address is a new revision, and **the revision travels in the URL written on the boards**:
   `http://<address>/r/<revision>/api/devices/push/<instance>` (at most 75 characters; the firmware takes 95). Going back to an earlier address is
   a new revision too, so a new URL, and the firmware pushes to a new URL at once.
3. After saving, every poller is woken. A poller provisions the board when the revision is not its `hub_evaluated`: that covers restarts,
   offline boards, lost answers and a second change made meanwhile. A board that already holds the current URL but is not confirmed (it was
   removed and added again) would not push until its door moves: it gets an empty `hub_url` and then the URL again, once per revision and only
   if it says that its pushes work (a failing board retries by itself, and each write costs flash).
4. **The board is confirmed when a push arrives with the current revision**, noted right after the push is authenticated, before any early
   answer (an update running, a restart to look into). A push still on its way to the old address carries the old revision and proves
   nothing. What the board says about its own pushes is not enough: any server answering 2xx looks fine to it.
5. While it is not confirmed, the poller reads the board every `POLL_INTERVAL_S`, not at the heartbeat, and reads its settings again with
   the pauses below, to notice that another platform took it. After 30 s the row shows it as a problem, whatever the board says.
6. **A firmware update is refused** (`409 device_base_url_unconfirmed`) for a board that pushes here and has not confirmed the current
   revision. A board that cannot confirm it (firmware before 2.1.0, or pushing to another platform) can be updated once any other board
   has; if none has, only with an explicit field in the request, which the page sends after a warning.
7. The row says it as it happens: "Checking: 1 board", "1 of 1 boards send their state", or "1 board cannot reach this address".

**Revision 0 is the address that came from `.env`**: its URL has no `/r/0`, it is today's, and it needs no confirmation. So updating the
platform to 1.5.0 writes nothing on any board. The old route keeps working. "Sending" rests there on the board's own word, as today, and a
firmware update is refused while a board that should push here reports 3 failed pushes in a row. The first write on a new board is retried too.

Failed writes are tried again after 5 s, 10 s, 20 s… up to 5 minutes. Only `400 invalid_hub_url` stops them until the address changes: a
refused token or a board in setup mode can be fixed. Only the first failure of a run is recorded in the commands table.

Boards that push to another platform are left alone, as today: they are evaluated once per revision, then by today's rules. After about
75 s with a wrong address, another nexusHome that knows the board may take it over (today's rule); correcting the address does not bring
it back by itself, so the row names those boards and links to each one's "take over". That action writes the same URL, waits for the same
confirmation, and clears the pauses.

The new route is outside `/api`, so it is registered before the web app's catch-all.

**Emptying the address** writes an empty `hub_url` on the boards whose URL is this platform's, with the same retries and nothing to confirm.
Today they would go on pushing.

A firmware update already running keeps the address it started with.

## Scope

### Included
The page, the two editable settings, the import, docs and `.env.example`, English, Spanish and Galician.

### Not included
- Editing the keys, database, port, public address, cookies or trusted proxies: a mistake there can lock the admin out of the page that
  would fix it.
- Polling times, history days, self sign-up: when somebody needs them.
- Guessing the server's LAN address: inside its container the app only sees Docker's network.

## Affected areas

| Area | Impact |
|------|--------|
| `platform/backend` | Migration (one table, two columns), `devices/network.py`, settings router, readers of the two values, provisioning, poller, push, firmware updates, status |
| `platform/frontend` | `SettingsPage`, services rows and dialogs, `EmailSection` in a dialog, texts that name `DEVICE_BASE_URL` or `SCAN_RANGES` (three languages) |
| `platform/e2e` | New spec; `navigation`, `email-settings` and `push` specs |
| Docs | `configuration.md`, `deployment.md`, `.env.example`, `README.md`, changelog, platform skills |
| `devices/` | None |

## Implementation order

1. Backend: storage, import, readers, API.
2. Backend: writing, confirming and emptying the address; the update's check.
3. Frontend: the page's order, "Show more", rows and dialogs.
4. End to end, docs, changelog.

## Testing strategy

- Backend: import (empty table, bad ranges, a name), validation, permissions, concurrent edits of both fields, each reader seeing a
  change without a restart, the address reaching boards (online, offline, failing once, refusing it, pushing elsewhere, changed twice
  in a row), the update refused until confirmed, emptying. And the refuter's cases: a push to the old address between the save and the
  write, a lost answer followed by going back, a first push answered 202, a board taken by another platform while unconfirmed, a refused
  token fixed later, a take-over, an upgrade that writes nothing on the boards, a downgrade and a new upgrade with a board that still holds
  an old revision, and a board removed and added again without moving its door.
- Five test files set these values with `monkeypatch.setenv`; they move to a fixture that writes the row. `conftest.py` blanks both
  variables, as it does with `SMTP_HOST`, since the dev container sets one.
- Frontend: order per role, show more, problems visible while closed, each dialog, errors on their field.
- End to end with the simulators: change the address and see the pushes arrive; a wrong one, the door still works, the
  update is refused, and back. The spec restores the address through the API in `afterEach`: the suite shares one database.
- On the bench board: change the address to another web server and back, without updating while it is wrong.
- With the user: the page on their phone; on the NAS, that both values were imported.

## Risks

- **`.env` stops being read for these two values.** The changelog and `.env.example` say so; on the first start they are imported.
- **Going back to 1.4.0** needs the migration undone first with the 1.5.0 image (`alembic downgrade d2b7f04e9c61`), and both lines still
  in `.env`. The changelog gives the steps, and QA runs them.
- **Development**: `DEV_DEVICE_BASE_URL` only seeds an empty database; afterwards, the page.

## Refutation

Round 1 (2026-12-24), eight objections, all accepted:

| Objection | Change |
|-----------|--------|
| A wrong address plus an update can hang a board until a power cut | An update waits until a push has arrived at the new address |
| The page would say "all fine" for up to a heartbeat after a typo | Pollers woken; confirmed by an arrived push, not by the board's word; fast reads meanwhile |
| Another platform may take a board while the address is wrong | Stated; the row names those boards and links to "take over" |
| The board's token goes to whatever is typed | Private networks only; the dialog says it |
| Emptying the address left the boards pushing | An empty `hub_url` is written |
| The "pending" mark had races and endless retries | `hub_base` per board compared with the stored address, growing pauses, stop on 4xx |
| The way back to 1.4.0 lacked the downgrade | Added; the revision is 1.4.0's own, `d2b7f04e9c61` (the refuter named 1.3.1's) |
| Tests and end-to-end set the values through the environment | Fixture, blanks in `conftest.py`, `afterEach` |

Its remarks on the email dialog, the import, false alarms and texts are in the sections above.

Round 2 (2026-12-24), on the reworked address change (then a `hub_base` and a yes/no `hub_confirmed` per board): seven objections, all
accepted. A yes/no mark could not tell which address a push came through, so an old push confirmed a wrong address and a healthy board could
stay unconfirmed for ever: the revision in the URL replaces it. Also: noticing a take-over while unconfirmed, not asking boards that push
elsewhere on every read, stopping only on `invalid_hub_url`, and the take-over endpoint. Differs from its proposal in one point: revision 0
keeps today's URL, so that an upgrade does not write on the boards.

Round 3 (2026-12-24), on the revision: revision 0 holds; two narrow objections, both fixed as the refuter proposed, who would then answer
HOLDS. Revisions could repeat after a downgrade (now the time of the save, and only the current one is recorded), and a board that already
held the current URL was never asked to prove it (now it is).

The tasks were refuted too (2026-12-24): eight objections, all in T070 to T072 and all accepted. The ones that changed this plan: the empty-then-URL
step at most once per revision (it would have written on a board about 576 times a day while an address was wrong), one failed push refuses no
update, and no problem on show when there is no address.
