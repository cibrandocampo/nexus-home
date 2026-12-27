# Deploying on a Synology NAS

A step-by-step guide for a Synology with Container Manager (DSM 7.2 or later). Every variable is
described in [configuration.md](configuration.md); this page is the order to do things in. Any other
Docker host works the same way with `docker compose`.

What runs: the app (one image: API, web app, device polling, firmware updates) and PostgreSQL, from
`docker-compose.yml`.

## 1. The folder

1. In File Station, create a folder for the project, e.g. `/volume1/docker/nexus`.
2. Put `docker-compose.yml` and `.env.example` (renamed `.env`) from `platform/` in it.
3. Leave `DATA_PATH` at `./data` and create `data/postgres` inside the project folder (Container
   Manager does not create a missing bind-mount folder: the project would not start). Its owner does not
   matter: the database gives it to the user that writes it.

## 2. `.env`

Fill in at least:

| Variable | What to put |
|---|---|
| `DOCKER_NEXUS_VERSION` | `stable` (the latest platform release; the image itself is fixed in `docker-compose.yml`). |
| `APP_PORT` | The port the app listens on, e.g. `8000`. |
| `POSTGRES_PASSWORD` | `openssl rand -hex 24`. |
| `SECRET_KEY` | `openssl rand -hex 32`. |
| `DEVICE_TOKEN_KEY` | `openssl rand -base64 32 \| tr '+/' '-_'`. **Keep a copy with the backups**: it decrypts the device tokens and the mail password. |
| `SITE_URL` | The public address, `https://home.example.com`. |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | The first administrator. The password only opens the first setup. |
| `TRUSTED_PROXIES` | The reverse proxy as the app sees it (step 5). |

## 3. The firewall

If the DSM firewall is on (Control Panel → Security → Firewall), allow TCP `APP_PORT` from the boards'
network: they download updates from it and push their state to it. Nothing else has to reach the app
directly once the reverse proxy is in place; the app reaches the boards on their port 80 by itself.

## 4. First start

Container Manager → Project → Create: name `nexus`, path the folder above, "Use the existing
docker-compose.yml". Build and start. The app:

- migrates the database and creates the first administrator from `ADMIN_EMAIL`;
- checks GitHub for firmware releases (and again every `FIRMWARE_CHECK_HOURS`).

Check: `http://<NAS LAN IP>:<APP_PORT>/api/health` answers `{"status": "ok", …}`, and the project's two
containers are healthy.

## 5. HTTPS

Control Panel → Login Portal → Advanced → Reverse Proxy: from `https://home.example.com` (port 443) to
`http://localhost:<APP_PORT>`; a certificate for that name in Control Panel → Security → Certificate.
Then set `TRUSTED_PROXIES` (usually `172.16.0.0/12`, the Docker networks) and keep `COOKIE_SECURE=true`.
Details: [configuration.md, HTTPS](configuration.md#https-behind-a-reverse-proxy).

Now, at the `https://` address, sign in with `ADMIN_EMAIL` and `ADMIN_PASSWORD`: the app asks for your name and a password of your own. From then on
the one in `.env` opens nothing.

## 6. The devices

In Settings → Services, set the **networks to scan** (the LAN where the boards live, e.g.
`10.1.2.0/23`) and the **address for the boards**: `http://<NAS LAN IP>:<APP_PORT>`, e.g. `http://10.1.1.20:8000`. An IPv4
address, not a hostname (a board cannot resolve names), and not the HTTPS one.

Then Devices → Scan the network, and add each board (its access token, or
none: the platform gives a new board one). Firmware → Check GitHub now lists the published releases; a
device's page installs one. Settings shows when each board gets through to the address.

## 7. Email

Settings → Services → Email: the mail server that sends the sign-in codes and the links to choose a password. Fill it in,
**Send test email**, and save. Without it only people who already have a password, the first administrator among them, or
use the NAS (step 8) can sign in, and no account with a password can be created.

Then Settings → Users creates the accounts. To let people register by themselves, see Settings → Ways to sign in
([configuration.md, Signing in](configuration.md#signing-in)).

If a wrong server leaves everybody out (all the administrators sign in with a code), give one of them a password with
`restore_access` ([configuration.md, Signing in](configuration.md#signing-in)), or put a working server in `.env`
(`SMTP_HOST`, `SMTP_PORT`, `SMTP_TLS`, `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM`), then:

```sh
docker compose up -d   # the container gets the new variables
docker compose exec app python -m app.emails.settings clear --from-env
```

It forgets the stored server and takes the one in `.env`, at once. To turn email off instead, delete those lines from
`.env`, run `docker compose up -d` and use `clear` without `--from-env` (with them there, the next start imports them again).

## 8. Sign in with the NAS (optional)

People can enter with their Synology account: [nas-login.md](nas-login.md). Keep one administrator with a password for the day SSO
Server fails.

## 9. Backups

- Schedule a database dump (Task Scheduler, daily) as in
  [configuration.md, Backups](configuration.md#backups).
- Include `.env` (with `DEVICE_TOKEN_KEY`) in Hyper Backup.
  Leave `data/postgres` out (the dumps cover it): copied while the stack runs it is not consistent.

## Updating

From the project folder over SSH: `docker compose pull && docker compose up -d` (or, in Container
Manager, stop the project, pull the image in Registry/Image, and start it again). The app migrates
the database on start; updates running at that moment end as "interrupted" (check the device's
version). A release whose notes ask for it also needs its `docker-compose.yml` copied over the old one.
