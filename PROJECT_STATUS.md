# Project Status

**Updated:** 2026-12-19 · Pull requests 6 to 21 merged into `main` (owner approval); `main` at `3b28116`. Owner decisions of 2026-12-18 recorded in ATH-406 (in review). SCTNet deployment Deferred to hardware integration on the Raspberry Pi (D-62). Final report: `docs/reports/FINAL_REPORT_AR.md`.
Mode of work: software first, task by task, assigned by the owner (D-17 to D-20).

| Area | Status | Evidence |
|---|---|---|
| Message contracts v1.0 | Software verified for shape; content Proposed | 36 contract tests passed |
| Decisions D-05 to D-62 | Accepted (owner): D-05 to D-14, D-16 to D-23, D-45; on 2026-12-18 D-27, D-30, D-31, D-36, D-61, D-62, and with the owner's conditions D-40, D-42, D-46. **Provisional simulation assumptions only** (accepted as such, not hardware specifications): D-49, D-50, D-55. **Not accepted:** D-39 (superseded by D-61). **Pending, not owner-approved:** 22 implementation choices (D-24, D-25, D-28, D-32 to D-35, D-37, D-38, D-41, D-43, D-47, D-48, D-51 to D-54, D-56 to D-60). Owner-directed: D-26, D-29, D-44. Set by the brief: D-01 to D-04. D-15 partly superseded by D-19 | `docs/DECISIONS.md`; `docs/reports/PENDING_DECISIONS.md`; `docs/reports/IMPLEMENTATION_CHOICES_REVIEW.md` |
| Architecture, requirements, MVP, backlog | Proposed | `docs/` |
| Git and GitHub workflow | Configured | `docs/GIT_WORKFLOW.md` |
| CI (GitHub Actions) | Software verified | Windows and Ubuntu: 36 passed (pull request 3); broken test turned it red (pull request 4, closed) |
| SCTNet-S on Colab | Confirmed (reported by the AI team) | Artifacts not in the repository |
| Two virtual robots, simulation clock, scenarios (ATH-101) | Simulation verified | `tests/test_robot_agent.py`, `tests/test_core.py` |
| ATHAR Core, dashboard, recording, Windows launcher and shortcut (ATH-101) | Software verified | `tests/test_api.py`, `tests/test_e2e.py`, `dashboard/src/dashboard.test.tsx`; screenshots in `docs/screenshots/` |
| Multi-waypoint missions on both robots (ATH-105) | Simulation verified | `tests/test_missions.py`, `tests/test_sim_contract.py`, e2e `test_waypoint_missions_from_the_map`; `docs/WAYPOINT_MISSIONS.md` |
| Hybrid and Hardware modes | Not implemented, refused by the API | `docs/SIMULATOR_AND_DASHBOARD.md` section 8 |
| MQTT with ATHAR's own Mosquitto, one client per identity, Communication Lab, broker page, Jaafar→Sfaroot assignment, link-loss pause (ATH-201) | Software verified against a real broker on one computer (loopback); not tested on Wi-Fi or hardware | `tests/test_mqtt.py`, e2e `test_communication_lab_and_broker_over_real_mqtt`; `docs/MQTT.md` |
| Network monitoring (probes, RTT statistics, throughput) and fault testing inside the robot clients (ATH-103) | Software verified on one computer (loopback); faults are application-level, not IP loss | `tests/test_mqtt.py` (ATH-103 part), e2e `test_network_monitoring_and_fault_testing`, `scripts/measure_network.py`; `docs/NETWORK_MONITORING.md` |
| Owner acceptance fixes (2026-12-17, no new task ID): robot-to-robot Lab results lost by Core (MQTT section 14), delivery trace, map-based Jaafar→Sfaroot assignment with manual mode kept, shared map (layers, follow, fullscreen, scale, frame), communication flow and health, mission history | Software verified against a real broker on one computer (loopback); before/after measured | `tests/test_mqtt.py` (acceptance part), e2e `test_communication_lab_and_broker_over_real_mqtt`, `test_shared_map_controls`, `scripts/measure_peer_lab.py`; D-34, D-35 |
| Scout sortie lifecycle (ATH-401): wake through a simulated dock contact, boot, connect, deploy through the rear hatch, recall to Jaafar's current bay, dock confirmed by the bay sensor, save, halt; Engineering Lab and Operational Rescue profiles; expected offline; Scout Operations page; five rescue scenarios | Simulation verified against a real broker on one computer (loopback). Dock, power and storage are simulated; no hardware | `tests/test_sortie_manager.py`, `tests/test_sortie.py`, e2e `test_scout_sortie_from_the_dashboard`, dashboard tests; `docs/SORTIE_LIFECYCLE.md`; D-36 to D-42 |
| Durable store and offline queue (ATH-301): Sfaroot's events on disk until Jaafar confirms, replayed once and marked replayed after link loss or a process restart, bounded per class | Software verified on one computer (real broker, loopback); not hardware verified | `tests/test_durable.py`, `tests/test_durable_mqtt.py`; `docs/DURABLE_BUFFER.md` |
| Final data sync at docking and persistent history (ATH-303): manifest, missing files only, verified by size and SHA-256, source never deleted, SYNC_INCOMPLETE with retry; Jaafar's events confirmed by the ground station; history survives a Core restart | Software verified on one computer (real broker, loopback); file bytes over MQTT as an interim for ATH-302 (D-46, proposed) | `tests/test_sync.py`, `tests/test_sync_mqtt.py`; `docs/DATA_SYNC.md` |
| Indoor environments and navigation (ATH-501): metric `athar-map-1` maps with measured/estimated/assumed/unknown dimensions, four original synthetic maps, occupancy grid, footprint-aware A*, collision in the simulated body, robot-side navigator, Map Library page with Insert Map (KNOWN MAP and UNKNOWN ENVIRONMENT) | Simulation verified on one computer; footprints assumed (D-49) | `tests/test_navigation.py`; `docs/NAVIGATION.md`; screenshot `docs/screenshots/ath-501/` |
| Map datasets (ATH-503): Swiss Dwellings converter (primary, CC BY 4.0), 20 curated metric floors, HouseExpo converter (off by default, SUNCG provenance), catalog with validation stats and thumbnails, start pose selection, seeded ground truth; CubiCasa5K blocked (download stalled) | Software verified on one computer; datasets outside Git | `tests/test_navigation.py` (dataset tests skip without prepared data); `docs/MAP_DATASETS.md` |
| Exploration and LOCAL autonomy (ATH-502): simulated 360° range sensor (assumed values), each robot's own occupancy map, frontier exploration, map sharing (`sim.map.update`, contract sim-1.6), Jaafar's deploy decision from its own map, versioned rendezvous, recovery only with both robots at the rendezvous, cancel recalls the scout, Exploration page with per-robot and combined maps and an engineer-only ground-truth evaluation | Simulation verified (real processes over MQTT, known poses, not SLAM) | `tests/test_exploration.py`; `docs/EXPLORATION.md`; D-50 to D-54 |
| Simulated perception (ATH-601): forward camera with occlusion, synthetic appearance features (no labels reach the robot), ATHAR's scikit-learn simulation classifier with held-out metrics and an `unknown` class, projection with the robot's own pose; SCTNet adapter reports itself unavailable | Simulation verified (synthetic features, not images; no real-world accuracy) | `tests/test_perception.py`; `docs/PERCEPTION.md`; D-55 |
| Model-independent perception interface (ATH-604, D-62): `athar-model-detections-1` output schema, label maps, validating adapter; the simulated classifier uses the same path; `sim.semantic` carries `source` (simulated or hardware) and `model_version` (contract sim-1.9); sources never mixed in tracks or Core's entries; dashboard badge and report column | Software verified with simulated and example hardware documents; **no real hardware model output yet**; in review | `tests/test_perception_interface.py`; `docs/PERCEPTION.md`; `docs/INTERFACES.md` |
| SCTNet (AI team model) | **Deferred** to hardware integration (owner, D-62): it will run on the Raspberry Pi, not on the ground-station laptop; not integrated and not run anywhere in ATHAR yet. ATHAR's simulated classifier is the perception substitute; Command Center does not depend on SCTNet. Hardware inference is **not verified** | `ai_interfaces/perception.py`; H-13 |
| Semantic observations (ATH-602): robot-side tracks from noisy detections, durable `sim.semantic` (contract sim-1.7), Core fusion of both robots, operator review (only an operator confirms a victim), measured raw-vs-semantic bytes and engineer evaluation, map markers and Semantic panel | Simulation verified | `tests/test_semantic.py`; `docs/SEMANTIC.md`; D-56 |
| Adaptive communication (ATH-603): token bucket with P0-P4 queues on each robot (simulated time), simulated link profiles OFF/LOW/MEDIUM/HIGH/AUTO from the dashboard, robot-side edge decision engine with hysteresis and backoff, simulated camera images as real JPEG payloads, obsolete frames never replayed, Adaptive Comms page | Simulation verified (simulated capacity, not a radio) | `tests/test_adaptive_comms.py`; browser e2e HIGH→LOW; `docs/ADAPTIVE_COMMS.md`; D-57, D-58 |
| Dashboard and history (ATH-402): operation summary on Overview, History page for explorations, missions, sorties and experiments, persistent Exploration History (`history.sqlite`, survives restarts), CSV and JSON export; local guard revised (D-54) after a corner contact and a passage stall | Software verified (persistence across a Core restart, export) | `tests/test_history_export.py`; browser e2e; `docs/HISTORY.md` |
| Mission reports (ATH-403): deterministic JSON, CSV, HTML and PDF per exploration run, English and Arabic (right to left, checked visually in the PDF), partial reports for runs that did not complete, operator reviews included | Software verified | `tests/test_reports.py`; `docs/REPORTS.md`; sample PDFs in `docs/screenshots/ath-403/`; D-59 |
| 3D view (ATH-404): Mode A extrusion of the floor plan or of what the robots discovered, heights labelled measured/estimated/assumed, own WebGL viewer, GLB (glTF 2.0) export; Mode B interface only (no measured 3D source) | Software verified (GLB structure, doors open, footprint preserved); viewer checked visually | `tests/test_model3d.py`; browser e2e; `docs/VIEW3D.md`; D-60 |
| Firmware, ROS 2, SLAM | Not started | — |
| Docker, AWS, Terraform, monitoring tools | Optional, not planned | D-19 |
| Hardware | Not ready; availability date unknown. **No feature is Hardware verified**: every result above is simulation or software on one computer. Software STOP is not a physical emergency stop | `docs/HARDWARE_STATUS.md` |
| CubiCasa5K dataset | **Blocked** (download stalled); Swiss Dwellings is the primary source | `docs/MAP_DATASETS.md` |
| CI on `main` after the merge | **Software verified**: Windows and Ubuntu both passed on `73888ce` (GitHub Actions run 50388552108) | GitHub Actions |
| CI on `main` after the documentation merge (pull request 21) | **Software verified**: Windows and Ubuntu both passed on `3b28116` (GitHub Actions run 50397708009) | GitHub Actions |
| Owner decisions in code (ATH-406): D-61 for every sortie (Jaafar free while Sfaroot explores; stationary for deployment and from the recall to the end of docking; a recall waits for Jaafar to stop); D-42 orderly shutdown only with Sfaroot in the bay and locked | Simulation verified (unit tests); in review | `tests/test_sortie_manager.py` |

