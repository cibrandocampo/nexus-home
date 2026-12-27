# Changelog

All notable changes to the nexusHome platform. Versions follow [Semantic Versioning](https://semver.org/);
a published GitHub release `platform-vX.Y.Z` publishes the image tags `X.Y.Z` and `stable`.

## Unreleased

## 1.6.0 — 2026-12-27

**Upgrading**: take a database dump first (`docs/configuration.md`, Backups). Everybody keeps their role, their way to sign in and
their password. Then, in Settings:
- **Registration is closed** until it is turned on in Ways to sign in. `ALLOW_SELF_SIGNUP` is no longer read: delete it from `.env`.
- **Accounts without permissions are now "waiting"** in Users, signed out until they are approved. People whose access was withdrawn
  show up there too, and rejecting somebody deletes their account.

**Going back to 1.5.0**: with this version's image, `docker compose stop app && docker compose run --rm --entrypoint alembic app
downgrade b8d3e61f0a47`; then `DOCKER_NEXUS_VERSION=1.5.0` and start. The people waiting go back to being accounts without
permissions, and so does whoever never chose a password: give them a role and a password there. Whoever signs in
with the NAS goes back to a code by email: if every administrator does and there is no mail server, run `restore_access` for one of them
and open its link before going back. Registration follows `ALLOW_SELF_SIGNUP` again.

### Added
- Sign in with the account of a Synology NAS, or another OpenID Connect provider (`docs/nas-login.md`): off until its data are in `.env`.
  New people wait for approval; whoever has an account with the same email links it with their password or a code, and from then on
  only uses the NAS.
- Settings → Ways to sign in: administrators decide whether each way (code by email, password, the NAS) is off, signs in, or also lets people
  register, with or without approval. A change that would leave no administrator able to sign in is refused.
- Approve or reject the people who register, in Users. Settings and its tab show how many wait, and whoever is approved gets an email.
- A person chooses their own password from an emailed link, valid for 3 days and for one use. An administrator can send another when
  it is forgotten.
- Administrators can change an account's email.
- `python -m app.users.restore_access <email>`, from the server, gives an administrator who cannot sign in a way back.

### Changed
- `ADMIN_PASSWORD` only opens the first setup, where the first administrator gives their name and chooses their password.
- Administrators no longer type anybody else's password.
- Whoever waits for approval has no session: the sign-in page tells them. A deactivated account is told that there is no account with
  that email.

## 1.5.0 — 2026-12-24

**Upgrading**: take a database dump first (`docs/configuration.md`, Backups). The networks to scan and the address the boards use for
the app move from `.env` to Settings → Services. `SCAN_RANGES` and `DEVICE_BASE_URL` are imported on the first start: check them there.
Nothing is written on the boards. Then those two lines can be deleted from `.env` (keep them to go back to 1.4).

**Going back to 1.4.0**: with both lines in `.env` (write them again, with the values in Settings, if you deleted them) and this
version's image, `docker compose stop app && docker compose run --rm --entrypoint alembic app downgrade d2b7f04e9c61`; then
`DOCKER_NEXUS_VERSION=1.4.0` and start. If the address was changed in the app, the boards take the one in `.env` by themselves.

### Added
- Settings → Services: administrators change the networks to scan and the address for the boards, with no restart.
- A new address proves itself: the page shows each board as it gets through, or that it cannot. Until then the door and the light work as
  always, and that board's firmware cannot be updated, since an update from a wrong address can hang it until its power is cut.
- Settings warns when a board cannot send its state to the platform, or when the last firmware check failed.

### Changed
- The settings page starts with the users, then the basic status, with the rest under "Show more", then the services, each one with a
  pencil that opens its form.
- An address for the boards has to be an IPv4 address of a private network, with its port: the boards send their access token there.

## 1.4.0 — 2026-12-24

**Upgrading**: take a database dump first (`docs/configuration.md`, Backups). From 1.3.0 or earlier, follow the steps of 1.3.1 below too (the
new `docker-compose.yml`): both versions can be taken in one go.

**Upgrading (email)**: the mail server moves from `.env` to Settings → Email. The `SMTP_*` and `EMAIL_FROM` values are imported on the
first start: check them there, send a test email, and then those lines can be deleted from `.env` (keep them to go back to 1.3).

**Upgrading (PIN)**: opening a door from the app now asks for a PIN, so each user creates their own the first time they open one, or in
their profile. The wall button, the remote and the board's own page do not change.

**Going back to 1.3.1**: with this version's image, `docker compose stop app && docker compose run --rm --entrypoint alembic app downgrade
a4e19c70d3f2`; then `DOCKER_NEXUS_VERSION=1.3.1`, with the `SMTP_*` lines in `.env`, and start.

### Added
- A PIN to open the door: four digits, one per user, asked every time in place of the confirmation, so that a door is not opened by a slip
  or by whoever picks up an unlocked phone. Five wrong ones in a row block it; it is changed with the password or an emailed code. Closing
  and stopping work as before.
- Settings → Email: administrators set the mail server in the app, with no restart, and can send a test email before saving, which says
  why it failed. The password is stored encrypted, never shown, and never sent to another server than its own.
- An optional start for the subject of every email, such as `[nexus-home]`.
- Without a mail server, the sign-in page says that email is not set up.

## 1.3.1 — 2026-12-24

**Upgrading**: take a database dump first (`docs/configuration.md`, Backups). Copy the new `docker-compose.yml` over the old one, then
`docker compose pull && docker compose up -d --remove-orphans` (it removes the old `firmware-perms` container): the project is two
containers, both healthy. Releases come back from GitHub by themselves when the app starts (if it could not reach GitHub: Firmware →
Check GitHub now); **firmware files uploaded by hand must be uploaded again**. Once the list is back, `data/firmware` can be deleted. The
old `docker-compose.yml` still works while that folder exists, with its extra container.

**Going back to 1.3.0**: with the 1.3.1 image, `docker compose stop app && docker compose run --rm --entrypoint alembic app downgrade
f6c2d8e40b17`; create an empty `data/firmware` if you deleted it (Container Manager does not); then the old `docker-compose.yml`,
`DOCKER_NEXUS_VERSION=1.3.0`, and start.

### Changed
- Firmware updates are hard to miss: the dashboard's card shows one amber notice, "Update available: 3.1.0", with an Update button, instead
  of two badges. On the device page the firmware goes first, highlighted, with its own Update button, and stays there until the page is left.
- Times are always on the 24-hour clock, in every language.
- Firmware files are kept in the database, no longer in `data/firmware`: the database dump includes them (`.env`, with
  `DEVICE_TOKEN_KEY`, still needs its own backup), and the app writes nothing on the disk. The `firmware-perms` container and
  `FIRMWARE_DIR` are gone.

### Fixed
- The profile is centred on wide screens.
- A link to a section of a page no longer leaves its title under the header.

## 1.3.0 — 2026-12-24

**Deploy it before updating any board to firmware 3.0.0**: 1.2.x cannot read those boards. This version still reads, commands and updates
boards on 2.x, marked "Firmware update needed", but keeps no history of them until they are updated.

**Going back to 1.2.x**: 1.2.x does not start on a database migrated by this version. Install 2.2.0 on the boards first; then, still with
the 1.3.0 image, undo the migrations, and only then change `DOCKER_NEXUS_VERSION` and start:
`docker compose stop app && docker compose run --rm --entrypoint alembic app downgrade c41f6a8d2e57`.

### Added
- Real dates (`docs/plans/board-time.md`): the platform tells each board the time with every request, and the board dates its own
  events, also those the platform reads hours later. Needs firmware 3.0.0 and the server's clock right.
- Notices on the dashboard and the device page: a board that refuses the stored access token (it stays online; an admin enters the
  new one), and firmware too old to keep the history. The history names clock corrections and failed firmware updates.
- Every request to a board carries its token (firmware 3.0.0 asks for it to read too), sent only after the board at that address says it is
  the registered one.

### Changed
- Which state is the newest, restarts and repeated events come from what the board counts (`boot_id`, `rev`, `seq`), no longer from
  comparing its uptime with the platform's clock.
- Database: two migrations add the boards' `boot_id` and event numbers, one the refused-token mark. Existing history stays.

### Fixed
- A board whose uptime had fallen behind during an outage of the server was taken for an old answer: the platform kept showing the
  state from before the outage until the board restarted (seen on 2026-12-23).
- After a firmware update the device page shows the board's new state at once, not at the next heartbeat.
- A device page whose settings cannot be loaded no longer jumps down to that error.

## 1.2.0 — 2026-12-23

### Added
- Installable app (PWA, `docs/plans/pwa.md`, `docs/install-app.md`): a web app manifest, app icons for Android,
  iOS and desktop (`make icons` from one SVG), and a service worker that keeps the app itself (never `/api`)
  so it opens without the network and takes a new release at once (the open app reloads; checked every hour
  and when it comes back to the screen). `/icons/*` and the PWA files are served with their types, never
  cached.
- Connection handling: a failed or slow request asks `/api/health` whether the platform is there. While it is
  not, a grey layer covers the app (nothing usable underneath, the page kept as it was) and the app checks
  every 2 s and when the network comes back; the data reloads as soon as it answers. A short drop only
  reloads the data; a command cut by it says "Connection lost" and is never resent. Opening the app with the
  platform out of reach shows the layer, not the sign-in page.
- A new logo: a house with an amber light, for the icons, the favicon and the header.
- Install banner (`docs/plans/install-banner.md`): on a phone or tablet browser, a banner at the top of every page
  offers to install the app. Install opens Chrome's own dialog when Chrome offers it, otherwise the steps for
  that browser (iPhone and iPad: Share → Add to Home Screen). "Not now" hides it for 7 days; it never shows in
  the installed app, nor in Chrome on Android once the app is installed (the manifest lists itself in
  `related_applications`).

### Changed
- The header mark is the new logo.
- Deployment: `docker-compose.yml` fixes the image (`cibrandocampo/nexus-home`) and `.env` chooses only its
  version, `DOCKER_NEXUS_VERSION` (was `DOCKER_IMAGE` and `APP_TAG`: rename it in an existing `.env`). Containers
  get fixed names (`nexus-app`, `nexus-db`). `.env.example` is regrouped: what a deployment sets first, one
  short comment each, tuning variables commented out with their defaults.

## 1.1.0 — 2026-12-18

### Added
- State push (phase B of `docs/plans/navigation-and-push.md`): boards on firmware 2.1.0+ push their
  state to `POST /api/devices/push/<instance id>` (their own token, rate limited, size bounded), the
  platform sets that address on each board (`hub_url`, from `DEVICE_BASE_URL`, which must be an IPv4
  address) and reads pushing boards only every `HEARTBEAT_S` (60 s, 10–600) to repair a lost push and
  see restarts; other boards keep `POLL_INTERVAL_S`. One locked, conditional write for every source of
  a board's state (polls, pushes, command answers), with the time it was read (`state_age_s`).
  Admins can take over a board that pushes to another platform. The device page says how each board
  is followed (and admins why it is polled), Settings counts the devices that push and says whether
  push is available; the door's "for …", the light's countdown and the uptime advance in the browser
  between reads. The simulator pushes like a board (`/sim/push_pause`, `/sim/push_resume`), and its
  uptime counts real seconds whatever `SIM_SPEED`.

### Changed
- The Docker Hub page is published from `platform/README.md` with download and version badges, and the
  weekly disposable email domains sync gets what it needs to open its pull request (#41).
- The disposable email domain list is refreshed from upstream (#40).
- Dependency updates: Mantine, react-router, Playwright, httpx2, ruff (#44–#54); FastAPI, uvicorn, Starlette,
  python-multipart, ruff, Vite, i18next, lucide-react, jsdom, react-router, the Playwright runner (#59, #63,
  #68–#79, in #67).

## 1.0.0 — 2026-12-15

### Added
- Platform created from [fastapi-react-template](https://github.com/cibrandocampo/fastapi-react-template)
  `af8fea9`: sign-in with an emailed code or a password, users and roles, profile (language, colour
  scheme, time zone), one production image with PostgreSQL 19, end-to-end tests (see `TEMPLATE.md`).
- Devices (phase 2): registry by LAN scan or address with tokens encrypted at rest (a board without a
  token gets one), state polling with online/offline and restarts, event history collected from the
  boards with who sent each command, commands with an audit trail, the boards' settings, restart and
  token rotation; dashboard, device pages, history and device administration (en, es, gl).
- Navigation and device pages (phase A of `docs/plans/navigation-and-push.md`): a bottom bar of fixed
  slots (Overview, Devices, History, Profile, Settings), one page per device for everyone with its admin
  sections for admins, a refresh button that reads the boards at once (`POST /api/devices/{id}/refresh`),
  the devices list and the firmware catalogue under Devices, and a Settings page with the platform's
  status (`/api/system/status`) and the users.
- Garage board simulator (`simulator/`) for the dev stack, the tests and the end-to-end suite.
- Firmware (phase 3): a catalogue of GitHub releases (`garage-v<version>`, SHA256SUMS and the .ota
  header checked) and uploaded builds (a `.bin` is converted like the board tool), kept in
  `$DATA_PATH/firmware`; updates installed from the platform and followed to the end, shaped like Home
  Assistant's `update` entity (`DEVICE_BASE_URL`); catalogue and update pages (en, es, gl). Synology
  deployment guide (`docs/deployment.md`).

### Fixed
- Firmware updates on real boards: the download is served with `Content-Length` spelled exactly so
  (uvicorn now runs with `--http h11`, which keeps header names as written). The boards' WiFi module
  matches that header case-sensitively and hung until a power cycle on `content-length`. The
  simulator now refuses such a download, as the module does.
