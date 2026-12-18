# ATHAR — Test Plan

| Level | What | Tool | Result label |
|---|---|---|---|
| L1 Contract | Schema against valid and invalid examples | pytest, jsonschema | Software verified |
| L2 Unit | State machines, command checks, store, encoders | pytest | Software verified |
| L3 Integration | Real broker and file transfer between processes | pytest, local processes | Software verified |
| L4 Scenario | MVP-01 to MVP-14, seeded faults | Scenario runner | Simulation verified |
| L5 Physics | Motion and navigation in Gazebo | ROS 2 | Simulation verified |
| L6 Bench | One subsystem on real hardware, wheels off the ground | Written procedure | Hardware verified, that subsystem only |
| L7 Field | Integrated robots in a controlled area | Written procedure | Hardware verified, stated conditions only |

## Rules
- A result names the commit, command, configuration, seed and data source.
- A failed or skipped test is reported as such.
- L6 and L7 are run by people, with an observer at the E-stop.

## Current tests

| Test | Covers | Last result |
|---|---|---|
| `tests/test_message_contracts.py` | CR-02, plus the contract part of CR-03, SR-01, SR-06, OR-02 | 36 passed |
| `tests/test_robot_agent.py` | Kinematics, Go To, leases, command safety, battery, power, sensor faults | 27 passed |
| `tests/test_core.py` | Two real processes over IPC: independence, determinism, scenarios, crash, recording | 28 passed |
| `tests/test_api.py` | HTTP, WebSocket, clock, CSV, mode refusal, request origin | 17 passed |
| `tests/test_e2e.py` | Launcher and dashboard in Chrome, operator session, waypoint missions from the map, Communication Lab in both robot directions, map-based assignment through Jaafar to completion, shared map controls (follow, layers, fit, fullscreen, click accuracy after zoom), broker over real MQTT, network monitoring and fault testing, shutdown | 13 passed (adds the scout sortie from the dashboard, ATH-401) |
| `tests/test_mqtt.py` | Real Mosquitto: authentication, ACL, no retained commands, offline publish, reconnect, ACK over MQTT, expiry and duplicates, Communication Lab RTT and timeout, Jaafar→Sfaroot assignment and refusal, last will, link loss, broker restart and orphan, fallback; probes, injected delay and loss, lost commands, cut link, throughput (ATH-103); owner acceptance: repeated peer requests in both directions, the owner's fault-then-clear sequence, delivery trace, map-made assignment order and completion reaching Jaafar and GS, busy rejection and history | 35 passed |
| `tests/test_missions.py` | Waypoint order, pause, resume, skip, cancel, edits, override, STOP, two robots, scenario replay | 25 passed |
| `tests/test_sim_contract.py` | Simulator schema `sim-1.5` against valid and invalid examples, including the sortie, store and sync messages | 36 passed |
| `tests/test_durable.py` | ATH-301 outbox and inbox: disk persistence, confirmation, backoff, replay limit, class limits, dedup | 6 passed |
| `tests/test_durable_mqtt.py` | ATH-301 over a real broker: event from a cut link arrives once, survives a scout process restart; ACL | 4 passed |
| `tests/test_sync.py` | ATH-303 sync and history units: chunked, verified, missing only, corruption, incomplete, reopen | 5 passed |
| `tests/test_sync_mqtt.py` | ATH-303 over a real broker: full sortie sync, corruption resent, MVP-06 incomplete and retry, MVP-02 link cut, history after Core restart, GS confirms Jaafar | 6 passed |
| `tests/test_sortie_manager.py` | Jaafar's sortie state machine alone: wake is a dock pulse, invalid and duplicate requests refused, wake retry and abort, boot hang, deploy interlocks, unsendable or unanswered deploy, recall to the current bay, docking only by the bay sensor, failed save keeps data, power cut only on acknowledgement, v1 `state.sortie` shape (ATH-401) | 14 passed |
| `tests/test_sortie.py` | Real Mosquitto, real processes (ATH-401): expected offline and suspended probes, carrying a silent docked scout, full sortie with saved record, two sorties in a row, GS cannot bypass Jaafar, boot failure, docking failure, failed save then retry, missing HALT_OK, recall with the scout link down | 10 passed |
| `dashboard/src/dashboard.test.tsx` | Components, command submission, unavailable states, mission planning, Communication Lab with delivery trace and flow, broker page, network monitoring, fault testing, map-based and manual assignment, link health; Scout Operations: docked view, expected offline, blocked reasons, timeline, profile switch (ATH-401) | 26 passed |
| `scripts/measure_peer_lab.py` | Repeated robot-to-robot and GS requests after the owner's fault sequence, concurrent requests, requests during a mission | Run before and after the fix, see `docs/MQTT.md` section 14 |
| `scripts/measure_network.py` | Round trips under injected faults, 50 probes per link and condition | Measured once, see `docs/NETWORK_MONITORING.md` section 3 |

Local results: 2026-12-15, Windows 11, Python 3.12. CI runs the same tests on Windows and Ubuntu;
its result is on the pull request.

CI (`.github/workflows/ci.yml`) runs them on every pull request and on pushes to `main`.

The contract tests check message **shape** only. Command safety is tested in `test_robot_agent.py`
over local IPC, and its network-relevant parts (ACK, expiry, duplicates, session, sender rights)
again over a real broker in `test_mqtt.py`. `tests/conftest.py` keeps the older Core tests on local
IPC on purpose: they check robot logic and exact replay, which must not depend on a network.

## Research experiments (designed later, P11–P16)
Comparisons: one robot or two; mode A or B (then C); fixed or adaptive; local or ground-station
mapping; connected or interrupted. Same recorded scenes for every communication mode. Report
bytes per link with geometry, metadata, fallback and retransmissions, together with map quality,
because fewer bytes with a worse map is not an improvement. State sample size and spread.
