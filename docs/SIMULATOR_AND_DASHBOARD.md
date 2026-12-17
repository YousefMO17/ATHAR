# ATHAR — Simulator and Command Center (ATH-101)

Status: **Simulation verified** on Windows. Both robots are virtual. Nothing here is evidence about
physical hardware, batteries, motors or networks.

## 1. Use it on Windows

| Step | Action |
|---|---|
| Once | Double-click `Setup-ATHAR.bat`. Needs Python 3.12 and Internet. No administrator rights |
| Start | Double-click **ATHAR Command Center** on the desktop, or `Start-ATHAR.bat` |
| Stop | System Diagnostics, **Shut down ATHAR**, or `Stop-ATHAR.bat` |

Setup installs only inside the project folder. If Node.js is missing it adds a private copy to
`.venv` to build the dashboard. After setup no Internet is needed. Starting twice opens the running
instance again. Closing the browser tab does not stop ATHAR. Logs are in `data/logs/`.

After a code update or a dashboard rebuild, the instance that is already running is still the old
code. `/api/health` reports `code.running` (the fingerprint of the Python code and the built
dashboard when ATHAR started) and `code.on_disk` (now). If they differ, or the instance is too old
to report them, the launcher and a dashboard banner say to run `Stop-ATHAR.bat` and then
`Start-ATHAR.bat`. Nothing restarts by itself, because a restart would end the running experiment.
A page that fails to draw shows its error in place of the page, and the rest of the command center,
STOP ALL included, keeps working.

ATHAR starts in the **Operational Rescue** profile (D-36, proposed): Sfaroot is locked in Jaafar's
bay and powered off, which is a normal state, not a fault. Sfaroot is woken, deployed, recalled and
shut down from **Scout Operations**, always through Jaafar ([SORTIE_LIFECYCLE](SORTIE_LIFECYCLE.md)).
To use both robots independently, as in all earlier tasks, load the `stationary` scenario (or any
non-rescue scenario) in the Simulation Lab: that is the **Engineering Lab** profile. The start-up
scenario is the `start_scenario` setting in `data/settings.json`.

## 2. Architecture

```mermaid
flowchart LR
  UI["Dashboard<br/>React, in the browser"] <-->|"HTTP, WebSocket<br/>127.0.0.1 only"| Core
  subgraph Core["ATHAR Core process"]
    API["app.py"] --> Engine["core.py<br/>clock, commands, state"]
    Engine --> Reg["registry.py"]
    Engine --> Rec["recorder.py"]
    Engine --> Sup["supervisor.py"]
  end
  Engine <-->|"GS client"| B["ATHAR Mosquitto<br/>127.0.0.1:1884<br/>(or local IPC)"]
  B <-->|"R01 client"| J
  B <-->|"R02 client"| S
  Sup <-.->|"Control pipe<br/>simulator only"| J
  Sup <-.->|"Control pipe"| S
  subgraph J["Jaafar process, R01"]
    A1["RobotAgent"] --> H1["SimulatedHardware"]
  end
  subgraph S["Sfaroot process, R02"]
    A2["RobotAgent"] --> H2["SimulatedHardware"]
  end
```

Editable version: [diagrams/athar_simulator.drawio](diagrams/athar_simulator.drawio) (drawn before ATH-201; the MQTT flows are in the `athar_mqtt_*` diagrams).

