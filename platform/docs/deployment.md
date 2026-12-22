# Deploying on a Synology NAS

A step-by-step guide for a Synology with Container Manager (DSM 7.2 or later). Every variable is
described in [configuration.md](configuration.md); this page is the order to do things in. Any other
Docker host works the same way with `docker compose`.

What runs: the app (one image: API, web app, device polling, firmware updates) and PostgreSQL, from
`docker-compose.yml`. A one-off `firmware-perms` container starts first and exits.

## 1. The folder

1. In File Station, create a folder for the project, e.g. `/volume1/docker/nexus`.
2. Put `docker-compose.yml` and `.env.example` (renamed `.env`) from `platform/` in it.
3. Leave `DATA_PATH` at `./data` and create, inside the project folder, `data/postgres` and
   `data/firmware` (Container Manager does not create a missing bind-mount folder: the project would
   not start). Their owner does not matter: the containers give each one to the user that writes it.

## 2. `.env`

Fill in at least:

| Variable | What to put |
|---|---|
| `DOCKER_NEXUS_VERSION` | `stable` (the latest platform release; the image itself is fixed in `docker-compose.yml`). |
| `APP_PORT` | The port the app listens on, e.g. `8000`. |
| `POSTGRES_PASSWORD` | `openssl rand -hex 24`. |
| `SECRET_KEY` | `openssl rand -hex 32`. |
| `DEVICE_TOKEN_KEY` | `openssl rand -base64 32 \| tr '+/' '-_'`. **Keep a copy with the backups**: it decrypts the device tokens. |
| `SITE_URL` | The public address, `https://home.example.com`. |
| SMTP settings, `EMAIL_FROM` | Your mail provider (sign-in codes). |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | The first administrator. |
| `SCAN_RANGES` | The LAN where the boards live, e.g. `10.1.2.0/23`. |
| `DEVICE_BASE_URL` | `http://<NAS LAN IP>:<APP_PORT>`, e.g. `http://10.1.1.20:8000`: where the boards download firmware updates and push their state (firmware 2.1.0+). An IPv4 address, not a hostname (a board cannot resolve names); plain HTTP on the LAN, not the HTTPS address. |
| `TRUSTED_PROXIES` | The reverse proxy as the app sees it (step 5). |

## 3. The firewall

If the DSM firewall is on (Control Panel → Security → Firewall), allow TCP `APP_PORT` from the boards'
network (the `SCAN_RANGES` subnet): they download updates from it. Nothing else has to reach the app
directly once the reverse proxy is in place; the app reaches the boards on their port 80 by itself.

## 4. First start

Container Manager → Project → Create: name `nexus`, path the folder above, "Use the existing
docker-compose.yml". Build and start. The app:

- migrates the database and creates the first administrator from `ADMIN_EMAIL`;
- checks GitHub for firmware releases (and again every `FIRMWARE_CHECK_HOURS`).

Check: `http://<NAS LAN IP>:<APP_PORT>/api/health` answers `{"status": "ok", …}`. In the project's log
the `firmware-perms` container ends with exit code 0.

## 5. HTTPS

Control Panel → Login Portal → Advanced → Reverse Proxy: from `https://home.example.com` (port 443) to
`http://localhost:<APP_PORT>`; a certificate for that name in Control Panel → Security → Certificate.
Then set `TRUSTED_PROXIES` (usually `172.16.0.0/12`, the Docker networks) and keep `COOKIE_SECURE=true`.
Details: [configuration.md, HTTPS](configuration.md#https-behind-a-reverse-proxy).

## 6. The devices

Sign in as the administrator, Devices → Scan the network, and add each board (its access token, or
none: the platform gives a new board one). Firmware → Check GitHub now lists the published releases; a
device's settings page installs one.

## 7. Backups

- Schedule a database dump (Task Scheduler, daily) as in
  [configuration.md, Backups](configuration.md#backups).
- Include `.env` (with `DEVICE_TOKEN_KEY`) and `data/firmware` (uploaded files) in Hyper Backup.
  Leave `data/postgres` out (the dumps cover it): copied while the stack runs it is not consistent.

## Updating

From the project folder over SSH: `docker compose pull && docker compose up -d` (or, in Container
Manager, stop the project, pull the image in Registry/Image, and start it again). The app migrates
the database on start; updates running at that moment end as "interrupted" (check the device's
version).
