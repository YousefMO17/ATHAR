# Simulated exploration and LOCAL autonomy (ATH-502)

Status: **Simulation verified** (real robot processes over the ATHAR Mosquitto broker, see
`tests/test_exploration.py`). This is simulated exploration and mapping with known poses. It is
**not** SLAM, uses no physical sensor and says nothing about a physical robot.

## What each part knows

| Part | Sees the ground truth? | Uses |
|---|---|---|
| `simulation/world.py`, `simulation/sensors.py` | Yes | Collision, ray casting |
| Robot (`robotics/`, `mapping/occupancy.py`) | **No** | Its own map: range readings (bearing, range, hit) and peer patches |
| ATHAR Core evaluation (`backend/exploration.py`) | Yes, engineer view only | Coverage and accuracy figures; never sent to a robot |

A static test keeps `robotics/` from importing `simulation/`.

## Modes

- **LOCAL - KNOWN MAP**: each robot plans on the imported floor plan. Its sensor only marks what has
  been seen, so exploration still means "go and look".
- **LOCAL - UNKNOWN ENVIRONMENT**: each robot starts with an all-unknown map. Free is marked only
  along rays, occupied only at hits, and unknown is never treated as free for planning.

The sensor assumptions (D-50) are config values: Jaafar 720 rays to 5 m, Sfaroot 720 rays to 3.5 m,
one 360° scan every 0.5 s of simulated time. A docked scout sees nothing.

## Frontier exploration (`robotics/explore.py`, `Explorer`)

1. A frontier is a seen free cell next to space that is neither seen nor known to be occupied.
   One-cell gaps between rays are closed first.
2. Frontier cells are grouped into clusters (at least 6 cells).
3. For each cluster the robot looks for the reachable cell nearest the cluster, within 2.5 m, on
   its own footprint's free space. That cell is the viewpoint.
4. The robot drives to the nearest viewpoint with its planner. When it arrives, what is no longer a
   frontier is done. If at least 6 cells of the cluster are still a frontier (an occluded or grazing
   view), the robot tries another viewpoint at least 0.3 m from the used one. After 3 viewpoints, or
   when no other viewpoint exists, the cluster is **set aside as not observable**, and counted.
   A cluster is also set aside when the path is lost or 90 s pass. This way exploration always ends.
   (Until 2026-12-19 a cluster was dropped at the first look; on large Swiss Dwellings floors whole
   rooms stayed unseen behind such frontiers.)
5. When no viewpoint is left, the robot reports what it visited and what it set aside: "no
   reachable frontier left; N viewpoints visited, M frontiers set aside as not observable with this
   footprint". If the battery runs low it stops early and says so instead.

## Jaafar's LOCAL autonomy (`Autonomy`)

```
EXPLORING ──(scout-only frontier tried)──> deploy: WAKING → DEPLOYING → COOPERATING
    │                                               │ (Jaafar may drive again, D-51)
    └──(own exploration over)──> RETURNING ──> AT_RENDEZVOUS ──(scout done)──> WAITING_FOR_SCOUT
                                                    recall → dock → sync → power down → COMPLETED
```

**Deploy decision (D-52).** Jaafar checks its own map for frontiers that Sfaroot's footprint can
reach and that Jaafar cannot observe. It never uses a timer.

- While Jaafar is still exploring, only frontiers it has already tried count.
- When its own exploration ends, any such region counts.
- Jaafar then prepares the scout mission and sets auto-deploy. The mission is a viewpoint with
  `explore {radius_m: null}` (every frontier Sfaroot can reach), then the approach point behind the
  bay. Until 2026-12-19 Sfaroot explored only within 8 m of its viewpoint, which left the rooms of
  large floors unexplored (66% on floor 43378). What ends its exploration now is the real limit:
  nothing reachable left, low battery, the guard, or an operator.
- A frontier counts as "tried by Jaafar" once Jaafar has looked at it and it stayed, even while its
  explorer tries other viewpoints.
- If the decision comes at the end of Jaafar's exploration and its rear hatch faces a wall there,
  Jaafar turns in place (it is a disc) to the heading with the most room behind it for Sfaroot, then
  deploys. Before 2026-12-19 it gave up and reported INCOMPLETE. If no heading is clear, the reason
  says so.
- Jaafar wakes the scout over the dock contact. It does not send an MQTT command to a powered-off
  scout.

**Rendezvous.** Version 1 is Jaafar's pose at the decision, checked so that the rear hatch exit is
clear for Sfaroot's footprint. If Jaafar cannot get back to it, a new version is set where Jaafar is,
and the reason is reported. Sfaroot's recall always goes to Jaafar's current bay, so the new version
needs no new route. The rendezvous is never moved silently.

