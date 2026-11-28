# nexusHome

A modular home automation hub for managing IoT devices in your home. This project consists of two main components: a web platform for centralized device management and Arduino-based controllers for each IoT device.

## Architecture

The project is structured in two main blocks:

### 1. Web Platform
A centralized web application for managing all IoT devices:
- **Middleware** (`platform/`, FastAPI + PostgreSQL + React, in Docker), built in phases: sign-in, users and roles are in place (phase 1); registering the WiFi devices, their state, history, commands and settings come in phase 2, firmware updates in phase 3, Home Assistant integration later. See [platform/README.md](platform/README.md).
- **Purpose**: Provides a unified interface to monitor, control, and configure all connected IoT devices

### 2. Arduino Device Controllers
Individual Arduino-based controllers for each IoT device:
- Each device has its own controller module
- Controllers communicate with the web platform via WiFi
- Each controller exposes a REST API for device control and status monitoring

## Project Structure

```
nexus-home/
├── devices/                    # Arduino device controllers
│   ├── garage-iot-controller/ # Garage door and lighting controller
│   │   ├── firmware/          # Arduino sketch
│   │   ├── test/              # Host tests and API smoke test
│   │   └── README.md          # Device-specific documentation
│   └── sound-system/          # Smart sound system controller
│       ├── audio.ino          # Arduino source code
│       └── README.md          # Device-specific documentation
├── platform/                   # Web platform (FastAPI + React, Docker)
└── README.md                  # This file
```

## Current Devices

### Garage IoT Controller
An Arduino-based controller for automated garage door and lighting system using Arduino UNO WiFi R4.

**Features:**
- Garage door control via button or API
- Automatic lighting based on door state and time of day
- Real-time status display on LED matrix
- Web page with action buttons and a recent activity log
- REST API for remote control, designed to map onto Home Assistant entities
- WiFi connectivity with automatic reconnection

See [devices/garage-iot-controller/README.md](devices/garage-iot-controller/README.md) for detailed documentation.

### Smart Sound System Controller
An Arduino-based controller for automating legacy sound systems (compatible with Sony HCD-H150/H500) using Arduino UNO.

**Features:**
- Automatic audio signal detection from multiple inputs (TV and Chromecast)
- Priority-based input switching (TV has priority over Chromecast)
- Automatic system power management (turns on/off based on signal presence)
- Signal confirmation system to prevent false activations
- Real-time signal monitoring and response
- Serial logging for debugging and monitoring

**How it works:**
The controller continuously monitors audio signal levels from two inputs. When a signal is detected and confirmed, it automatically turns on the sound system and switches to the appropriate input. When no signal is detected for a configured period, it automatically turns off the system to save power.

See [devices/sound-system/README.md](devices/sound-system/README.md) for detailed documentation.

## Getting Started

### Prerequisites
- Docker with Compose, `make` and `git`: the platform and its tools run in containers
  ([platform/README.md](platform/README.md))
- For device controllers: the firmware toolchain runs in Docker too (`make help` in the device folder); the Arduino IDE also works

### Adding a New Device

1. Create a new directory under `devices/` with a descriptive name
2. Implement the Arduino controller following the structure of existing devices
3. Document the device in its own README.md
4. Update this README to include the new device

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

## Future Development

- [x] Platform phases 2 (devices) and 3 (firmware updates)
- [ ] Home Assistant integration ([plan](docs/plans/platform-middleware.md))
- [x] Device discovery and registration (LAN scan)
- [x] Centralized device management dashboard
- [x] Authentication and roles (platform phase 1: sign-in by email code or password, users, roles)
- [ ] Support for device scheduling and automation rules

## License

See [LICENSE](LICENSE) file for details.
