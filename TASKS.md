# Tasks

States: Todo, Doing, Done, Blocked. Plan and dates: [docs/SPRINT_PLAN.md](docs/SPRINT_PLAN.md).

## Owner and team

| ID | Task | By day | State |
|---|---|---|---|
| H-01 | Review P0; approve or change D-05 to D-15 | 1 | Done: all accepted, 2026-12-14 |
| H-02 | Supply competition name and rulebook (O-06) | 3 | Todo |
| H-03 | Name backend and dashboard owners (O-12) | 3 | Todo |
| H-04 | Supply the hardware inputs in HARDWARE_STATUS | 5 | Todo |
| H-05 | Send the INTERFACES §6 request to the AI team | 2 | Todo |
| H-06 | Decide O-03, O-07, O-08, O-09, O-13; approve first order | 10 | Todo |

## Engineering

| ID | Task | Acceptance | State |
|---|---|---|---|
| ATH-000 | P0 foundation | All P0 documents present, contract tests pass | Done |
| ATH-001 | GitHub integration and workflow; foundation commit | Owner approves the first push to `main` | Done: `3ee9b14` pushed |
| ATH-003 | Record the owner's acceptance of D-05 to D-15 | Owner merges the pull request | Doing: in review |
| ATH-002 | CI running the contract tests | Green on a clean runner | Todo |
| ATH-101 | Simulator core: clock, seed, scenario file, message builder | Same seed gives identical output | Todo |
| ATH-102 | Jaafar and Sfaroot agents as separate processes with motion and battery | All messages validate | Todo |
| ATH-103 | Fault injection: link, sensor, battery, process kill | Each fault reproducible from a scenario | Todo |
| ATH-104 | Scenario runner and P1 report | Gate G1 | Todo |
| ATH-201 | Broker with credentials and access rules | MVP-10 | Todo |
| ATH-202 | Command safety checks | MVP-03, MVP-04 | Todo |

P3 onward is broken down when the previous gate passes.

## Deferred
LoRa, UWB, mode C codec, AWS deployment, Kubernetes, battery charging in the dock.
