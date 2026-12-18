# ATHAR — Prioritised Backlog

Development is **task-based, dependency-driven and acceptance-driven** (D-17). There are no sprints
and no day-based deadlines.

## How work starts
1. The owner discusses and approves a task outside this repository, then assigns it explicitly.
2. The assignment states scope and acceptance criteria. If either is missing, ask before coding.
3. The task is implemented, verified and reported, then work **stops** until the next assignment.

Order below is a recommendation, never permission to start. The owner may reorder at any time.

## Priority A — software-first core (no hardware needed)

| ID | Item | Depends on | Accepted when |
|---|---|---|---|
| ATH-101 | Interactive simulator and command center. Also covers the old ATH-102 and the dashboard | Contracts v1.0 | Done |
| ATH-105 | Multi-waypoint missions, ordered, robot-side | ATH-101 | In review |
| ATH-103 | Network monitoring and network fault lab (assigned 2026-12-15; in review) | ATH-201 | Seeded faults, measured effects, safe recovery |
| ATH-104 | Unattended scenario report with pass or fail | ATH-101 | Runs unattended, returns pass or fail |
| ATH-201 | Robot-to-robot networking: broker, credentials, access rules; Communication Lab (assigned 2026-12-15; in review) | ATH-101, O-14 (resolved) | MVP-10 |
| ATH-202 | Command handling and safety checks | ATH-201 | MVP-03, MVP-04 |
| ATH-301 | Durable store and offline queue (approved 2026-12-17; started 2026-12-18 as stage 0 of the cooperative phase, D-44; in review) | ATH-401 | MVP-07 |
| ATH-302 | Resumable file transfer with integrity checks | ATH-301 | MVP-05 |
| ATH-303 | Offline recovery and synchronisation; persistent mission history (approved 2026-12-17 as stage 3; file transfer ATH-302 deferred; started 2026-12-18; in review) | ATH-301 | MVP-02, MVP-06 |
| ATH-401 | Sortie lifecycle, faults and interlocks; mother rover and scout profiles (assigned 2026-12-17, stage 1, ahead of ATH-202 and ATH-303 by owner decision) | ATH-103 | MVP-01, 08, 09, 11 |
| ATH-402 | Dashboard views for sortie, buffering and sync; command-center visual upgrade (ID approved 2026-12-17, stage 4); in D-44 also the cooperative, semantic and adaptive views and the evaluation | ATH-303, ATH-603 | MVP-13 |
| ATH-501 | Indoor environment simulator (walls, doors, furniture, debris, victims, hazards; five scenarios), robot footprints, collision, occupancy grid and A*, replanning (D-44) | ATH-303 | No teleporting; frontend not authoritative |
| ATH-502 | Cooperative exploration: area assignment, concurrent exploration, versioned rendezvous, Jaafar moving between deploy and docking (replaces D-39) (D-44) | ATH-501 | Rendezvous validated and acknowledged |
| ATH-601 | Simulated perception (ray casting, noise, occlusion) and a simulation-only classifier with dataset, metrics and UNKNOWN class (D-44, D-45) | ATH-501 | No ground truth in inference; measured metrics only |
| ATH-602 | Application-level semantic observations over MQTT, durable and synced; raw vs semantic comparison (D-44) | ATH-601, ATH-303 | MVP-12 (simulated part) |
| ATH-603 | Bandwidth-aware adaptive communication: token bucket in ATHAR's path, P0-P4 scheduling, LOW/MEDIUM/HIGH/AUTO with hysteresis, simulated camera frames (D-44) | ATH-602 | CR-12; measured comparisons |

## Priority B — completes the software MVP

| Item | Depends on | Accepted when |
|---|---|---|
| Semantic transport, modes A and B, with byte report | ATH-302; AI-team samples or labelled fixtures (O-05) | MVP-12 |
| Clean-checkout run of the whole MVP | All above | MVP-14 |

## Priority C — later, each needs its own approval

| Item | Waiting for |
|---|---|
| Adaptive communication policy | Semantic transport |
| ROS 2 and Gazebo, on WSL2 | Priority A accepted |
| Navigation, exploration, rendezvous simulation | ROS 2 |
| Mapping baseline | O-01, sensor choice O-07 |
| Firmware | O-03, O-09, O-10; physical verification needs hardware |
| Lift, dock and power design | O-02, O-04 |
| Physical integration | Hardware, **availability unknown** |

## Optional technologies — not planned (D-19)
Docker, AWS, Terraform, Prometheus, Grafana and similar tools enter the backlog only with an
approved requirement that needs them.

## Decisions and inputs from people
O-15 (motion commands in the contract) blocks driving a physical Sfaroot, not MQTT itself.

| Input | Blocks |
|---|---|
| O-14 development broker | Resolved (D-29) |
| O-12 backend and dashboard maintainers | Sharing the work |
| O-05 AI-team samples | Real-data part of MVP-12 |
| O-06 competition rulebook | Hardware choice, demo design |
| O-02 and related hardware choices | Firmware, mechanical and physical work |

## External milestones
Competition: April 2027, details unverified. Graduation delivery: May 2027. These are fixed outside
the project and are not converted into task deadlines. When hardware availability or competition
rules become known, the owner reviews priorities against them.

## Main risks

| Risk | Response |
|---|---|
| Hardware arrives late or not at all before an external milestone | Keep the software simulation demonstrable and honestly labelled; hardware behind adapters |
| Competition rules conflict with the design | Get the rulebook before freezing hardware |
| Mode B mapping needs RGB features | Test early; report honestly |
| AI outputs late | Labelled synthetic fixtures |
| Simulation results mistaken for physical proof | Status labels, `source` field, dashboard marking |
