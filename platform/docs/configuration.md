# Configuration and deployment

The app is configured through environment variables, read from `.env` (copy `.env.example`: what a deployment
must set comes first; tuning variables are commented out with their defaults). Both the
production stack (`docker-compose.yml`) and the development stack (`dev/docker-compose.yml`) use it; the
development stack overrides a few values itself (database URL, Mailpit, `SITE_URL`, rate
limits off).

## Deploying

1. Copy `docker-compose.yml` and `.env.example` (as `.env`) to the server, for example a folder on a
   Synology NAS used as a Container Manager project.
2. Fill in `.env`: at least `POSTGRES_PASSWORD`, `SECRET_KEY`, `DEVICE_TOKEN_KEY`, `SITE_URL`,
   `ADMIN_EMAIL` and `ADMIN_PASSWORD`. The mail server is set later, in Settings → Services → Email.
3. Start it: `docker compose up -d` (or create the project in Container Manager). The app migrates the
   database on start and creates the first administrator from `ADMIN_EMAIL`, who chooses their own
   password the first time they sign in.
4. Point the reverse proxy at `APP_PORT` (see [HTTPS](#https-behind-a-reverse-proxy)).

Updating: change `DOCKER_NEXUS_VERSION` if needed, then `docker compose pull && docker compose up -d`.

The app container runs as a non-root user with a read-only filesystem and keeps everything in the database,
which writes in `$DATA_PATH/postgres`. Step by step on a Synology:
[deployment.md](deployment.md).

## Variables

### Project and deployment

| Variable | Default | Purpose |
|---|---|---|
| `PROJECT_NAME` | `nexus` | Compose project name (container and network names). |
| `APP_NAME` | `nexusHome` | Name shown in emails and the API title. |
| `LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING` or `ERROR`. App messages carry ids, never emails, names, codes or tokens; the access log records client address, method, path (without the query string) and status. |
| `DOCKER_NEXUS_VERSION` | `stable` | Version of the image `cibrandocampo/nexus-home` (fixed in `docker-compose.yml`): `stable`, `latest`, a version (`1.2.0`) or `local` (`make build`). |
| `APP_PORT` | `8000` | Host port the app is published on. |
| `DATA_PATH` | `./data` | Folder for persistent data (`postgres/` inside). |
| `ENV` | `production` | Set by the compose files; production enforces the secret check below and hides the API docs. |
| `APP_VERSION` | `dev` | Set by the image build; reported by `/api/health`. |
| `STATIC_DIR` | `/app/static` | Where the image keeps the built frontend. Not set by hand. |

### Database

| Variable | Default | Purpose |
|---|---|---|
| `POSTGRES_USER` | `app` | Database user. |
| `POSTGRES_PASSWORD` | — | Database password. Letters and digits only: it goes into the database URL. |
| `POSTGRES_DB` | `app` | Database name. |
| `DATABASE_URL` | built from the three above | Set by `docker-compose.yml` (`postgresql+asyncpg://…@db:5432/…`); set it yourself only to use another PostgreSQL server. |

### Sessions

| Variable | Default | Purpose |
|---|---|---|
| `SECRET_KEY` | `change-me` | Signs access tokens. **Production refuses to start** with the default or a key shorter than 32 bytes. Generate one: `openssl rand -hex 32`. Changing it signs everyone out of their current access token (refresh still works). |
| `ACCESS_TOKEN_MINUTES` | `15` | Lifetime of an access token. |
| `REFRESH_TOKEN_DAYS` | `30` | How long a session lasts without use. |
| `REFRESH_REUSE_GRACE_SECONDS` | `10` | A just-rotated refresh token sent again within this window (two tabs) is refused without ending the session. |
| `BCRYPT_ROUNDS` | `12` | Password hashing cost. |
| `COOKIE_SECURE` | `true` | Refresh cookie only over HTTPS. Set `false` only when the app is served over plain HTTP. |

### Email

| Variable | Default | Purpose |
|---|---|---|
| `SITE_URL` | `http://localhost:15173` | Public address of the app, used in email links and for the way back from the NAS. |
| `SMTP_TIMEOUT_SECONDS` | `10` | Give up on the SMTP server after this long. |
| `EMAIL_BACKEND` | `smtp` | `memory` keeps emails in memory without sending them (tests only). |

The mail server is not a variable: an administrator sets it in **Settings → Services → Email** (server, port, security, user,
password, sender and, if wanted, the start of every subject, such as `[nexus-home]`), and can send a test email before
saving. The password is stored encrypted, is never shown again and only goes to the server it was saved for.

`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_TLS` (`none`, `starttls` or `ssl`) and `EMAIL_FROM`, which
set it until 1.3, are only a seed now: read when the app starts and the database has no email settings yet (an upgrade,
a scripted installation, the development and end-to-end stacks).

### Signing in

What each way to sign in allows is not a variable: an administrator sets it in **Settings → Ways to sign in**.

| Way | It can be |
|---|---|
| SSO: the account of the NAS | Off · Sign in · Register, and an administrator approves (the default) · Register and enter at once. Needs [its connection data](#signing-in-with-the-nas-oidc); off without them |
| Code by email | Off · Sign in (the default) · Register, and an administrator approves · Register and enter at once |
| Password | Off · Sign in (the default). An administrator creates these accounts; each person chooses their password from an emailed link, valid for 3 days |

At least one administrator able to sign in must always remain: a change that would leave none is refused. If they still
cannot get in (a forgotten password, a mail server that fails), from the server:

```sh
docker compose exec app python -m app.users.restore_access <email>
```

It turns signing in with a password on, moves that administrator to a password (giving their access back if it was withdrawn), closes their open sessions and prints a
link to choose it. Open it on the platform's address.

**What needs the mail server**: the codes to sign in, creating an account with a password or moving one to it, a forgotten
password, and changing the door PIN of an account that uses codes or the NAS. Without it only people who already have a password, or use the NAS, get in. The links
also need `SITE_URL` to be the real address.

| Variable | Default | Purpose |
|---|---|---|
| `OTP_MINUTES` | `10` | Validity of an email code. |
| `OTP_MAX_ATTEMPTS` | `5` | Wrong codes before a code is spent. |
| `LOCKOUT_ATTEMPTS`, `LOCKOUT_MINUTES` | `5`, `15` | Wrong passwords within the window that lock password login for the account. |
| `UNVERIFIED_SIGNUP_DAYS` | `7` | Registrations whose code was never entered are deleted after this. |
| `BLOCK_DISPOSABLE_EMAIL` | `true` | Refuse sign-ups from disposable email domains. |
| `DISPOSABLE_EMAIL_EXTRA_DOMAINS` | empty | Comma-separated domains to block as well. |
| `DISPOSABLE_EMAIL_ALLOW_DOMAINS` | empty | Comma-separated domains to allow although listed. |

### Signing in with the NAS (OIDC)

Adds a "Sign in with …" button to the sign-in page. Step by step on a Synology NAS: [nas-login.md](nas-login.md).

| Variable | Default | Purpose |
|---|---|---|
| `OIDC_DISCOVERY_URL` | empty | The provider's discovery document. On Synology: `https://<nas>/webman/sso/.well-known/openid-configuration`. **Production refuses to start** if it is not `https`. |
| `OIDC_CLIENT_ID` | empty | Application ID given by the provider. |
| `OIDC_CLIENT_SECRET` | empty | Application secret given by the provider. |
| `OIDC_PROVIDER_NAME` | `Synology` | The name on the button. |
| `OIDC_ALLOW_HTTP` | `false` | Accept a provider without `https` (tests only). |

It is on when the first three are set, unless an administrator turns it off. Production then also needs `SITE_URL`: the redirect URI
to register is `<SITE_URL>/api/auth/oidc/callback`, with no final slash.

### Rate limits and proxies

| Variable | Default | Purpose |
|---|---|---|
| `RATE_LIMIT_ENABLED` | `true` | Per-address and per-account limits on login endpoints (in memory, one process). |
| `TRUSTED_PROXIES` | empty | Comma-separated IPs or CIDRs of reverse proxies whose `X-Forwarded-For` is trusted. |

### First administrator

| Variable | Default | Purpose |
|---|---|---|
| `ADMIN_EMAIL` | empty | With `ADMIN_PASSWORD`, the administrator created at start-up when no admin exists. An existing user with this email is never changed. |
| `ADMIN_PASSWORD` | empty | Only opens the first setup, where the administrator chooses their own password; not used afterwards. It must follow the password rules (10+ characters, not only digits, not the email) or the app refuses to start. Both empty: no administrator is created. |

### Devices

| Variable | Default | Purpose |
|---|---|---|
| `DEVICE_TOKEN_KEY` | the development key | Fernet key (url-safe base64 of 32 bytes) that encrypts the device tokens and the mail server's password in the database. **Production refuses to start** with the development key or a malformed one. Generate one: `openssl rand -base64 32 \| tr '+/' '-_'`. Back it up with the database: if it is lost or changed, every stored token becomes unreadable and each device answers `device_token_unreadable` until an admin re-enters its token, and Settings → Services → Email asks for the mail password again. |
| `DEVICE_TIMEOUT_S` | `3` | Seconds to wait for a board's answer before it counts as unreachable. |
| `SCAN_CONCURRENCY` | `64` | Addresses probed at once (1 to 256). Each address gets one probe, so no board ever sees more than one request from the scan. |
| `SCAN_TIMEOUT_S` | `1.5` | Seconds to wait for each address. With the defaults a /24 takes about 8 s and the default /23 about 16 s: most addresses do not answer and wait the full timeout. Each address is probed once: a board busy answering someone else at that moment can be missed; scan again. |
| `POLL_INTERVAL_S` | `2` | Seconds between two `GET /state` reads of each device (0.5 to 60). The device page shows changes within about this time. |
| `POLL_OFFLINE_AFTER` | `3` | Failed reads in a row before a device counts as offline. A failed read is retried after 0.5 s, so with `DEVICE_TIMEOUT_S` 3 a silent board is offline after about 12 s. |
| `POLL_OFFLINE_INTERVAL_S` | `5` | Seconds between reads of an offline device; it is back online on the first answer. |
| `HEARTBEAT_S` | `60` | Seconds between two reads of a board that pushes its state to this platform (firmware 2.1.0+, 10 to 600). Its changes arrive at once by push; the read only proves it is alive and repairs a lost push. Boards on older firmware, or whose pushes fail, keep `POLL_INTERVAL_S`. |
| `EVENT_RETENTION_DAYS` | `365` | Days the event history is kept; the hourly clean-up deletes older events. |
| `LOG_READ_EVERY_S` | `60` | Each online device's event log is read on every change it reports and at least this often. A board keeps only its last 64 events: more than that between two reads (a burst of commands) loses the oldest, and the platform logs a warning. |

### Firmware

| Variable | Default | Purpose |
|---|---|---|
| `GITHUB_REPO` | `cibrandocampo/nexus-home` | Repository whose GitHub Releases tagged `<type>-v<version>` the platform installs (`.github/workflows/garage-release.yml` makes them). Public: no token. |
| `FIRMWARE_CHECK_HOURS` | `6` | Hours between GitHub checks for new releases, 1 to 168 (the scheduler runs hourly); an admin can also check at once. |
| `FIRMWARE_MAX_BYTES` | `1048576` | Largest file an admin can upload (`.ota` or `.bin`). |
| `GITHUB_API_URL` | `https://api.github.com` | GitHub API base. Changed only by tests (e2e points it nowhere). |

### Networks to scan and address for the boards

Two values are not variables: an administrator sets them in **Settings → Services**, and they count at once, with no restart.

- **Networks to scan**: the LAN where the boards live (for example `10.1.2.0/23`), not the Docker network. Comma-separated IPv4
  ranges or addresses: 16 at most, with 1024 addresses in all. They can also be edited before a single scan.
- **Address for the boards**: the app as the boards reach it, `http://<LAN IP>:<APP_PORT>`. On the Synology, the NAS's LAN IP and
  `APP_PORT`, not the HTTPS proxy address. It must be an IPv4 address of a private network with its port: a board cannot resolve names,
  and it sends its access token there. The boards download their updates from it and push their state to it (firmware 2.1.0+): the
  platform writes it on each board as its `hub_url`, when the board has none or another platform it replaced stopped receiving it
  (admins can take a board over from another platform). Empty: no updates, and the boards are polled.

A saved address has to prove itself: Settings shows each board once a push of its own arrives through it. Until then the door and the
light work as always, the board is polled, and its firmware cannot be updated (an update from a wrong address can hang a board until
its power is cut). To test an address again, save it again.

`SCAN_RANGES` and `DEVICE_BASE_URL`, which set them until 1.4, are only a seed now: read when the app starts and the database has
neither yet (an upgrade, a scripted installation, the development and end-to-end stacks). An address imported this way was already in
use and needs no proof. While the line is in `.env` it still has to be well formed (`http://`, no path) or the app does not start.

### Device simulators (development only)

Read by `dev/docker-compose.yml` for its two simulated garage boards; production ignores them.

| Variable | Default | Purpose |
|---|---|---|
| `SIM_GARAGE_A_TOKEN` | `sim-garage-a-token` | Access token of `sim-garage-a` (`garage-5e1a0a`). |
| `SIM_GARAGE_B_TOKEN` | `sim-garage-b-token` | Access token of `sim-garage-b` (`garage-5e1a0b`). |
| `SIM_SPEED` | `1` | Simulated seconds per real second (door travel, timers). |

## Reaching the devices

The app talks to the boards over plain HTTP on the LAN (`http://<board>/api/v1/…`): polling every
`POLL_INTERVAL_S`, commands, settings and the discovery scan. With the default bridge network of
`docker-compose.yml` the container reaches the LAN through the host (on a Synology, the NAS's own
network; Container Manager needs no extra setting); nothing else is needed.

- Boards get their address by DHCP: a board registered by IP that moves is followed by the next scan
  (only when its old address no longer answers as that board, so a copied identity never receives the
  token). Reserving their addresses on the router avoids the question.
- The boards accept one connection at a time; the app never sends them two requests at once. Keep
  other heavy pollers off them.
- Firmware updates need the opposite direction too: the boards download from the app's LAN address
  and port (Settings → Services → Address for the boards), so that port must be open to them.

## HTTPS behind a reverse proxy

The app speaks plain HTTP on `APP_PORT`; HTTPS is the reverse proxy's job (on Synology: Control Panel →
Login Portal → Advanced → Reverse Proxy, from `https://app.example.com` to `http://localhost:APP_PORT`).

- Keep `COOKIE_SECURE=true`: the browser only sees HTTPS.
- Set `TRUSTED_PROXIES` to the proxy's address as the app sees it (on the same host usually the Docker
  network gateway, e.g. `172.16.0.0/12`). Without it every request seems to come from the proxy and the
  per-address rate limits apply to everyone at once. Only list proxies you control: a trusted proxy can
  claim any client address.
- `SITE_URL` must be the public `https://` address.
- The app sends its own security headers (CSP, `X-Frame-Options`, `Referrer-Policy`,
  `X-Content-Type-Options`); the proxy may add HSTS.

## Backups

All state is in Postgres, the firmware files included, except the key that decrypts the device tokens: keep a copy of
`DEVICE_TOKEN_KEY` (from `.env`) with the backups. Without it a restored database works, but each
device must be given its token again (Devices → device → Change address or token).

A consistent dump while the stack runs:

```sh
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > backup-$(date +%F).dump
```

Restore into a fresh database (no data yet for this Postgres version), before the app starts on it:

```sh
docker compose up -d db
docker compose exec -T db sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists' < backup.dump
docker compose up -d
```

On Synology, Hyper Backup of the `DATA_PATH` folder is only consistent with the stack stopped; prefer
scheduled dumps (Task Scheduler running the first command).

## Upgrading PostgreSQL to a new major version

A new major version cannot open an older one's files. The image keeps each major in its own folder
(`$DATA_PATH/postgres/18/docker`), so a new one starts empty next to the old data. Upgrading (say
18 → 19) is a dump and restore:

1. Take a dump as above, then `docker compose down`.
2. Change the `db` image in `docker-compose.yml` (`postgres:19-alpine`).
3. Restore as above: `up -d db`, `pg_restore`, then `up -d`.
4. Once the app works, delete the old major's folder (`$DATA_PATH/postgres/18`).
