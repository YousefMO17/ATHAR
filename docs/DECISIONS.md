# ATHAR — Architecture Decisions Register

`D-` = decision with a chosen direction. `O-` = open decision. A `Proposed` decision becomes
`Accepted` only when the owner approves it. Never delete entries; mark them `Superseded by D-xx`.

## Decisions

| ID | Decision | Why | Status |
|---|---|---|---|
| D-01 | One repository for the whole system | Contracts, simulator and robots change together | Set by brief §32 |
| D-02 | Two separate links; robot-to-robot works without Internet | Disaster sites have no guaranteed uplink | Set by brief §16 |
| D-03 | Cloud never in control or safety loops | Latency and outage | Set by brief §25 |
| D-04 | Integration simulator before physics simulator | Integration bugs are cheaper to find first | Set by brief §13 |
| D-05 | MQTT 5 for small messages, HTTP with resumable checksummed transfer for files | MQTT has message expiry and session control; HTTP is simple to debug and resume. gRPC adds tooling without a demonstrated need | Accepted (owner, 2026-12-14) |
| D-06 | JSON Schema is the single source of truth for messages; JSON on the wire at first | Readable, language-neutral, testable. Move pose to a binary encoding only if measured overhead matters | Accepted (owner, 2026-12-14) |
| D-07 | Commands need a live session ID, a TTL and a sequence number, and an application ACK | Prevents replay after reconnect even when clocks are wrong | Accepted (owner, 2026-12-14) |
| D-08 | Python 3.12 for simulator, agents and backend | Installed on Windows and in Ubuntu 24.04; also the Jazzy Python | Accepted (owner, 2026-12-14) |
| D-09 | SQLite on robots and for the local backend; PostgreSQL only when concurrent server use needs it | No server to run on the edge | Accepted (owner, 2026-12-14) |
| D-10 | ROS 2 Jazzy, Ubuntu 24.04, Gazebo Harmonic | WSL already has 24.04; this is the documented pairing | Accepted (owner, 2026-12-14) |
| D-11 | Each robot runs its own ROS 2 graph; inter-robot traffic uses our contracts, not DDS over Wi-Fi | DDS discovery over lossy Wi-Fi is fragile and would bypass our byte accounting and policies | Accepted (owner, 2026-12-14) |
| D-12 | Jaafar is mission clock master | No NTP without Internet | Accepted (owner, 2026-12-14) |
| D-13 | Mosquitto as broker | Small, ARM64-friendly, supports MQTT 5, ACLs and bridging | Accepted (owner, 2026-12-14) |
| D-14 | Link loss is a flag with per-state behaviour, not a state | Avoids losing the underlying lifecycle state | Accepted (owner, 2026-12-14) |
| D-15 | Development services in Docker Compose; firmware and hardware-facing ROS 2 native | Reproducible services without fighting device access | Accepted (owner, 2026-12-14) |
| D-16 | Native Windows and PowerShell by default, WSL2 only when Linux is needed; task branches and owner-approved merges, see [GIT_WORKFLOW.md](GIT_WORKFLOW.md) | Owner policy, 2026-12-14 | Accepted (owner) |

## Open decisions

"Decide by" is the sprint day in [SPRINT_PLAN.md](SPRINT_PLAN.md).

### O-01 Global mapping location — **unresolved**
Options: (a) on Jaafar, (b) ground station, (c) AWS, (d) hybrid.
**Recommendation:** hybrid. A local 2D navigation map on each robot, global 3D semantic fusion on
the ground-station laptop. AWS stays a later experiment.
**Why:** navigation must survive link loss; the laptop has a GPU and costs nothing to run.
**Needs:** Pi 5 benchmark and Link 2 throughput. **Decide by:** after the sprint, before P10.

### O-02 Final hardware selection — **unresolved**
Motors, drivers, batteries, chassis, camera, LiDAR. No purchases or specifications are recorded.
**Needs:** budget, target total mass, obstacle height, narrowest passage, mission duration.
**Recommendation:** freeze these five inputs first, then size motors and battery from them.
**Decide by:** Day 5 for inputs, Day 10 for the first order. This is the schedule's critical path.

### O-03 Sfaroot processor — **unresolved**
| Option | Gives | Does not give |
|---|---|---|
| ESP32 only | Motor control, telemetry, operator-driven or simple reactive motion | Visual localisation, mapping, Nav2 |
| ESP32 + small Linux board | Camera pipeline, local storage, Nav2 | Costs mass, power and money |

**Recommendation:** ESP32 plus a Linux companion, because the brief requires independent
navigation and durable storage. Choose the board after measuring the software's RAM and CPU use.
ESP32-only remains the fallback for a reduced first prototype. **Decide by:** Day 10.

### O-04 Docking and lifting mechanism — **unresolved**
Candidates: lead-screw lift, guided platform, forklift-style, parallel linkage.
**Initial preference, not a selection:** guided platform driven by a lead screw. A suitable
low-lead screw can hold position unpowered, which helps I-5, but a separate mechanical lock is
still required. **Needs:** Sfaroot mass and envelope (O-02). **Decide by:** Day 24 trade study.

### O-05 AI integration dependencies — **blocked on the AI team**
Needed: a sample output set with the source images, label map, output resolution, export format
(ONNX or other), preprocessing, class taxonomy for disaster scenes, and where inference runs.
**Interim:** adapter with clearly labelled synthetic fixtures. **Decide by:** Day 18.

### O-06 Competition requirements — **blocked on the team**
The competition is not named in the brief, so nothing could be verified.
**Needs:** name, rulebook, registration deadline, size, weight, wireless and safety rules.
**Decide by:** Day 3, because rules can invalidate hardware choices.

### O-07 Jaafar depth and LiDAR set
RGB-D alone or RGB-D plus 2D LiDAR. **Recommendation:** both, if budget allows; they fail
differently in darkness, dust and on reflective surfaces. **Decide by:** Day 10.

### O-08 Link 2 bearer
Second Wi-Fi adapter, Ethernet tether or cellular. **Recommendation:** second Wi-Fi adapter for
development. **Decide by:** Day 10.

### O-09 Jaafar low-level controller split
One ESP32 cannot comfortably serve six motors plus the lift (constraints C-1, C-2).
Options: (a) two ESP32s, drive and lift; (b) one ESP32 with I/O expander; (c) paired motors per
side with fewer encoders. **Recommendation:** (a), which also isolates lift faults from driving.
**Decide by:** Day 10, with motor drivers.

### O-10 Pi-to-ESP32 interface
UART, or USB serial. **Recommendation:** USB serial for development, same framed protocol on UART
later. **Decide by:** Day 22.

### O-11 Optional radios
LoRa and UWB: **Deferred**. Wi-Fi first. Any later use needs a check of Egyptian frequency rules.

### O-12 Backend and dashboard ownership
The brief refers to responsible team members but does not name them. **Decide by:** Day 3.

### O-13 Sfaroot emergency stop
The brief requires an independent physical E-stop on Jaafar only. Sfaroot moves by itself, so it
also needs a way to cut motor power on site. **Recommendation:** a small physical cut-off on the
motor rail, plus the ESP32 watchdog. **Decide by:** Day 10, with the power design.