**Meeting.** Recovery starts only when Jaafar is stopped at the rendezvous, aligned with its deploy
heading, and Sfaroot has finished its region. Either robot may arrive first. If Sfaroot finishes
first, it waits. If the sortie moves on by itself, Jaafar stays stopped until it ends.

**Abort.** Cancelling the exploring mission ends autonomy as ABORTED. If Sfaroot is out, it is
recalled, docked and synchronised. A pause holds both the mission and autonomy. Nothing resumes by
itself after a reconnection.

**Never fake completion. Waypoints reached is not exploration finished.**
- COMPLETED needs both robots' explorers to have ended with "no reachable frontier left" on their own
  maps (Sfaroot's account comes in its mission report, the reason of its explore waypoint), and, if a
  sortie ran, Sfaroot docked, synchronised and powered off.
- INCOMPLETE says what was left. For example: regions only Sfaroot could reach, with no deployment
  allowed; an exploration that stopped early (battery); a scout mission that failed before its
  exploration finished; a return that failed; a sortie that ended in a fault.
- A scout mission that fails only on a waypoint after its exploration finished (for example the RV1
  meeting point) is not an unfinished region: Sfaroot is recalled from where it is, and the reason
  says that a later waypoint failed.
- The final reason always carries both robots' exploration summaries, including the number of
  frontiers each set aside as not observable with its footprint. Never ground truth.
- If Sfaroot's return fails (it cannot reach the docking approach), it reports this at once
  (`SCOUT_RETURN_BLOCKED`) and holds where it is; autonomy ends INCOMPLETE with that reason and the
  sortie stays open for an operator recall. It never waits in silence for the 300 s timeout.

## Sharing maps (D-53)

Every second each robot sends a `sim.map.update` patch. It holds only what its own sensor saw since
the last patch. A new peer session gets a full patch. Peers merge cells they have not seen
themselves. ATHAR Core keeps one map per robot plus the combined map, and the dashboard shows
whichever is selected.

## Local guard (D-54)

Before each forward step, the robot checks every grid cell its path crosses up to 0.15 m ahead, on
its own map. It uses the same chamfer clearance as the simulator's contact rule, computed on a small
window of its own map; cells it has not seen count as walls. It does not move where that clearance
is below its footprint radius and no larger than where it stands.

After a stop:

1. the robot first moves to the roomiest point within 0.15 m that it can reach without getting
   closer to anything;
2. then it plans again;
3. if the guard keeps blocking for 20 s, the target is reported blocked, with the reason.

Path vertices are followed within 0.08 m.

The guard was revised twice after defects found in testing:

- **ATH-402:** a door-jamb contact and a stall.
- **ATH-407:** a property test over 40,000 poses found steps the guard allowed and the simulated
  body refused (straight-line versus chamfer distance, and 5 cm sampling). Separately, Sfaroot
  stalled 14 cm off the centre of the 0.45 m opening.

It is a software check, not a bumper and not a safety function.

## Evaluation (engineer only)

The evaluation is measured against the simulator's ground truth. For Jaafar only, Sfaroot only and
the combined map it shows:

- covered floor and coverage, over the floor reachable by the smaller footprint;
- cell accuracy: free cells marked on a wall, and walls marked on free floor;
- rooms at least half seen;
- bytes shared.

A value that cannot be measured is shown as unavailable. Ground truth appears on the dashboard
only through "Reveal ground truth (engineer)". In UNKNOWN mode the floor plan is hidden unless it
is revealed.

## Results from the tests (simulation)

Each test run is checked: no collision, no free cell on a wall, and the sortie closed when a
scout was used. Example run on Apartment A-01, UNKNOWN mode:

| Layer | Covered | Coverage | Cell accuracy |
|---|---|---|---|
| Jaafar only | 80.7 m² | 95.1% | 100% |
| Sfaroot only | 28.3 m² | 33.4% | 100% |
| Combined | 84.5 m² | 99.6% | 100% |

These figures are from one simulated run with assumed sensor and footprint values. They are not a
benchmark.

## Limits

- Poses are exact: there is no localisation, drift or loop closure.
- The sensor model has no noise, reflections or glass.
- The sensor is 2D: no ceiling, stairs or height.
- Jaafar sends at most one sortie per autonomy run.
- The dashboard's Start, Pause and Abort are operator controls. Exploration itself runs on the
  robots.
