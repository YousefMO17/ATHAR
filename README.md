# ATHAR — أثر

Two cooperating ground robots for civilian disaster response. **Jaafar** (جعفر) carries
**Sfaroot** (سفروت), deploys it to explore where it cannot go, then recovers it. The research
question is whether sending semantic information instead of raw images saves bandwidth while
keeping maps useful.

**Status:** two virtual robots and the command center run on Windows. No physical robot exists yet.
See [PROJECT_STATUS.md](PROJECT_STATUS.md).

![Mission Control with two simulated robots](docs/screenshots/mission-control.png)

## Run it (Windows)

1. Install Python 3.12, then double-click `Setup-ATHAR.bat` once.
2. Double-click **ATHAR Command Center** on the desktop.
3. Stop it from System Diagnostics, or with `Stop-ATHAR.bat`.

Details: [SIMULATOR_AND_DASHBOARD](docs/SIMULATOR_AND_DASHBOARD.md). Planned full system:
[architecture diagram](docs/diagrams/athar_architecture.png).

## Documents

| Document | Read it for |
|---|---|
| [PROJECT_MASTER](docs/PROJECT_MASTER.md) | Scope, ownership, principles, references |
| [ARCHITECTURE](docs/ARCHITECTURE.md) | Layers, links, lifecycle, constraints |
| [SIMULATOR_AND_DASHBOARD](docs/SIMULATOR_AND_DASHBOARD.md) | How the running application works |
| [WAYPOINT_MISSIONS](docs/WAYPOINT_MISSIONS.md) | Ordered multi-waypoint missions |
| [NETWORK_MONITORING](docs/NETWORK_MONITORING.md) | Link probes, round-trip statistics, fault testing, measurements |
| [MQTT](docs/MQTT.md) | ATHAR's own Mosquitto broker, one client per identity, Communication Lab, robot coordination |
| [INTERFACES](docs/INTERFACES.md) | Contracts between robots, AI, mapping and server |
| [DECISIONS](docs/DECISIONS.md) | What is decided and what is open |
| [REQUIREMENTS](docs/REQUIREMENTS.md), [TEST_PLAN](docs/TEST_PLAN.md) | What must be true and how it is checked |
| [MVP](docs/MVP.md), [BACKLOG](docs/BACKLOG.md), [TASKS](TASKS.md) | What is being built and in what order |
| [GIT_WORKFLOW](docs/GIT_WORKFLOW.md) | Branches, commits, reviews, what never goes in Git |
| [HARDWARE_STATUS](docs/HARDWARE_STATUS.md), [COMPETITION_PLAN](docs/COMPETITION_PLAN.md) | Physical build and event |

## Repository

| Folder | Content | First used |
|---|---|---|
| `docs/` | Documentation and draw.io diagrams | P0 |
| `communication/` | Message schemas, transport, sync, adaptive policy | P0 |
| `tests/` | Automated tests | P0 |
| `simulation/` | Integration simulator, later Gazebo worlds | P1 |
| `infrastructure/` | Broker configuration; other tooling only if approved | P2 |
| `backend/`, `dashboard/` | Ingest service, operator interface | P3, MVP |
| `firmware/`, `hardware/` | ESP32 code; CAD, electrical, calculations | P5, P6 |
| `robotics/`, `mapping/` | Robot agents and ROS 2; SLAM and map fusion | P4, P10 |
| `ai_interfaces/` | Adapters and synthetic fixtures for AI-team output | P11 |
| `monitoring/`, `experiments/`, `scripts/` | Metrics, research runs, helpers | As needed |

## Run the checks

Python 3.12, PowerShell, from this folder:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest
```
