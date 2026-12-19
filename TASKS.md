# Tasks

Only work the owner has assigned appears under Engineering. Candidates and their order are in
[docs/BACKLOG.md](docs/BACKLOG.md); do not start one without an explicit assignment.
States: Todo, Doing, In review, Done, Blocked.

## Engineering

| ID | Task | Acceptance | State |
|---|---|---|---|
| ATH-000 | P0 foundation | All P0 documents present, contract tests pass | Done |
| ATH-001 | GitHub integration and workflow; foundation commit | Owner approves the first push to `main` | Done: `3ee9b14` pushed |
| ATH-003 | Record the owner's acceptance of D-05 to D-15 | Owner merges the pull request | Done: merged in `8fa9b1b` |
| ATH-004 | Task-based, software-first policy | No day-based schedule left in living documents; decisions recorded; tests still pass | Done: merged in `d75a04c` |
| ATH-002 | CI running the contract tests | Green on clean Windows and Ubuntu runners; red on a broken test | Done: merged in `485735e` |
| ATH-101 | Interactive two-robot simulator and command center, desktop shortcut | Assignment section 34; `docs/SIMULATOR_AND_DASHBOARD.md` | Done: merged in `581e433` |
| ATH-105 | Multi-waypoint mission planning and execution | Milestone section 3 and tests 1-16; `docs/WAYPOINT_MISSIONS.md` | Done: merged in `5fe0c48` (pull request 6, owner approval 2026-12-18) |
| ATH-201 | MQTT with Mosquitto, Communication Lab, robot coordination, broker page | Milestone sections 4-7, 10, 12; tests 17-35; `docs/MQTT.md` | Done: merged in `71530f7` (pull request 7, owner approval 2026-12-18) |
| ATH-103 | Network monitoring and network fault lab | Milestone sections 8, 9, 15; tests 36-46; `docs/NETWORK_MONITORING.md` | Done: merged in `5e3aadb` (pull request 8, owner approval 2026-12-18) |
| ATH-401 | Mother rover and scout sortie lifecycle, simulated dock and power, Engineering Lab and Operational Rescue profiles, expected offline, Scout Operations page | Milestone stage 1 (spec sections 1-7, 10, 12, scenarios 1, 2, 3, 7, 8); `docs/SORTIE_LIFECYCLE.md` | Done: merged in `cb33f9d` (pull request 9, owner approval 2026-12-18) |
| ATH-301 | Durable store and offline queue: Sfaroot's events kept on disk until Jaafar confirms storage, replayed once after link loss or restart, bounded per class | Owner order D-44 (2026-12-18); CR-05, 06, 07, 09, 11; MVP-07; `docs/DURABLE_BUFFER.md` | Done: merged in `8f5a3de` (pull request 10, owner approval 2026-12-18) |
| ATH-303 | Final data sync at docking (manifest, missing files only, size and SHA-256, source kept), Jaafar's events confirmed by the ground station, persistent mission, sortie and experiment history | Owner assignment 2026-12-18; CR-08, CR-09; MVP-02, MVP-06; `docs/DATA_SYNC.md` | Done: merged in `f7f4728` (pull request 11, owner approval 2026-12-18) |
| ATH-501 | Indoor environments: metric map format, synthetic test maps, occupancy grid, footprint-aware A*, collision, robot navigator, Map Library and Insert Map | Owner directive 2026-12-18 (spec sections 1, 3, 19-23, metric geometry); `docs/NAVIGATION.md` | Done: merged in `54cf9c3` (pull request 12, owner approval 2026-12-18) |
| ATH-503 | Map datasets and Map Library: Swiss Dwellings (primary), HouseExpo (optional), curated metric maps, validation, catalog, thumbnails | Owner directive 2026-12-18 (spec sections 2, 3, 18); `docs/MAP_DATASETS.md`; CubiCasa5K blocked by download | Done: merged in `a16cd8b` (pull request 13, owner approval 2026-12-18) |
| ATH-502 | Simulated exploration and LOCAL autonomy: range sensor, own maps, frontiers, map sharing, deploy decision, rendezvous, recovery, Exploration page, evaluation | Owner directive 2026-12-18 (spec sections 4-6, 19-23); `docs/EXPLORATION.md` | Done: merged in `4de8247` (pull request 14, owner approval 2026-12-18) |
| ATH-601 | Simulated perception: camera, synthetic appearance features, simulation classifier with measured metrics, `unknown` class, projection; SCTNet adapter | Owner directive 2026-12-18 (spec sections 7-8); `docs/PERCEPTION.md` | Done: merged in `868c6e6` (pull request 15, owner approval 2026-12-18) |
| ATH-602 | Semantic observations: tracks, durable `sim.semantic`, fusion, operator review, raw-vs-semantic bytes, evaluation, dashboard | Owner directive 2026-12-18 (spec sections 8-9); `docs/SEMANTIC.md` | Done: merged in `8631717` (pull request 16, owner approval 2026-12-18) |
| ATH-603 | Adaptive communication: token bucket, P0-P4, LOW/MEDIUM/HIGH/AUTO network simulation, edge decision engine, simulated camera frames | Owner directive 2026-12-18 (spec section 10); `docs/ADAPTIVE_COMMS.md` | Done: merged in `17a0cf2` (pull request 17, owner approval 2026-12-18) |
| ATH-402 | Unified dashboard summary and persistent Exploration History with CSV/JSON export | Owner directive 2026-12-18 (spec sections 11-12); `docs/HISTORY.md` | Done: merged in `52ae176` (pull request 18, owner approval 2026-12-18) |
| ATH-403 | Mission reports: deterministic JSON/CSV/HTML/PDF, English and Arabic RTL, partial reports | Owner directive 2026-12-18 (spec section 15); `docs/REPORTS.md` | Done: merged in `cdfbb6f` (pull request 19, owner approval 2026-12-18) |
| ATH-406 | Owner decisions recorded (D-27 to D-62); D-61 cooperative sortie for every sortie (Jaafar free while the scout explores; a recall waits for Jaafar to stop); D-42 shutdown only when recoverable; ARCHITECTURE and lifecycle docs aligned | Owner decisions 2026-12-18 | Done: merged in `13ee2f2` (pull request 22, owner approval 2026-12-19) |
| ATH-604 | Model-independent perception interface: model output schema, label maps, adapter, `source` and `model_version` in `sim.semantic` (sim-1.9), simulated vs hardware kept apart | Owner clarification 2026-12-18 (D-62); `docs/PERCEPTION.md` | Done: merged in `750279b` (pull request 23, owner approval 2026-12-19) |
| ATH-407 | Defect fixes found while checking cooperative autonomy before closing the milestone: local guard measured like the simulator (chamfer clearance, every crossed cell) and steps to more room after a stop; a failed scout mission in autonomy is recovered and the run ends INCOMPLETE instead of waiting forever; acceptance-testing guide | Owner instruction 2026-12-19 (fix verified defects only); `docs/ACCEPTANCE_TEST_GUIDE_AR.md` | Done: merged in `f58e0b5` (pull request 24, owner approval 2026-12-19) |
| ATH-408 | Manual acceptance defects on Swiss Dwellings floors 43378 and 43314: docking approach behind Jaafar's actual pose and prompt return failure; scout explores the whole reachable floor and frontiers that stay are retried; COMPLETED only when both explorations finished; stall measured by net progress | Owner report 2026-12-19; `docs/reports/ACCEPTANCE_DEFECTS_2026-12-19_AR.md` | In review; **manual acceptance not complete** until the owner retests |
| ATH-404 | 3D view: Mode A extrusion with labelled heights, Mode B interface, WebGL viewer, GLB export | Owner directive 2026-12-18 (spec section 16); `docs/VIEW3D.md` | Done: merged in `73888ce` (pull request 20, owner approval 2026-12-18) |

