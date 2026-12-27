---
name: dev-workflow
description: Commands, toolchain and environment for nexusHome — building and testing firmware, devices on the LAN, the platform's dev stack (make targets, ports, migrations, dependencies, end-to-end suite), CI. Use when building, testing, flashing, debugging the toolchain or running anything in the project.
---

# Dev workflow — nexusHome

## Repository

```
devices/<device>/      one Arduino controller per device (firmware, tests, tools, docs)
platform/              the platform: FastAPI + React app managing the devices (see platform/README.md)
docs/plans/            feature plans          docs/tasks/  task files + INDEX.md
.github/workflows/     CI
```

## Firmware (garage: `devices/garage-iot-controller`)

Everything runs in the toolchain image (`docker/Dockerfile`: Debian, `g++`, `python3`, `arduino-cli`
1.6.0 with checksum, core `arduino:renesas_uno` 1.6.0). Run `make` from the device folder; the image is
built on first use, the project is bind-mounted at `/work` and the container runs as you.

```sh
make test                           # host tests (g++, -DHOST_TEST, stubs)
make build [version=x.y.z]          # host tests + compile -> dist/garage-<version>.bin
make ota version=x.y.z              # dist/garage-<version>.bin -> .ota (decoded back and checked)
make upload [port=/dev/ttyACM0]     # compile + USB flash (--device): the bench board only
make update ip=<ip> [version=]      # network update, host network (token: $GARAGE_TOKEN or asked)
make smoke ip=<ip>                  # read-only checks against a running board
make shell                          # a shell in the image
```

- Board: Arduino UNO R4 WiFi, core `arduino:renesas_uno` 1.6.0. No extra libraries.
- The scripts (`test/run.sh`, `tools/build.sh`, `tools/update.sh`, `tools/make_ota.py`) run inside the
  image; the Makefile is the host entry point. Build output stays inside the project (`build/`).
- `build/` and `dist/` are git-ignored.

### Devices on the LAN

| Board | Id | Address | Use |
|-------|----|---------|-----|
| Garage (production) | `garage-3562d4` | `http://10.1.3.103/` | Read-only (`GET`). Anything else: ask the user |
| Bench | `garage-33ad84` | `http://10.1.3.114/` (DHCP), `/dev/ttyACM0` | Free: flash, door commands, settings |

`make update` runs from Claude's shell too (bench board, 2026-12-15: `GARAGE_TOKEN=... make update ip=<ip>`, the
script's server on port 8070 of this computer); the bench board's token is in the dev platform's database
(decrypt it into a private file, never print it). The user runs it against the production board from a
terminal (`make update ip=<ip>` asks for the token). If it answers `server_unreachable`, this computer's
firewall blocks incoming port 8070; the bench board can also be flashed over USB (`make upload`).

The bench board has nothing wired; A0 floats (~200). Jumper tables are in the garage `NEXT_SESSION.md`.

## Sound system (`devices/sound-system`)

Single sketch for an Arduino UNO, no tests or tooling yet.

## Platform (`platform/`)

FastAPI + PostgreSQL + React, from fastapi-react-template (`platform/TEMPLATE.md`). Conventions in the
`platform-*` skills. Everything runs in Docker; run `make` from `platform/`.

```
platform/docker-compose.yml   production: app image + Postgres (deploy, or `make up` to try the image)
platform/Dockerfile           production image (API + built SPA)
platform/dev/                 dev compose (bind mounts, live reload) + Dockerfile.backend/.frontend
platform/e2e/                 production image + Postgres + Mailpit + Playwright, specs
platform/backend/ frontend/   the code
platform/simulator/           garage board simulator for tests and the dev stack (its README)
platform/.env(.example)       shared settings (.env is git-ignored); platform/docs/configuration.md
```

First time: `make init` (copies `.env.example` to `.env`, starts the dev stack). Sign in at
http://localhost:15173 with `ADMIN_EMAIL` / `ADMIN_PASSWORD` from `.env` (the first time it asks for a password of your own); codes arrive in Mailpit at
http://localhost:18025.