| File | Responsibility |
|---|---|
| `communication/contracts.py` | Build and validate messages, routing keys |
| `communication/transport.py` | `Transport` interface: start, stop, publish, receive, status |
| `communication/ipc.py` | Local IPC adapter with bounded queues |
| `communication/mqtt.py` | MQTT 5 adapter: one client per identity, QoS, expiry, last will, reconnect ([MQTT](MQTT.md)) |
| `backend/broker.py` | ATHAR's own Mosquitto process: configuration, hashed passwords, ACL, start and stop |
| `backend/network.py` | Core's GS client and one endpoint per robot, sorted by sender |
| `communication/faults.py` | Application-level fault injection inside one MQTT client ([NETWORK_MONITORING](NETWORK_MONITORING.md)) |
| `robotics/hardware.py` | `RobotHardware` interface |
| `robotics/motion.py` | Go To controller |
| `robotics/mission.py` | Waypoint mission queue and states ([WAYPOINT_MISSIONS](WAYPOINT_MISSIONS.md)) |
| `robotics/agent.py` | `RobotAgent`: command safety, lifecycle, telemetry. Same code for both robots |
| `simulation/hardware.py` | `SimulatedHardware`: kinematics, battery, sensor faults |
| `simulation/config.py`, `scenarios.py` | Validated configuration, eleven built-in scenarios |
| `simulation/robot_process.py` | One virtual robot process |
| `backend/core.py` | The single authority over time, commands and live state |
| `backend/supervisor.py`, `registry.py`, `recorder.py`, `settings.py` | Processes, state cache, recordings, configuration |
| `backend/app.py`, `__main__.py` | HTTP and WebSocket interface, entry point |
| `dashboard/src/` | Dashboard. `store.ts` holds live data, `pages/` one file per page |
| `scripts/athar_launcher.py` | Start, stop, desktop shortcut |

Rules that keep it honest:
- The dashboard never computes robot motion. Every position shown came from a robot process.
- Core never edits a robot position. It sends commands, or control requests that a real robot will
  not have.
- A command status comes from the robot's acknowledgement. A refusal by Core is marked as such.
- Process health, robot power, data freshness and operational state are four separate fields.

## 3. Which interfaces are local and which cross devices

| Interface | Kind | Survives the move to hardware |
|---|---|---|
| `athar-message-v1` messages and routing keys | **Cross-device contract** | Yes, unchanged |
| `athar-sim-v1` messages (`sim.command`, `sim.command.ack`, `sim.status`) | Simulator extension | Needs O-15 before a physical robot can be driven |
| `Transport`, `RobotHardware` | Local Python interfaces | Yes, with new adapters |
| Control pipe (reset, step, power, sensor faults) | Simulator test control | No |
| HTTP and WebSocket API | Dashboard to Core | Yes |

## 4. Message flow

1. A button calls `POST /api/commands`. Core builds a message with a command ID, the robot's
   current session, the next sequence number and a 2 s validity, validates it and publishes it.
