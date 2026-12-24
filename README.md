<p align="center">
  <img src="https://raw.githubusercontent.com/cibrandocampo/nexus-home/main/platform/frontend/public/icons/pwa-192x192.png" width="112" height="112" alt="nexusHome logo"/>
</p>

<h1 align="center">nexusHome</h1>

<p align="center">
  <i>A home automation hub for the devices you build yourself.</i>
  <br/>
  Arduino controllers on your WiFi, one platform to run them, Home Assistant next. Your LAN, your hardware.
</p>

<p align="center">
  <a href="https://github.com/cibrandocampo/nexus-home/releases"><img src="https://img.shields.io/github/v/release/cibrandocampo/nexus-home?filter=platform-v*&label=Release&color=blue" alt="Last platform release"/></a>
  <a href="https://github.com/cibrandocampo/nexus-home/releases"><img src="https://img.shields.io/github/v/release/cibrandocampo/nexus-home?filter=garage-v*&label=Release&color=blue" alt="Last garage firmware release"/></a>
  <a href="https://github.com/cibrandocampo/nexus-home/actions/workflows/platform.yml"><img src="https://img.shields.io/github/actions/workflow/status/cibrandocampo/nexus-home/platform.yml?branch=main&label=Platform%20CI" alt="Platform CI"/></a>
  <a href="https://github.com/cibrandocampo/nexus-home/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/cibrandocampo/nexus-home/ci.yml?branch=main&label=Firmware%20CI" alt="Firmware CI"/></a>
  <a href="https://hub.docker.com/r/cibrandocampo/nexus-home"><img src="https://img.shields.io/docker/pulls/cibrandocampo/nexus-home?label=Docker%20pulls&color=blue" alt="Docker Hub pulls"/></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white" alt="Python"/>
  <img src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white" alt="FastAPI"/>
  <img src="https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white" alt="PostgreSQL"/>
  <img src="https://img.shields.io/badge/React-20232A?logo=react" alt="React"/>
  <img src="https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white" alt="Docker"/>
  <img src="https://img.shields.io/badge/Arduino-00878F?logo=arduino&logoColor=white" alt="Arduino"/>
</p>

---

## What it is

Two blocks that work together:

- **Device controllers** (`devices/`): an Arduino board per device, on the home WiFi. Each one does its
  job on its own (a button still opens the garage with the network down) and exposes a small REST API
  shaped like Home Assistant entities.
- **The platform** (`platform/`): FastAPI + PostgreSQL + React in one Docker image. It finds the boards
  on the LAN, keeps their state and history, sends commands, changes their settings and updates their
  firmware over the network. Sign-in by emailed code or password, with users and roles.

What the platform does today:

- **Dashboard and device pages**: every device with its door and light, quick actions, sensors,
  online or offline (polled every 2 s, or read on demand with "Refresh"); a devices list and one page per
  device for every user.
- **History**: the boards' event logs, dated by the boards and kept for a year, with who sent each command.
- **Administration**: LAN scan or add by address, tokens encrypted at rest, settings, restart, token
  rotation; a settings page with users, the platform's status and its services (email, networks to scan, the
  address the boards use).
- **Firmware**: GitHub releases and uploaded test builds; a device's page installs one and follows it to
  the end, shaped like Home Assistant's `update` entity.

Details: [platform/README.md](platform/README.md).

## Devices

### Garage IoT Controller

Garage door and lighting on an Arduino UNO R4 WiFi, in production on a real door.

- Door control by button or API, with the door's sensor and a stop part way
- Automatic light from the door state and the light level (night threshold)
- Status on the LED matrix; web page with actions and the recent activity log
- REST API mapped onto Home Assistant entities; updates over the network (no rollback: try them on a
  bench board first)
- WiFi with automatic reconnection

[devices/garage-iot-controller/README.md](devices/garage-iot-controller/README.md)

### Smart Sound System Controller

Automates a legacy sound system (Sony HCD-H150/H500) on an Arduino UNO: it watches the TV and
Chromecast audio inputs, powers the system on and picks the input (the TV first) when a signal is
confirmed, and powers it off after a quiet period.

[devices/sound-system/README.md](devices/sound-system/README.md)

## Getting started

Everything runs in Docker; the host needs Docker with Compose, `make` and `git`.

```sh
cd platform
make init        # creates .env and starts the dev stack at http://localhost:15173
```

Two simulated garage boards run in the dev stack, so no hardware is needed to try it. For the firmware,
`make help` in the device folder (host tests, build, USB upload, network update), all in a container.

| | |
|---|---|
| [Platform](platform/README.md) | What it does, development, `make` targets |
| [Configuration](platform/docs/configuration.md) | Every environment variable, HTTPS, backups |
| [Deployment](platform/docs/deployment.md) | Step by step on a Synology NAS |
| [Garage controller](devices/garage-iot-controller/README.md) | Wiring, API, settings, releases, updates |
| [Plan](docs/plans/platform-middleware.md) | Platform design and roadmap |

### Adding a new device

1. Create a directory under `devices/` with a descriptive name.
2. Implement the controller following the garage controller's structure and API.
3. Document it in its own `README.md` and add it to this file.

## Project structure

```
nexus-home/
├── devices/
│   ├── garage-iot-controller/   # firmware/, test/, tools/, docker/, README, NOTES
│   └── sound-system/            # audio.ino, README
├── platform/                    # backend/, frontend/, simulator/, e2e/, dev/, docs/
├── docs/                        # plans/ and tasks/
└── .github/workflows/           # firmware CI and releases, platform CI and image
```

## Roadmap

- [x] Garage controller v2 in production, releases on GitHub
- [x] Platform: sign-in, users and roles
- [x] Platform: devices (LAN scan, state, history, commands, settings, dashboard)
- [x] Platform: firmware releases and updates over the network
- [x] Platform: navigation and device pages; boards push their state (garage firmware 2.1.0)
- [ ] Home Assistant integration ([plan](docs/plans/platform-middleware.md))
- [ ] Device scheduling and automation rules

## Development

This project is developed hand in hand with [Claude](https://claude.com/claude-code) (Anthropic's AI, through
Claude Code). Claude writes most of the code, tests and documentation; the maintainer sets the
direction, takes the decisions, reviews and merges every pull request, and is the only one who acts on
the production hardware. Commits do not carry per-commit co-author lines: this section is the
attribution for the whole repository.

Every feature goes through the same process (the workflow is in [CLAUDE.md](CLAUDE.md)):

1. **Brainstorming**: the idea is discussed with the maintainer; open questions are asked, not
   assumed.
2. **Planning**: a plan in `docs/plans/` (design, decisions, scope), split into self-contained tasks
   in `docs/tasks/`.
3. **Refuting**: before any code, an independent `refuter` agent tries to prove the plan and the tasks
   wrong (assumptions checked against the code, the boards and their docs, failure modes, simpler
   alternatives); each objection is fixed or answered in the plan.
4. **Build**: one task at a time, one commit per task, on one branch per feature (or per phase).
5. **QA**: an independent QA agent re-runs every check from scratch and returns the task until it
   passes; evidence is kept per task.
6. **CI support & Deploy**: the pull request goes green in CI (`ci.yml` for the garage firmware,
   `garage-release.yml` for its releases, `platform.yml` for the platform), the maintainer merges, and
   the deployment is documented ([platform/docs/deployment.md](platform/docs/deployment.md)).

## License

[GNU AGPL-3.0](LICENSE). Use it, change it and self-host it; if you distribute it or run a modified
version as a network service, its source must stay available under the same licence. No warranty.