| Service | Port | Notes |
|---|---|---|
| `frontend` | 15173 | Vite, proxies `/api` to the backend |
| `backend` | 18000 | uvicorn `--reload`, migrations applied on start; `/api/docs` |
| `db` | 15432 | Postgres 18; `app` (dev) and `app_test` (tests) databases |
| `mailpit` | 18025 (UI), 11025 (SMTP) | every email of the dev stack |
| `oidc` | 19000 | a fake NAS to sign in with (`dev/oidc_provider`), as anyone; `POST /control {"down": true}` makes it fail |
| `sim-garage-a`, `sim-garage-b` | — (port 80 inside the network) | simulated garage boards `garage-5e1a0a`, `garage-5e1a0b`; tokens `SIM_GARAGE_*_TOKEN`, speed `SIM_SPEED`; hooks under `/sim/` |

The stack runs on a fixed network (`172.31.251.0/24`, backend at `172.31.251.10`, the boards push to
`http://172.31.251.10:8000`); the simulators push their state and are read every
`HEARTBEAT_S`. Every port and address is a `DEV_*` variable in `.env` (`.env.example`): a second dev stack
is a `.env` change. For a bench board, set a LAN-reachable address in Settings → Services (`DEV_DEVICE_BASE_URL` only
seeds an empty database).

| Target | Does |
|---|---|
| `make help` | list the targets |
| `make dev-up` / `dev-down` / `dev-logs` / `dev-ps` | start (build, wait healthy) / stop / follow logs / list the dev stack |
| `make test-backend` / `coverage-backend` | pytest / with coverage (fails under 95 %) |
| `make lint-backend` / `format-backend` | ruff check + format check / ruff format + safe fixes |
| `make test-frontend` / `lint-frontend` / `format-frontend` / `build-frontend` | vitest with coverage / eslint + prettier check / prettier write / Vite build |
| `make icons` | regenerate the app icons and favicon from `frontend/public/icons/source.svg` (`@vite-pwa/assets-generator` by `npx` in a throwaway Node container; commit the result) |
| `make lint-e2e` | Prettier check of `e2e/` |
| `make test-simulator` / `lint-simulator` / `format-simulator` | simulator tests with coverage (contract against the garage README and `http.cpp` included) / ruff / ruff format, the fake NAS included |
| `make test` / `lint` / `qa` | all unit tests / all linters / both (what CI checks before e2e) |
| `make e2e` | end-to-end suite against the production image; report in `e2e/artifacts/report`. Two Playwright projects: `chromium` (service workers blocked) and `pwa` (`tests/pwa/`, full Chromium treating `http://server:8000` as secure so the worker runs; depends on `chromium`, which adds the simulator boards; writes `artifacts/installability.json`) |
| `make db-migrate` / `db-revision m="…"` | apply migrations / autogenerate one (read and fix it before committing) |
| `make lock` | recompile `requirements*.txt` with hashes from the `.in` files |
| `make build` / `up` / `down` / `logs` / `pull` | production image `cibrandocampo/nexus-home:local` / the production compose (`DOCKER_NEXUS_VERSION=local make up`) |

Test and lint targets `exec` into the dev stack, so it must be up. Dependencies: backend — edit
`backend/requirements*.in`, `make lock`, rebuild the backend; frontend — `npm install <pkg>` inside the
frontend container, then restart it (a running Vite answers 504 "Outdated Optimize Dep" until
restarted); e2e — `e2e/package.json` pins `@playwright/test` to the image in `e2e/Dockerfile`, lockfile
regenerated with `node:26-alpine npm install --package-lock-only`. Database shell:
`docker compose --env-file .env -f dev/docker-compose.yml exec db psql -U app -d app`.

The end-to-end Playwright image copies the specs: rebuild it (`docker compose -f e2e/docker-compose.yml
build`, which `make e2e` does) after changing them. Its network is `172.31.250.0/24`: on a machine where it is taken,
`E2E_NET=10.77.2 make e2e`. The first administrator chooses their password in `global-setup.js`, and the other accounts from their
email in Mailpit (`activate` in `tests/helpers.js`). `signInAtNas` and `setNasDown` there drive the fake NAS (`oidc`); a spec that
changes the ways to sign in (`setAccess`) puts them back.

## CI

- `.github/workflows/ci.yml`: garage host tests + firmware build, on changes to
  `devices/garage-iot-controller/` or the workflow.
- `.github/workflows/platform*.yml` and `.github/dependabot.yml`: the platform (`platform-ci` skill).

```sh
gh pr checks <n> --watch
gh run view <run-id> --log-failed
```