2. The robot applies the checks in [INTERFACES](INTERFACES.md#3-command-safety) and acknowledges:
   accepted or rejected, executing, then completed, cancelled or failed.
3. Robot messages are validated again when they reach Core. A wrong schema, sender or routing key
   is rejected, counted and shown. Messages of a finished session are dropped and counted.
4. Core pushes state and new telemetry to the dashboard ten times per second.

Manual movement carries a **lease**. Holding a button renews it every 0.25 s. If the browser
closes or freezes, the lease ends and the robot stops by itself.

## 5. Simulation clock

Time is a tick counter: `time = tick × dt` (default 0.05 s). Core sends the same number of ticks to
both processes and waits for both. A step also says how many commands were sent before it, and the
robot processes those first. Order therefore never depends on operating-system timing.

Same configuration, seed and no operator actions give the same **fingerprint**, a hash of every
tick of the true state, shown under Finished runs. The Deterministic replay scenario demonstrates
this. Wall-clock timestamps, message IDs and heartbeats differ between runs and are not included.

Heartbeats use wall-clock time, so a paused simulation is not mistaken for a dead robot.

## 6. Motion

Frame: x forward at heading 0, y left, heading counter-clockwise, radians inside and degrees on
screen (ROS REP-103).

```
x' = x + v·dt·cos(θ + ω·dt/2)     y' = y + v·dt·sin(θ + ω·dt/2)     θ' = θ + ω·dt
```

Go To turns in place until within 0.35 rad of the target direction, then uses
`ω = clamp(2.5·error)` and `v = min(target speed, max(0.05, 1.5·remaining))`. It finishes within
0.05 m. This is **free-space kinematics**: no obstacles, path planning, SLAM, wheel slip, inertia
or collision between the robots. Motion that would leave the operating area is stopped and
reported.

Battery drain is linear in time, distance and rotation. Its numbers and the voltage range are
placeholders in `simulation/config.py`, not endurance estimates.

Sensor faults change what the sensor *reports*. Because the controller trusts its sensors, a
position error makes Go To finish in the wrong true place, as it would on a real robot.

## 7. Recording

`data/recordings/<UTC time>_<experiment>/` holds `metadata.json` (configuration, summary) and
`telemetry.jsonl`, `events.jsonl`, `messages.jsonl`. CSV is produced on request. Recording only
listens; live state never reads these files. It ends with its experiment or at the size limit
(default 200 MB). In memory Core keeps 6000 samples per robot, 2000 messages and 500 events.

## 8. Operating modes and hardware path

| Stage | Jaafar | Sfaroot | Needs |
|---|---|---|---|
| 1, now | Virtual | Virtual | — |
| 2 | Virtual | Physical ESP32 | MQTT, O-03, O-15, firmware, authentication, safety review |
| 3 | Physical | Physical | Stage 2, Raspberry Pi adapter, tested physical E-stop |

Hybrid and Hardware modes are refused by the API, not only hidden in the dashboard. There is no
automatic switch, and one identity can have one active source.

| Virtual component | Becomes | Runs on |
|---|---|---|
| `RobotAgent` for R01 | Same class | Jaafar Raspberry Pi |
| `SimulatedHardware` for R01 | Adapter that talks to the motor ESP32 | Jaafar Raspberry Pi |
| `RobotAgent` and hardware for R02 | Firmware following the same messages, or the same class on a Linux board (O-03) | Sfaroot |
| `QueueTransport` | MQTT adapter | Every device |
| Broker, mission manager (future) | — | Jaafar Raspberry Pi |
| Core, dashboard, recordings | Unchanged | **Ground station laptop** |
| Control pipe, scenarios, clock | Not used for physical robots | Ground station, simulation only |

### Adding MQTT (next networking task)
1. Write an MQTT class with the five `Transport` operations. Routing keys already match the topics.
2. Choose the adapter where `supervisor.py` calls `queue_pair`, from central configuration.
3. Physical robots are not started by the supervisor, so Core needs presence from connection and
   heartbeat instead of process state.
4. Use the transport's own name in `core.py` (`IPC_NAME`) so the inspector labels it correctly.

Not free of change: the step protocol counts IPC messages, so virtual robots keep IPC or need an
equivalent barrier over MQTT. The dashboard and the motion code do not change.

## 9. Tests and development

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest              # everything; e2e needs Chrome and a built dashboard
.venv\Scripts\python -m pytest -m "not e2e" # without a browser
.venv\Scripts\python -m backend             # Core in the foreground
```

In `dashboard/`: `npm ci`, `npm run dev`, `npm test`, `npm run build`. If Node.js is the private
copy, put `.venv\Scripts` first on `PATH`. `ATHAR_PORT` and `ATHAR_DATA_DIR` change the port
(default 8765) and data folder.

## 10. Security

Core listens on 127.0.0.1 only and refuses requests whose Host or Origin is another site. There is
no login, because only this computer can reach it; exposing it to a network needs authentication
first. The dashboard can restart only the two robot processes and stop ATHAR itself.
STOP and STOP ALL are software commands for virtual robots, **not an emergency stop**.

## 11. Known limitations

- Motion is ideal; see section 6. Robots can overlap.
- Over local IPC, Sfaroot and Jaafar talk only to Core. Over MQTT they also talk to each other
  ([MQTT](MQTT.md) section 8).
- The operational state is `READY` while driving. Sortie states belong to the lifecycle task.
- `DISABLE_MOTORS` works; other v1 goal commands are refused as not implemented.
- Robots do not run on their own if Core stops: each process exits with it. This is correct for a
  simulator only.
- Restarting one robot process mid-run returns it to its initial conditions, so that run is no
  longer comparable with others.
- The launcher was tested on Windows. It also runs on Linux in CI, without a desktop shortcut.
- If the project folder moves, run `Setup-ATHAR.bat` again.

## 12. The shared map

`dashboard/src/components/MissionMap.tsx` is the one map of the dashboard. Overview (compact),
Mission Control and the Communication Lab all use it. It draws what robots report and what the
operator plans. It never moves a robot.

| Control | What it does |
|---|---|
| Drag, mouse wheel, + and − | Pan and zoom; the point under the cursor stays put. On the compact Overview map, Ctrl + wheel zooms |
| Free, Follow Jaafar, Follow Sfaroot | Keep one robot centred; dragging returns to Free |
| Fit all, Fit mission, Reset view | Show every robot, target and waypoint; the selected robot's mission or plan; the whole operating area |
| Layers | Switch robots, headings, labels, travelled paths, planned routes, waypoints, targets, area, grid and link state. Saved in the browser. SLAM, LiDAR, obstacles, explored area, frontiers, victim evidence, semantic labels and radio coverage are listed but disabled: no real data exists yet |
| Fullscreen (⛶) | The map alone; Exit returns |
| Scale bar, +x/+y arrows, cursor read-out | Metric scale for the current zoom, axis directions, and the world point under the cursor |

The map declares a frame (`MapFrame`: `frame_id`, `source`, origin, resolution). Today it is always
`sim_world`, `simulated`, and the badge says SIMULATED. A later ROS 2 source would fill the same
fields from `/map` and `/tf` and add occupancy and sensor layers. That is not implemented (D-35).

Planned routes are dashed and drawn from the robot's position through the remaining waypoints.
Travelled paths are solid lines from reported poses. Waypoints are numbered in execution order:

- active: filled, with a halo;
- reached: green tick;
- skipped or cancelled: dashed;
- failed: red.

A dot by each robot shows its MQTT client: green connected, red lost, grey off or unknown.

### Map-based assignment (Communication Lab)

1. Map-based is the default mode. Each click inside the operating area becomes the next waypoint:
   - the dashboard converts the screen point to metres with the map's own transform;
   - it checks the point with the same rule the robot uses;
   - it gives the waypoint the next free ID (`S1`, `S2`, …).
2. Clicks outside the area are refused with a message.
3. The list beside the map can reorder (↑ ↓), remove (✕) or edit X/Y. The map numbers follow the
   list.
4. The estimate under the list is the straight-line length from Sfaroot through every point. It
   ignores obstacles and turning.
5. **Assign** sends the list to Core, which asks Jaafar's process. Jaafar's own client publishes
   `MISSION_START` to Sfaroot through the broker. Sfaroot accepts or refuses it and runs it with its
   own mission engine. The dashboard never commands Sfaroot directly for an assignment.
6. **Manual waypoints** keeps the original text box, one "x, y" per line. Both modes edit the same
   waypoint list, and switching modes sends nothing.
7. The status box and **Mission history** come from Sfaroot's acknowledgement and mission reports,
   and from Jaafar's `SCOUT_*` events:
   - assignment and mission IDs;
   - ACK;
   - active, reached and remaining waypoints;
   - times;
   - reason.

## 13. Screens

Real captures from the end-to-end test.

![Overview](screenshots/overview.png)
![Mission Control](screenshots/mission-control.png)
![Simulation Lab](screenshots/simulation-lab.png)
![Telemetry](screenshots/telemetry.png)
![Message Inspector](screenshots/message-inspector.png)
![Operating modes](screenshots/operating-modes.png)
![System Diagnostics](screenshots/system-diagnostics.png)