## Owner and team inputs

| ID | Input | Blocks | State |
|---|---|---|---|
| H-01 | Review D-05 to D-15 | — | Done: accepted 2026-12-14 |
| H-02 | Competition name and rulebook (O-06) | Hardware freeze, demo design | Todo |
| H-03 | Backend and dashboard maintainers (O-12) | Sharing the work | Todo |
| H-04 | Hardware inputs in HARDWARE_STATUS (O-02) | Mechanical and electrical design | Todo |
| H-05 | Send the INTERFACES §6 request to the AI team (O-05) | Real masks in MVP-12 | Todo |
| H-06 | Decide O-03, O-07, O-08, O-09, O-13 | Firmware and purchasing | Todo |
| H-07 | Decide O-14, development broker | ATH-201 | Done: owner chose native Mosquitto and authorised its installation, 2026-12-15 |
| H-08 | Decide O-15, motion commands in the contract | Driving a physical Sfaroot | Todo |
| H-09 | Review D-27 (STOP pauses a mission; manual driving needs a paused mission) | — | Done: accepted 2026-12-18 |
| H-10 | Review D-30 (link loss pauses a mission) and D-31 (Jaafar may send Sfaroot only STOP and mission commands) | — | Done: accepted 2026-12-18 (D-31 read with the sortie lifecycle commands) |
| H-11 | Decide the proposed decisions D-36 to D-46 and the provisional assumptions D-49, D-50, D-55 | — | Done 2026-12-18: see `docs/reports/PENDING_DECISIONS.md` section 1 (D-39 not accepted, superseded by D-61) |
| H-12 | Review the 22 pending implementation choices (`docs/reports/IMPLEMENTATION_CHOICES_REVIEW.md`) | — | Todo |
| H-13 | SCTNet on the Raspberry Pi: label map, output converter and hardware inference verification (D-62) | Real perception model in the loop | Deferred to hardware integration |

## Deferred
LoRa, UWB, mode C codec, AWS deployment, Kubernetes, battery charging in the dock.
