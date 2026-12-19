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
| D-15 | Development services in Docker Compose; firmware and hardware-facing ROS 2 native | Reproducible services without fighting device access | Docker part superseded by D-19; native firmware and hardware-facing ROS 2 stays Accepted |
| D-16 | Native Windows and PowerShell by default, WSL2 only when Linux is needed; task branches and owner-approved merges, see [GIT_WORKFLOW.md](GIT_WORKFLOW.md) | Owner policy, 2026-12-14 | Accepted (owner) |
| D-17 | Task-based prioritised backlog replaces the 30-day sprint and all day-based deadlines | Work follows dependencies and acceptance; competition and graduation are external milestones | Accepted (owner, 2026-12-14) |
| D-18 | Software first: simulation, robot-to-robot communication, commands, data exchange, offline recovery, synchronisation | Hardware is not ready and its date is unknown | Accepted (owner, 2026-12-14) |
| D-19 | Docker, AWS, Terraform, advanced monitoring and similar tools need an approved requirement first | Avoid unjustified complexity | Accepted (owner, 2026-12-14) |
| D-20 | The owner approves and assigns every task; Claude Code implements, tests, documents, then stops | The owner must understand each engineering decision | Accepted (owner, 2026-12-14) |
| D-21 | Dashboard-driven development: one command center that every later subsystem extends | The owner works through the dashboard, and it becomes the graduation application | Accepted (owner, ATH-101) |
| D-22 | FastAPI backend and React, TypeScript, Vite dashboard served from the same local address; uPlot for charts, SVG for the map | Named in the ATH-101 assignment; works offline after setup | Accepted (owner, ATH-101) |
| D-23 | Each virtual robot is its own process; local IPC behind a `Transport` interface until MQTT | Real process separation without choosing a broker yet | Accepted (owner, ATH-101) |
| D-24 | Robot processes advance in lockstep on a tick counter owned by Core | Repeatable experiments | Implementation choice in ATH-101, reversible |
| D-25 | Node.js for building comes from PATH, or from a pip package inside `.venv` | No system-wide installation or administrator rights | Implementation choice in ATH-101, reversible |
| D-26 | Waypoint missions are executed and stored by the robot; the dashboard only plans and shows them | Robot autonomy, no browser loop in the control path, same split as a later Nav2 goal | Owner assignment ATH-105 |
| D-27 | STOP pauses a mission instead of cancelling it; manual driving and a second controller are refused while it runs; replacing needs an explicit flag | One controller at a time, nothing restarts by itself, nothing is lost by a STOP | Accepted (owner, 2026-12-18) for the current software and simulation architecture |
| D-28 | Simulator extension raised to `sim-1.1` (additive) for mission messages; v1.0 untouched | Section 10 of INTERFACES: an addition is a minor version | Implementation choice in ATH-105, reversible |
| D-29 | Native Mosquitto on Windows (resolves O-14). ATHAR runs its own instance on 127.0.0.1:1884 with a password per client, an ACL per identity, no persistence, and never touches the Windows service on 1883. One MQTT 5 client per identity; clean start, session expiry 0, commands never retained, QoS 1 except latest-only telemetry; no buffering while offline | Owner's choice and authorisation; robots must not depend on Core to talk to each other; nothing old can be replayed | Owner decision (O-14) and assignment ATH-201; details are implementation choices, reversible |
| D-30 | When a robot loses the broker, manual movement and Go To stop and a running mission is paused; nothing resumes when the link returns | Same rule as D-27: one controller, nothing restarts by itself. A scout that keeps exploring offline is a later per-state choice (D-14) | Accepted (owner, 2026-12-18) for the current software and simulation architecture |
| D-31 | Over MQTT, R01 may send R02 only `STOP` and mission commands; manual driving of R02 stays with the ground station | Jaafar is mission authority (D-12) but needs no joystick over a lossy link | Accepted (owner, 2026-12-18) for the current software and simulation architecture. Consistent with the approved sortie lifecycle: over MQTT R01 may send R02 `STOP`, the mission commands and the scout lifecycle commands `SCOUT_DEPLOY`, `SCOUT_RETURN`, `SCOUT_SHUTDOWN` (ATH-401, `robotics/agent.py` `PEER_COMMANDS`, enforced by Sfaroot and by the broker ACL); never manual driving |
| D-32 | Simulator extension raised to `sim-1.2` (additive): presence and Communication Lab messages | INTERFACES section 10 | Implementation choice in ATH-201, reversible |
| D-33 | Network faults are injected inside each robot's own MQTT client (delay, jitter, drop per direction, cut link), seeded, cleared by every new experiment; never in the operating system or another host | Repeatable, safe on the owner's PC, needs no administrator rights; the broker and other clients still react for real. A Linux network emulator would be a separate, approved task | Implementation choice in ATH-103, reversible |
| D-34 | Over MQTT, Core does not wait for a robot's reported sent count after a control request; it reads what has arrived and the network pump delivers the rest. Local IPC keeps the wait | A count over a lossy link can never be reached once a message is lost; waiting stalled the engine and dropped Lab results (owner acceptance report, MQTT section 14) | Implementation choice in the acceptance fix, reversible |
| D-35 | One shared map component with a declared map frame (`frame_id`, origin, resolution, source) and layer switches; SLAM, LiDAR, obstacle, coverage and evidence layers are listed but stay unavailable until real data exists | Prepares ROS 2 `/map` and `/tf` without inventing sensor data | Implementation choice in the acceptance fix, reversible |
| D-36 | Two profiles. Engineering Lab: both robots independent, powered and driven directly (all earlier work). Operational Rescue: Sfaroot starts locked in Jaafar's bay and powered off, and every sortie goes through Jaafar. Rescue is the start-up default (`start_scenario` preference, `rescue_docked`) | The milestone spec asks for both; the rescue workflow is the product, the lab stays for experiments | Accepted (owner, 2026-12-18) for the current software and simulation architecture |
| D-37 | Jaafar publishes the accepted v1 `state.sortie` unchanged, with the ARCHITECTURE 4.1 state names; simulator detail (stage, dock contacts, blocked reasons) goes in the new `sim.sortie`. Commands `SCOUT_DEPLOY`, `SCOUT_RETURN`, `SCOUT_SHUTDOWN` (R01 to R02 only) are simulator commands. Extension raised to `sim-1.3` | v1 must not change without approval; INTERFACES section 10 | Implementation choice in ATH-401, reversible |
| D-38 | In simulation, ATHAR Core plays the physical dock between the two robot processes (`simulation/dock.py`): wake contact, lock, bay sensor, `PWR_HOLD`, `BOOT_OK`, `HALT_OK`, and carrying a locked scout. It sends no message for a robot | The robots are separate processes; on hardware these are wires, not network traffic | Implementation choice in ATH-401, reversible |
| D-39 | Jaafar holds its position (refuses MOVE, GO_TO, mission start or resume) from wake-up until the sortie closes; its bay is the rendezvous point, and the return goes to Jaafar's bay pose at the time of the recall | Simplest safe rendezvous with no map; avoids returning to stale deployment coordinates | **Not accepted** (owner, 2026-12-18): superseded by the cooperative exploration architecture, D-61 |
| D-40 | Link loss while Sfaroot explores keeps D-30 (pause, nothing resumes) rather than ARCHITECTURE 4.2 "continue then return" | D-30 was approved; autonomous return without communication is not shown to be safe | Accepted (owner, 2026-12-18) as the current conservative simulation link-loss policy; autonomous recovery and return to be re-evaluated during hardware integration |
| D-41 | A powered-off virtual robot has no MQTT connection: its client is closed and re-opened on power-on, so the broker publishes its offline presence. A wake-up never depends on a message to a powered-off scout | Honest model of a powered-off ESP32 or Raspberry Pi | Implementation choice in ATH-401, reversible |
| D-42 | `BOOT_OK` dock contact from Sfaroot (not in ARCHITECTURE 5) and a PREPARING timeout that shuts the scout down in order instead of `SORTIE_ABORTED` | Jaafar needs to tell "powered but hung" from "booted, no network"; an unused awake scout should not stay powered | Accepted (owner, 2026-12-18) for simulation, on condition that an orderly shutdown happens only when the scout is in a safely recoverable state (in the bay, confirmed by the bay sensor, lock engaged: enforced in `SortieManager._shutdown` since ATH-406, otherwise `SCOUT_SHUTDOWN_REFUSED` and MECH_FAULT); timeout and failure events are kept. Physical dock contacts and electrical specifications remain **unverified** |
| D-43 | Durable data in SQLite (standard library) per robot: Sfaroot's events stay in its outbox until Jaafar's `sim.store.ack` says they are committed to Jaafar's inbox; resent with the same `msg_id` and `replayed: true`, backoff 3 s doubling to 30 s with ±20 % jitter, at most 5 per tick; classes `critical` (never discarded, refused when full) and `event` (oldest discarded); only R01 may publish the confirmation | CR-05, CR-06, CR-07, CR-09, CR-11; a PUBACK is not proof of storage; no new dependency | Implementation choice in ATH-301, reversible |
| D-44 | Order of the cooperative exploration phase (owner, 2026-12-18): ATH-301 and ATH-303 first, then ATH-501 environment and navigation, ATH-502 cooperative exploration and rendezvous, ATH-601 perception and classifier, ATH-602 semantic communication, ATH-603 adaptive bandwidth, ATH-402 dashboard and evaluation; pull requests stacked on pull request 9 | The phase depends on buffering and sync, which did not exist | Owner left the order to the recommendation ("do what is right") and approved stacking, 2026-12-18 |
| D-45 | A small simulation-perception classifier (ATH-601) is ATHAR's own and separate from the AI team's SCTNet-S, which stays untouched behind `ai_interfaces/`; numpy, scikit-learn and Pillow approved as dependencies, added only by the task that first uses them | CLAUDE.md gives the AI model to the AI team | Accepted (owner, 2026-12-18) |
| D-46 | Final-sync file bytes travel over MQTT in 16 KiB chunks (`sim.sync.request`, `sim.sync.chunk`) as an interim; the manifest and status are the v1 types; a file counts only after size and SHA-256 match and it is written atomically on Jaafar; Sfaroot halts only after every required file is verified and never deletes its files | ATH-302 (HTTP transfer) is deferred; sortie files are small JSON and CSV | Accepted (owner, 2026-12-18) as an interim MQTT-based file synchronisation: verified integrity (size and SHA-256), atomic writes, durable data and explicit failure handling are kept. Large-file transfer to be re-evaluated during hardware integration |
| D-47 | ATHAR Core keeps a persistent history (`history.sqlite`: missions, sorties, experiments) and a ground-station inbox (`gs_inbox.sqlite`) that confirms Jaafar's durable messages; nothing is deleted automatically | ATH-303 "persistent mission history"; Jaafar's events need a confirming receiver | Implementation choice in ATH-303, reversible |
| D-48 | Environments use the `athar-map-1` format: metres, every dimension tagged measured, estimated, assumed or unknown, never rescaled (only translated to centre). Ground truth (walls for collision, people and hazards) lives in `simulation/world.py`; robot code never imports it (static test). Each robot plans with its own footprint on its own map: the imported plan in KNOWN MAP, an all-unknown map in UNKNOWN ENVIRONMENT; unknown is never free | Spec "Updated Operational Requirements" sections 1, 19-23 and the metric-geometry addition | Implementation choice in ATH-501, reversible |
| D-49 | Robot footprints are **assumed** disc radii, Jaafar 0.30 m and Sfaroot 0.12 m, plus a 0.05 m safety margin, as config values until the chassis are measured. A narrow passage is space free for Sfaroot's inflation and not for Jaafar's | Hardware dimensions TBD (`docs/HARDWARE_STATUS.md`) | Accepted (owner, 2026-12-18) as a **provisional simulation assumption only**, not a hardware specification |
| D-50 | Simulated exploration uses **known poses** (no localisation error, no SLAM) and a simulated 360° range sensor: the simulator casts rays on the ground truth and gives the robot only (bearing, range, hit). Assumed values: Jaafar 720 rays to 5 m, Sfaroot 720 rays to 3.5 m, one scan every 0.5 s. A robot marks free only along rays and occupied only at hits; unknown is never free | Spec sections 19-23; no LiDAR is chosen (`docs/HARDWARE_STATUS.md`) | Accepted (owner, 2026-12-18) as a **provisional simulation assumption only**, not a hardware specification |
| D-51 | Replaces D-39 for **autonomous** sorties only: Jaafar holds its position while Sfaroot wakes, deploys and docks (interlock I-2 by measured motion), and may drive while Sfaroot is COOPERATING. Recovery starts only once Jaafar has stopped at the rendezvous and Sfaroot has finished its region; either may arrive first. Manual sorties kept D-39 until ATH-406; since then D-61 applies to every sortie | Owner request recorded under D-39; spec section 5 | Implementation choice in ATH-502, reversible |
| D-52 | Jaafar decides to deploy Sfaroot from its own map only: a frontier that Sfaroot's footprint can reach and Jaafar cannot observe (no viewpoint for Jaafar's footprint, or Jaafar went to its viewpoint and the frontier stayed). While exploring, only frontiers Jaafar already tried count; at the end of its own exploration any such region counts. Never a timer. Rendezvous v1 is Jaafar's pose at the decision (reachable by both, hatch exit checked); a new version is announced with its reason if Jaafar cannot return | Spec sections 4-6 | Implementation choice in ATH-502, reversible |
| D-53 | Robots share maps as `sim.map.update` patches (changed bounding box, int8 cells, zlib, base64) every 1 s; each robot sends only cells its own sensor saw, so per-robot and combined maps stay separable. A robot keeps its own value for a cell it saw itself. A new peer session gets a full patch | Spec sections 21-22 | Implementation choice in ATH-502, reversible |
| D-54 | Local guard: before each forward step a robot checks every grid cell its path crosses up to 0.15 m ahead (cell traversal) on its own map, using the same chamfer clearance as the simulator's contact rule (`mapping.grid.clearance` on a small window of the robot's own map; unseen cells block). It does not move where that clearance is below its footprint radius and no larger than where it stands. After a stop it first moves to the roomiest point within 0.15 m that it can reach without getting closer to anything, then plans again; if after a guard stop the robot makes no net progress (0.3 m from where it first stopped) for 20 s of simulated time, the target is reported blocked with a reason; small steps back and forth do not count as progress. Path vertices are followed within 0.08 m (no corner cutting). This is a software check on the robot's map, not a physical bumper or safety function | Wall contacts and one stall seen in testing (ATH-502, ATH-603 e2e); revised again 2026-12-19 after a property test found steps the guard allowed and the body refused, and a stall in the 0.45 m opening; and again 2026-12-19 after Sfaroot rocked at a tight viewpoint for over 1,000 s (floor 43314) because every small step reset the counter | Implementation choice, revised in ATH-402, ATH-407 and ATH-408, reversible (pending owner review) |
| D-55 | Simulated perception: a forward camera (assumed 90° field of view, 4 m, one frame per second) ray-casts walls and entities; each blob reaches the robot only as bearing, range, angular width and six synthetic appearance features drawn from overlapping per-class distributions (`simulation/appearance.py`). ATHAR's classifier (scikit-learn random forest, D-45) is trained and measured on that synthetic data with fixed seeds; below 0.55 confidence it answers `unknown`. The model is kept in the git-ignored `models/` folder. SCTNet stays behind `ai_interfaces/` and reports itself unavailable: the simulator renders no images and its environment is not installed | Spec sections 7-8; a 2D floor-plan simulator has no pixels | Accepted (owner, 2026-12-18) as a **provisional simulation assumption only**, not a hardware specification |
| D-56 | Semantic observations: each robot fuses its detections into tracks (0.6 m association, majority vote, `observed` after 3 detections with a 60% majority) and sends `sim.semantic` track updates as a durable class (`semantic`, 2,000 kept, oldest discarded). Core fuses both robots' tracks (same class within 0.75 m) and merges replayed ones. A robot can never send "victim": a person is a possible person until an operator confirms or rejects it in ATHAR Core | Spec sections 8-9; CR on durability | Implementation choice in ATH-602, reversible |
| D-57 | Adaptive communication: each robot sends through a token bucket in simulated time with strict P0-P4 queues (P0 commands and acks may borrow; P3-P4 only with the whole message in the bucket, P4 with a 25% reserve; live frames keep only the newest and expire after 2 s, never stored or replayed; telemetry superseded by newer). The dashboard's OFF/LOW/MEDIUM/HIGH/AUTO set the simulated capacity (assumed 6, 48 and 250 kB/s; AUTO cycles) and are network simulation controls. OFF keeps the earlier unshaped behaviour and sends no camera media | Spec section 10 and the edge-engine clarification | Implementation choice and **assumed values** in ATH-603, reversible |
| D-58 | The edge decision engine runs on each robot, is deterministic and is not told the profile: it steps media down at once on an obsolete frame, a frame wait over 1.5 s or telemetry wait over 2 s, and up one level after 15 s clean, doubling that wait (to 120 s) after an upgrade that fails within 30 s. Modes: HIGH 640x480 q75 1 Hz, MEDIUM 320x240 q60 0.5 Hz, LOW no live frames (one 160x120 snapshot of a new person or hazard track). Frames are images rendered from the 2D world, labelled as simulated | Spec section 10 clarification: deterministic policies first | Implementation choice in ATH-603, reversible |
| D-59 | Mission reports are built only from the saved exploration record and the end-of-run map image, so the same run always gives the same JSON, CSV and HTML (PDF bytes may differ in renderer metadata). Any run not COMPLETED gives a partial report that says why. PDF is rendered by Google Chrome through Playwright, which is a development dependency: without it the PDF endpoint answers 503 with the reason and the other formats still work; no runtime dependency is added | Spec section 15; Arabic RTL needs a real layout engine | Implementation choice in ATH-403, reversible |
| D-60 | The 3D view (Mode A) extrudes the rasterised wall cells (doors carved) as merged boxes and obstacles as prisms; every height keeps the map's basis and a missing one is drawn at an assumed 2.6 m (walls) or 0.8 m (obstacles), labelled. Mode B (measured 3D) is an interface only and answers that no source exists. No 3D library was added: the GLB writer follows the glTF 2.0 specification and the viewer is a small WebGL component, because three.js was not an approved dependency | Spec section 16; CLAUDE.md on new dependencies | Implementation choice in ATH-404, reversible (three.js can replace the viewer if the owner approves it) |
| D-61 | Cooperative exploration architecture (owner ruling 2026-12-18, replaces D-39 for every sortie): Jaafar and Sfaroot explore independently and concurrently, then return to an agreed rendezvous point. Jaafar is stationary during deployment and during the final return and docking, not during the whole sortie. In a manual sortie a recall (operator or automatic) starts only once Jaafar is stationary, because Sfaroot returns to Jaafar's bay where it stands; an automatic recall waits (`SCOUT_RECALL_WAITING`) | Owner decision; D-39 not accepted | Accepted (owner, 2026-12-18); the recall-while-moving rule is an implementation choice in ATH-406, reversible |
| D-62 | Perception deployment (owner clarification 2026-12-18): the AI team's final model runs on the Raspberry Pi hardware, not on the ground-station laptop. ATHAR's simulated classifier stays as the perception substitute for software integration and simulation. Perception results enter ATHAR through a model-independent interface, so Raspberry Pi inference can replace simulated output without changing the dashboard, the communication layer or the reports. Simulated and hardware observations stay distinguishable (`source`). SCTNet is not a dependency of ATHAR Command Center; its deployment and hardware inference verification are Deferred to hardware integration | Owner decision | Accepted (owner, 2026-12-18) |
| D-63 | Exploration and docking on large floors (ATH-408): Sfaroot explores every frontier its footprint can reach (no 8 m radius); a frontier that stays after a look is tried from up to 3 viewpoints at least 0.3 m apart, then set aside as not observable and counted; COMPLETED needs both explorers to report "no reachable frontier left" (Sfaroot's from its mission report), otherwise INCOMPLETE with both summaries; the docking approach is the configured distance behind Jaafar's actual bay, or the farthest shorter one (down to 0.5 m) where Sfaroot's planner can stand and its body fits the straight leg, on Jaafar's map; if the exact approach point cannot be reached but Sfaroot is within 0.3 m of it with its body fitting the whole straight line into the bay, it lines up from there (`SCOUT_DOCKING_FROM_HERE`); otherwise a return that cannot reach the approach is reported at once and ends autonomy INCOMPLETE with the sortie left open; if the rear hatch faces a wall when Jaafar's exploration ends, Jaafar turns in place to the heading with the most room behind it before deploying | Manual acceptance defects on Swiss Dwellings floors 43378 and 43314, 2026-12-19 | Implementation choice in ATH-408, reversible (pending owner review) |

D-39 is not accepted (owner, 2026-12-18) and is superseded by D-61 for every sortie (D-51 first replaced it for autonomous sorties). D-30 and D-40 stay for link
loss.

D-17 to D-20 supersede the conflicting parts of the brief: the 30-day sprint (§2, §34, §38), and
the default use of Docker, Terraform, AWS and monitoring tools (§25 to §27).

## Open decisions

"Needed before" names the work each decision blocks; see [BACKLOG.md](BACKLOG.md). There are no dates.

### O-01 Global mapping location — **unresolved**
Options: (a) on Jaafar, (b) ground station, (c) AWS, (d) hybrid.
**Recommendation:** hybrid. A local 2D navigation map on each robot, global 3D semantic fusion on
the ground-station laptop. AWS stays a later experiment.
**Why:** navigation must survive link loss; the laptop has a GPU and costs nothing to run.
**Needs:** Pi 5 benchmark and Link 2 throughput. **Needed before:** mapping work.

### O-02 Final hardware selection — **unresolved**
Motors, drivers, batteries, chassis, camera, LiDAR. No purchases or specifications are recorded.
**Needs:** budget, target total mass, obstacle height, narrowest passage, mission duration.
**Recommendation:** freeze these five inputs first, then size motors and battery from them.
**Needed before:** motor, battery, chassis and lift design. Hardware is not ready and its
availability date is unknown.

### O-03 Sfaroot processor — **unresolved**
| Option | Gives | Does not give |
|---|---|---|
| ESP32 only | Motor control, telemetry, operator-driven or simple reactive motion | Visual localisation, mapping, Nav2 |
| ESP32 + small Linux board | Camera pipeline, local storage, Nav2 | Costs mass, power and money |

**Recommendation:** ESP32 plus a Linux companion, because the brief requires independent
navigation and durable storage. Choose the board after measuring the software's RAM and CPU use.
ESP32-only remains the fallback for a reduced first prototype. **Needed before:** Sfaroot firmware and purchasing.

### O-04 Docking and lifting mechanism — **unresolved**
Candidates: lead-screw lift, guided platform, forklift-style, parallel linkage.
**Initial preference, not a selection:** guided platform driven by a lead screw. A suitable
low-lead screw can hold position unpowered, which helps I-5, but a separate mechanical lock is
still required. **Needs:** Sfaroot mass and envelope (O-02). **Needed before:** lift and dock design.

### O-05 AI integration dependencies — **blocked on the AI team**
Needed: a sample output set with the source images, label map, output resolution, export format
(ONNX or other), preprocessing, class taxonomy for disaster scenes, and where inference runs.
**Interim:** adapter with clearly labelled synthetic fixtures. **Needed before:** mode B results on real masks.

### O-06 Competition requirements — **blocked on the team**
The competition is not named in the brief, so nothing could be verified.
**Needs:** name, rulebook, registration deadline, size, weight, wireless and safety rules.
**Needed before:** freezing hardware, because rules can invalidate choices.

### O-07 Jaafar depth and LiDAR set
RGB-D alone or RGB-D plus 2D LiDAR. **Recommendation:** both, if budget allows; they fail
differently in darkness, dust and on reflective surfaces. **Needed before:** mapping and navigation sensors.

### O-08 Link 2 bearer
Second Wi-Fi adapter, Ethernet tether or cellular. **Recommendation:** second Wi-Fi adapter for
development. **Needed before:** physical networking tests.

### O-09 Jaafar low-level controller split
One ESP32 cannot comfortably serve six motors plus the lift (constraints C-1, C-2).
Options: (a) two ESP32s, drive and lift; (b) one ESP32 with I/O expander; (c) paired motors per
side with fewer encoders. **Recommendation:** (a), which also isolates lift faults from driving.
**Needed before:** Jaafar firmware pin map.

### O-10 Pi-to-ESP32 interface
UART, or USB serial. **Recommendation:** USB serial for development, same framed protocol on UART
later. **Needed before:** firmware protocol work.

### O-11 Optional radios
LoRa and UWB: **Deferred**. Wi-Fi first. Any later use needs a check of Egyptian frequency rules.

### O-12 Backend and dashboard ownership
The brief refers to responsible team members but does not name them. ATH-101 was assigned directly by the owner, so the
dashboard now exists; naming maintainers is still open. **Needed before:** sharing the work.

### O-13 Sfaroot emergency stop
The brief requires an independent physical E-stop on Jaafar only. Sfaroot moves by itself, so it
also needs a way to cut motor power on site. **Recommendation:** a small physical cut-off on the
motor rail, plus the ESP32 watchdog. **Needed before:** Sfaroot power design.

### O-14 Broker for development
**Resolved 2026-12-15:** the owner chose (a) native Mosquitto on Windows and authorised its
installation. Recorded as D-29; see [MQTT.md](MQTT.md).

### O-15 Motion commands in the cross-device contract
Contract v1.0 has no manual motion, go-to or `cancelled` status. ATH-101 keeps them in a
simulator-only schema. Options: (a) amend v1 as listed in INTERFACES section 9, (b) keep Sfaroot
goal-only and never drive it manually over the network. **Recommendation:** (a), with leases kept
mandatory. **Needed before:** driving a physical Sfaroot from the dashboard.