## Unresolved
Mapping architecture and location (O-01), hardware configuration (O-02, O-03, O-04, O-07, O-09),
AI-team outputs (O-05), competition rules (O-06), subsystem owners (O-12), motion commands in the contract (O-15).
Owner review: D-27, D-30 (link loss pauses a mission), D-31 (what Jaafar may command Sfaroot).
Owner review for ATH-401: D-36 (Rescue as the start-up default), D-39 (Jaafar holds position during a sortie),
D-40 (keep D-30 over ARCHITECTURE 4.2 on link loss), D-42 (proposed `BOOT_OK` contact, PREPARING timeout shuts down).
Owner acceptance of the 2026-12-17 fixes is pending. Found during acceptance: an ATHAR started
before the update served the new dashboard, and the Communication Lab went blank. Fixed: pages
tolerate an older Core, a failing page shows its error instead of blanking the app, and the
launcher and dashboard warn when the running code is older than the files (Software verified).

## Handoff
- Start with `docs/SIMULATOR_AND_DASHBOARD.md`. All later work extends this one application (D-21).
- Owner order (2026-12-15): three pull requests, ATH-105, then ATH-201 (MQTT, Communication Lab, broker
  page), then ATH-103 (network monitoring, fault lab). Mosquitto 2.1.4 was installed on the owner's PC
  with the owner's authorisation, from mosquitto.org
  (`mosquitto-2.1.4-install-windows-x64.exe`, SHA-256
  `034017C8F8E3B5B86BDBD971F6C5184370311058E4DE7B96A0F10204BBB9E7C8`; the publisher offers no
  checksum or signature to compare with). Its own Windows service on port 1883 was left as installed;
  ATHAR runs a separate instance on 1884 (`docs/MQTT.md`).
- The dashboard defaults to MQTT. Local IPC remains for exactly repeatable experiments.
- Do not pick other tasks from the backlog.
- `origin` is https://github.com/YousefMO17/ATHAR, **public** by owner decision. Follow
  `docs/GIT_WORKFLOW.md`.
