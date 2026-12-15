# Project Status

**Updated:** 2026-12-15 · **ATH-105 implemented, in review** · ATH-201 and ATH-103 assigned, not started
Mode of work: software first, task by task, assigned by the owner (D-17 to D-20).

| Area | Status | Evidence |
|---|---|---|
| Message contracts v1.0 | Software verified for shape; content Proposed | 36 contract tests passed |
| Decisions D-05 to D-28 | D-05 to D-26 accepted (owner); D-27 proposed; D-15 partly superseded by D-19 | `docs/DECISIONS.md` |
| Architecture, requirements, MVP, backlog | Proposed | `docs/` |
| Git and GitHub workflow | Configured | `docs/GIT_WORKFLOW.md` |
| CI (GitHub Actions) | Software verified | Windows and Ubuntu: 36 passed (pull request 3); broken test turned it red (pull request 4, closed) |
| SCTNet-S on Colab | Confirmed (reported by the AI team) | Artifacts not in the repository |
| Two virtual robots, simulation clock, scenarios (ATH-101) | Simulation verified | `tests/test_robot_agent.py`, `tests/test_core.py` |
| ATHAR Core, dashboard, recording, Windows launcher and shortcut (ATH-101) | Software verified | `tests/test_api.py`, `tests/test_e2e.py`, `dashboard/src/dashboard.test.tsx`; screenshots in `docs/screenshots/` |
| Multi-waypoint missions on both robots (ATH-105) | Simulation verified | `tests/test_missions.py`, `tests/test_sim_contract.py`, e2e `test_waypoint_missions_from_the_map`; `docs/WAYPOINT_MISSIONS.md` |
| Hybrid and Hardware modes | Not implemented, refused by the API | `docs/SIMULATOR_AND_DASHBOARD.md` section 8 |
| MQTT networking, sync, lifecycle | Not started | — |
| Firmware, ROS 2, SLAM | Not started | — |
| Docker, AWS, Terraform, monitoring tools | Optional, not planned | D-19 |
| Hardware | Not ready; availability date unknown | `docs/HARDWARE_STATUS.md` |

## Unresolved
Mapping architecture and location (O-01), hardware configuration (O-02, O-03, O-04, O-07, O-09),
AI-team outputs (O-05), competition rules (O-06), subsystem owners (O-12), development broker (O-14), motion commands in the contract (O-15).

## Handoff
- Start with `docs/SIMULATOR_AND_DASHBOARD.md`. All later work extends this one application (D-21).
- Owner order (2026-12-15): three pull requests, ATH-105, then ATH-201 (MQTT, Communication Lab, broker
  page), then ATH-103 (network monitoring, fault lab). Mosquitto 2.1.4 was installed on the owner's PC
  with the owner's authorisation; its own Windows service was left as installed.
- Do not pick other tasks from the backlog.
- `origin` is https://github.com/YousefMO17/ATHAR, **public** by owner decision. Follow
  `docs/GIT_WORKFLOW.md`.
