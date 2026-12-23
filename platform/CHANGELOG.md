# Changelog

All notable changes to the nexusHome platform. Versions follow [Semantic Versioning](https://semver.org/);
a published GitHub release `platform-vX.Y.Z` publishes the image tags `X.Y.Z` and `stable`.

## Unreleased

### Fixed
- A device's state froze after a long time without reads (the platform switched off for the night): the
  board's clock drifted a few seconds over the gap, every read looked like a restart and was turned down, so
  the platform kept showing the door as it was before (closed while it was open) with the device online. A
  "restart" whose boot is before the stored read is now an ordinary read. A real restart during the gap of a
  board whose clock runs fast was also missed (its lower `rev` turned down): the boot check now allows for
  1 % clock drift.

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
