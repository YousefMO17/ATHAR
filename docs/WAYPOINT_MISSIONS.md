# ATHAR — Multi-waypoint missions (ATH-105)

Status: **Simulation verified**. Missions run on the two virtual robots. Nothing here is evidence
about a physical robot's accuracy, timing or safety.

## 1. What it does

The operator plans an ordered list of waypoints for one robot and starts it. The robot visits the
points one after the other, **in exactly that order**, by driving to each one. Jaafar and Sfaroot
each have their own mission, and each mission can be paused, resumed, edited, skipped through or
cancelled without touching the other robot.

Single Go To still exists unchanged. The dashboard has a mode switch, and the two modes never turn
into each other: a Go To is refused while a mission is running, and a mission start is refused
while a Go To is active unless the operator deliberately replaces it.

## 2. Where things live

| Part | File | Role |
|---|---|---|
| Planning | `dashboard/src/components/WaypointPanel.tsx`, `mission.ts` | Draft list, IDs, validation, order, edits. Sends nothing until Start or Apply |
| Map | `dashboard/src/components/MissionMap.tsx` | Numbered markers, route preview, live status |
| Contract | `simulation/schemas/athar-sim-v1.schema.json` (`sim-1.1`) | `MISSION_*` commands, `sim.mission` report |
| Execution | `robotics/agent.py` | Checks each command, drives the active waypoint, reports |
| State machine | `robotics/mission.py` | Queue and states only: no motion and no messages |
| Motion | `robotics/motion.py` | Unchanged `go_to` controller and 0.05 m arrival tolerance |

The browser never runs a loop that moves a robot. Core only forwards commands and shows reports.
Waypoint data is held by the robot process; the dashboard shows the robot's own `sim.mission`.

Diagram: [diagrams/athar_waypoint_mission.drawio](diagrams/athar_waypoint_mission.drawio).

## 3. Execution

Every simulation tick the agent asks the mission for its active waypoint and calls
`go_to(pose, waypoint, speed)`. When the remaining distance is at most `ARRIVAL_TOLERANCE_M`
(0.05 m, a simulator setting), the waypoint becomes `reached` with the simulated time, and the next
`pending` one becomes `active`. After the last one the mission is `COMPLETED` and the motors stop.
The distance is measured on the robot's own pose, so a sensor fault makes it finish in the wrong
true place, exactly as Go To does.

A waypoint may carry its own speed; empty means the robot's target speed. The robot never changes
the order, and it never chooses a shortest route.

## 4. States

| Mission state | Meaning | Allowed next |
|---|---|---|
| Draft (dashboard only) | Being planned, not sent | Ready |
| Ready (dashboard only) | At least one valid waypoint, Start enabled | Running |
| `RUNNING` | Driving the active waypoint | `PAUSED`, `COMPLETED`, `CANCELLED`, `FAILED` |
| `PAUSED` | Stopped, queue kept | `RUNNING`, `CANCELLED`, `FAILED` |
| `COMPLETED` | Every waypoint reached or skipped | Cleared |
| `CANCELLED` | Operator cancel, replacement or power off | Cleared |
| `FAILED` | Motion blocked, for example at the area edge | Cleared |

Waypoint states: `pending`, `active`, `reached`, `skipped`, `cancelled`, `failed`. Anything else is
refused with `unsafe_state` and a reason, and nothing changes. Completed, skipped and cancelled
waypoints stay in the report as history until the mission is cleared.

## 5. Commands

All are `sim.command` with the usual session, sequence number and 2 s validity. Each is applied
before its acknowledgement, so `accepted` always means the change happened.

| Command | Parameters | Effect |
|---|---|---|
| `MISSION_START` | `plan_id`, `waypoints` (1 to 50), `replace` | New mission. `replace` must be true to cancel a running mission or an active Go To or manual movement |
| `MISSION_PAUSE`, `MISSION_RESUME` | `plan_id` | Resume needs the robot `READY` and no manual movement active |
| `MISSION_CANCEL` | `plan_id` | Final; remaining waypoints become `cancelled` |
| `MISSION_SKIP` | `plan_id`, `waypoint_id` | Must name the active waypoint, so a late click cannot skip the wrong one |
| `MISSION_UPDATE` | `plan_id`, `pending` | New list of the not-yet-started waypoints: reorder, edit, append, remove. The active one is never changed |
| `MISSION_CLEAR` | `plan_id` | Forget a finished mission |

The command acknowledgement says the robot applied the request. Mission progress and completion are
reported separately in `sim.mission`; they are not acknowledgements.

## 6. Priority and safety

1. `STOP`, `DISABLE_MOTORS` and STOP ALL always win. They stop the robot and **pause** the mission
   with the reason. Nothing restarts it except an explicit Resume.
2. While a mission is `RUNNING`, `MOVE` and `GO_TO` are refused. To drive by hand the operator
   pauses the mission (the drive panel offers this). Resume is refused while that manual movement
   is still active, so two controllers never drive at once.
3. Replacing a running mission or an active movement needs `replace: true`, which the dashboard
   sends only after a two-click confirmation.
4. Expired, duplicate, out-of-order and old-session commands are refused before anything happens.
   A repeated command ID gets the stored answer and is not applied twice.
5. Power off cancels the mission. Power on starts a new session and never resumes old motion.
6. Coordinates must be finite and inside the operating area, IDs unique and speeds within the
   robot's limit. The dashboard checks this first and the robot checks it again.

A mission keeps running if the dashboard disconnects, as Go To did in ATH-101: it is a robot-side
plan. Behaviour on network loss is part of the MQTT task (ATH-201).

STOP here is a software command for virtual robots, **not an emergency stop**.

## 7. Using it

1. Mission Control, choose the robot, then **Waypoint mission**.
2. Click inside the area, or type X and Y, to add waypoints. Click a row or a marker to edit it.
3. Reorder with ↑ and ↓, or drag a row. Numbers on the map follow at once.
4. **Start mission**. During the run: Pause, Resume, Skip, Cancel. Clicks on the map now add to the
   queue, and **Apply queue changes** sends the new order.
5. The built-in scenario *Two waypoint missions* runs one mission on each robot.

## 8. Later hardware

`WaypointMission` decides order and state; `go_to` decides velocity. On Jaafar's Raspberry Pi the
`go_to` call can become a Nav2 `NavigateToPose` goal per waypoint (or `FollowWaypoints`), with
"reached" taken from the goal result instead of the 0.05 m check. Arrival tolerance on real
hardware is `TBD` and must be measured. The mission commands are a simulator extension until O-15
is decided, and are never sent to a physical robot before then.

## 9. Limits

- Free-space motion: no obstacles or path planning between waypoints.
- At most 50 waypoints per mission.
- Missions are not part of the scenario editor; built-in scenarios may contain `MISSION_START`.
- Drag and drop uses the browser's own drag events and needs a mouse; ↑ and ↓ always work.

## 10. Screens

Real captures from the end-to-end test, simulation at 2x.

![Two missions running](screenshots/waypoint-mission.png)
![Jaafar mission completed](screenshots/waypoint-mission-complete.png)
