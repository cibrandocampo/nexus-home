# nexusHome platform

The central place for nexusHome's WiFi controllers: it finds and registers the devices, keeps their
state and history, sends commands, changes their settings and updates their firmware. Home Assistant
integration comes later. Design and roadmap: [docs/plans/platform-middleware.md](../docs/plans/platform-middleware.md).

It is a FastAPI + PostgreSQL API and a React app in one Docker image, with sign-in (emailed code,
password or the account of a Synology NAS), users and roles (`user` sees devices and sends commands, `admin` manages everything). An
administrator creates the accounts, or lets people register and approves them. It started from a template: see [TEMPLATE.md](TEMPLATE.md).

## What it does

Five tabs in a bar at the bottom, the same for `user` and `admin`: **Overview**, **Devices**,
**History**, **Profile** and **Settings**.

- **Overview**: every device with its door and light, quick actions (opening a door asks for your
  PIN; closing and stopping are confirmed first), online or offline; a card's header opens its device. "Refresh all" reads every board now.
- **Devices**: the list for everyone (status, firmware, IP, WiFi signal; a row opens the device) and
  one page per device: state and controls, sensors, its information (IP, MAC, network, signal in words,
  uptime, versions) and "Refresh". Admins also scan the LAN or add a board by address (a new board
  without an access token gets one), remove boards, and on the device page change its stored settings,
  restart it, show or change its token. Device tokens are stored encrypted (`DEVICE_TOKEN_KEY`).
- **History**: the boards' event logs, collected as they happen, with the date each board gave them, and kept
  for a year (`EVENT_RETENTION_DAYS`), by day in each user's time zone, with who sent each command; filters by
  device, event and date.
- **Settings**: the platform's status for everyone (version, running since, devices online, the last
  firmware check); admins also set the mail server, the networks to scan and the address the boards use for
  the app, manage the users and approve the people who wait (`/settings/users`), and decide what each way to sign in
  allows (`/settings/access`).
- **Firmware** (role `admin`, `/devices/firmware`): releases from GitHub (`garage-v<version>`, checked
  every few hours) and uploaded builds (test versions, apart); a device's page installs one: the board
  downloads it from the platform, restarts and is followed to the end. Users see that
  an update is available. Shaped like Home Assistant's `update` entity.

The old `/admin/...` addresses redirect to their new places.

It installs as an app on a phone or a computer, updates itself, and says plainly when the platform cannot be
reached (a grey layer, back by itself): [docs/install-app.md](docs/install-app.md).

Boards on firmware 2.1.0 or later push their state to the platform on every change (to
the address for the boards, in Settings, which the platform writes on each one as its `hub_url`): a change shows within a
second, and the platform reads such a board only every `HEARTBEAT_S` (60 s) to know it is alive and to
repair a lost push. Older boards, boards whose pushes fail and boards that push to another platform are
polled every `POLL_INTERVAL_S` (2 s). Each device's page says how it is followed ("Push (heartbeat every
60 s)" or "Polled every 2 s"; admins also see why it is polled, and can take over a board that pushes to
another platform), and Settings counts the devices that push. Between two reads the pages advance the
door's "for …", the light's countdown and the uptime by themselves. The boards' own API is described in
each device's README (`devices/garage-iot-controller/README.md`).

The platform follows boards on **firmware 3.0.0 or later**. An older one still shows its state and takes commands and
updates, marked "Firmware update needed", but its history is not kept until it is updated.

- Boards have no clock: every request the platform sends one, except the open `/health`, carries its access token and the time
  (`Nexus-Time`, UTC),
  and the board dates its own events with it, also those the platform reads hours later. Keep the server's clock right.
- Which state is the newest and which events are new come from what the board counts (`boot_id`, `rev`, `seq`), never from
  comparing clocks: a board whose uptime falls behind is followed as usual.
- A board that refuses the stored token stays online with the notice "The device refuses its access token": an admin enters
  the new one on its page ("Change address or token").

## Development

Everything runs in Docker; the host needs Docker with Compose, `make` and `git`.

```sh
cd platform
make init        # creates .env and starts the dev stack
```

Then open http://localhost:15173 and sign in with `ADMIN_EMAIL` / `ADMIN_PASSWORD` from `.env`: it asks for your name
and a password of your own. Emails land in Mailpit at http://localhost:18025. Two simulated garage boards run in the dev stack
(`simulator/`, see its README); add them from Devices with a scan of the compose network or by name
(`sim-garage-a`, `sim-garage-b`, tokens in `.env`). `make help` lists every target (tests, linters,
end-to-end suite, migrations, production image).

## Deployment

One app container and PostgreSQL, with `docker-compose.yml` and `.env` (Synology Container Manager or
any Docker host). Every variable, HTTPS and backups: [docs/configuration.md](docs/configuration.md).
Step by step on a Synology: [docs/deployment.md](docs/deployment.md). Signing in with its accounts:
[docs/nas-login.md](docs/nas-login.md).
