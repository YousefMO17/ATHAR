# Scout sortie lifecycle (ATH-401)

Status: **Simulation verified**. Everything here runs on virtual robots. Wake contacts, lock, bay
sensor, power rails and storage are simulated. No hardware exists yet; pins, voltages and circuits
are **TBD** and are not chosen here.

## 1. What a sortie is

Jaafar (R01) carries Sfaroot (R02) in a rear bay. When Jaafar cannot go further (a narrow passage, a
difficult area), it wakes Sfaroot, lets it out through the rear hatch, gives it a waypoint mission,
recalls it, docks it, waits until Sfaroot has saved its data, and lets it switch itself off. Jaafar
owns every step (ARCHITECTURE 4.1). The dashboard only asks Jaafar.

| Diagram | File |
|---|---|
| Sortie state machine | [athar_sortie_states.drawio](diagrams/athar_sortie_states.drawio) |
| Full sortie, message sequence | [athar_sortie_sequence.drawio](diagrams/athar_sortie_sequence.drawio) |

## 2. Two profiles (D-36, proposed)

| | Engineering Lab | Operational Rescue |
|---|---|---|
| Sfaroot at start | Powered, independent | Locked in Jaafar's bay, **powered off** |
| Who gives Sfaroot a mission | GS or Jaafar | Jaafar only (GS `MISSION_START` to R02 is refused) |
| GS driving of Sfaroot | Allowed (D-31) | Only while Sfaroot is out exploring; GS `STOP` always |
| Sfaroot's "free" state | READY | EXPLORING |
| Scenarios | `stationary` and all earlier ones | `rescue_docked` (default), `rescue_carry`, `rescue_narrow_passage`, `rescue_boot_failure`, `rescue_docking_failure` |

The profile belongs to the experiment (`SimConfig.sortie.profile`). Switching profiles starts a new
experiment, with confirmation, from Scout Operations or the Simulation Lab.

## 3. States

Jaafar's sortie states are the ARCHITECTURE 4.1 names, published unchanged in v1 `state.sortie`
(D-37). The finer `stage` and the dock contacts are in `sim.sortie`.

| State | Stages | Leaves when | Timeout (default) |
|---|---|---|---|
| DOCKED_OFF | docked_off | operator or scenario asks for a wake-up | none |
| WAKING | wake_pulse, booting, connecting | Sfaroot reports READY over MQTT with a new session | 90 s per stage, 2 retries of the pulse; MQTT connect 10 s (wall clock) |
| PREPARING | ready | deploy (operator, or automatically when a prepared mission says so) | 60 s, then an orderly shutdown (D-42) |
| DEPLOYING | deploying | Sfaroot acknowledges completion **and** the bay sensor no longer sees it | 60 s |
| COOPERATING | exploring | recall (operator, or automatic when the mission completes) | none |
| RENDEZVOUS | return_requested, returning | Sfaroot reports DOCKING | 300 s |
| RECOVERING | docking | bay sensor confirms Sfaroot in place, lock engaged | 120 s |
| SECURED | docked | Sfaroot reports SECURED (motors disabled under the lock) | 10 s |
| SYNCING | saving | Sfaroot acknowledges `SCOUT_SHUTDOWN` completed: its record is saved | 30 s |
| POWERING_DOWN | shutting_down | HALT_OK raised, then power good drops | 60 s |

Fault states: `SORTIE_ABORTED` (wake, boot, connect or deploy failed; Sfaroot stays locked),
`MECH_FAULT` (bay sensor disagrees with Sfaroot), `R02_UNRECOVERED` (no return in time),
`SYNC_INCOMPLETE` (save failed; Sfaroot stays powered and keeps its data), `POWER_FAULT` (no
HALT_OK; power is not cut blindly). A fault ends only by an explicit operator acknowledgement. If
Sfaroot is still powered in the bay, the acknowledgement is an explicit power cut (I-7), logged as
`SCOUT_POWER_CUT`. It is refused while Sfaroot is powered outside the bay.

Sfaroot's own states are the ARCHITECTURE 4.2 names: BOOTING, SELF_CHECK, READY, DEPLOYING,
EXPLORING, RETURNING, DOCKING, SECURED, SYNCING, HALTING. In Rescue it becomes READY only after its
self check **and** its MQTT connection.

## 4. Power and wake-up abstraction

A fully powered-off controller cannot receive anything, so the wake-up **never** depends on MQTT
(spec, D-41). The model has two sides:

| Contact (ARCHITECTURE 5) | Driven by | Meaning in the simulator |
|---|---|---|
| WAKE | Jaafar | a pulse of `wake_pulse_s` (0.2 s) that closes Sfaroot's power rail |
| PWR_HOLD → power good | Sfaroot | Sfaroot keeps its own rail on once it has started |
| BOOT_OK (proposed, D-42) | Sfaroot | self check finished |
| HALT_OK | Sfaroot | data saved, ready to release the rail |
| Lock | Jaafar | holds Sfaroot; while engaged Sfaroot's motors stay disabled (I-4) |
| Bay sensor | Jaafar | Sfaroot within `dock_tolerance_m` (0.10 m) and `dock_tolerance_deg` (10°) of the bay pose |

`simulation/dock.py` computes these between the two robot processes once per step batch (D-38).
While the lock is engaged, a docked Sfaroot is carried: its body takes Jaafar's pose. A powered-off
Sfaroot runs no agent, has no MQTT client and publishes nothing. The dashboard draws it inside Jaafar
from **Jaafar's** pose telemetry.

**Deep sleep vs full power-off.** An ESP32 in deep sleep keeps its RTC domain powered and can be
woken by a GPIO level. A fully powered-off board needs its supply switched on by external circuitry,
for example a latching switch that the WAKE pulse sets and PWR_HOLD then holds. The simulator models
the second, stricter case. Either way it is a hardware design task (pins, voltages, components,
protection: **TBD**). Applying an arbitrary pulse to an unpowered ESP32 is **not** a wake-up method.
A Raspberry Pi on Jaafar would drive WAKE and read the other contacts through GPIO or the drive
ESP32. That too is TBD.

## 5. Geometry and motion (simulation only)

- Bay: Jaafar's centre, same heading (placeholder geometry until the bay is designed).
- Exit and docking approach point: `deploy_distance_m` (1.0 m) straight behind Jaafar. Sfaroot
  reverses straight out at `hatch_speed_mps` (0.2 m/s).
- Return: to the approach point with Sfaroot's planner, turn to the bay heading, straight in slowly.
  It goes to **Jaafar's bay pose at the time of the recall**, never to old deployment coordinates.
- Docking approach (since 2026-12-19): the configured distance (1.0 m) behind the bay if, on
  Jaafar's own map, Sfaroot's planner can stand there and its body fits (2 cm to spare) all along the
  straight leg into the hatch; else the farthest shorter distance, in 5 cm steps down to 0.5 m, that
  does (`SCOUT_APPROACH_SHORTENED`). Jaafar never stops exactly where it deployed Sfaroot; on floor
  43378 it stopped 4 cm and 3° off, which put the fixed 1 m point in a wall (Sfaroot then stood still
  until R02_UNRECOVERED). If no distance fits, `SCOUT_APPROACH_UNCLEAR` is reported.
- If the exact approach point cannot be reached (a wall corner on the last few centimetres) but
  Sfaroot is within 0.3 m of it and its body fits every 5 cm of the straight line into the bay on its
  own map, it lines up and docks from there (`SCOUT_DOCKING_FROM_HERE`).
- Otherwise, if Sfaroot cannot reach the approach, it reports `SCOUT_RETURN_BLOCKED` with the reason
  at once, answers the recall as failed and holds where it is; it never stands still in silence.
- Jaafar is stationary during deployment and from the recall to the end of docking (D-61, which
  supersedes D-39). While Sfaroot explores (COOPERATING) Jaafar may drive. A recall starts only once
  Jaafar is stationary; an automatic recall waits (`SCOUT_RECALL_WAITING`). The bay therefore
  does not move between the recall and the end of docking.
- Leaving the hatch and the last straight leg into the bay are free-space simulator motions; the
  return to the approach point uses Sfaroot's planner and local guard on its own map.

## 6. Authority and interlocks

- Only R01 may send `SCOUT_*`: Sfaroot itself refuses them from anyone else, including GS. In the
  broker ACL, R01 is the only robot that may publish to R02's command topic and the only identity
  besides GS that may publish the sortie topics (GS has read-write on the mission tree, as before).
  Sfaroot cannot command Jaafar.
- An orderly shutdown (`SCOUT_SHUTDOWN`) is sent only with Sfaroot in the bay, confirmed by the bay
  sensor, and the lock engaged (D-42 as accepted). Otherwise `SCOUT_SHUTDOWN_REFUSED` is logged and the
  sortie goes to MECH_FAULT; the scout is never shut down outside a safely recoverable state.
- Deploy requires PREPARING, Sfaroot READY over MQTT, Jaafar stationary (I-2), the bay sensor and the
  lock confirming Sfaroot in place, and an exit point inside the operating area.
- Movement commands are never sent to a powered-off scout. Core refuses them before publishing.
- STOP and link loss cancel a deploy or return motion where it is. Nothing resumes by itself (D-30,
  D-40). An unanswered or refused recall is reported (`SCOUT_RECALL_FAILED`) and the sortie returns
  to COOPERATING.
- Software STOP is not a physical emergency stop.

## 7. Expected offline

A docked, powered-off Sfaroot is a **healthy** state in Rescue (`expected_off`):

- the Robot card shows "Docked, powered off"; Diagnostics, Broker and Network show "Off, docked
  (expected)" instead of a failure;
- link probes involving R02 are suspended (`not_applicable`), not counted as unanswered;
- Communication Lab requests to or from R02 are refused with the reason.

In the Engineering Lab a powered-off robot is still a measurable failure (requests time out).

## 8. Data saving: what ATH-401 does and does not do

On `SCOUT_SHUTDOWN` Sfaroot writes one JSON record per sortie to
`<data dir>/robots/R02/sorties/<sortie_id>.json`, atomically (write, fsync, rename), and only then
acknowledges completion and raises HALT_OK. If the write fails, it acknowledges `failed`, stays
powered and keeps its data, and Jaafar enters `SYNC_INCOMPLETE`. The operator can retry.

**Not in ATH-401** (approved later stages):

- the durable offline buffer and replay: ATH-301;
- the transfer of Sfaroot's data to Jaafar and persistent mission history are now ATH-303, see [DATA_SYNC](DATA_SYNC.md);
- the dashboard views and visual upgrade: ATH-402.

An MQTT PUBACK is never treated as proof that data was stored.

## 9. Operator surfaces

**Scout Operations** page: state and reason, every dock contact, a timeline of only the stages Jaafar
has reported, controls disabled with Jaafar's reason, mission preparation on the map (kept on Jaafar
until deployment), simulated sortie faults, and lifecycle events. The REST API is
`POST /api/sortie/{prepare|clear_plan|wake|deploy|recall|shutdown|acknowledge}` and
`PUT /api/sortie/faults`. STOP ALL is unchanged.

## 10. Simulated failures

`SortieFaults`: `wake_no_response`, `boot_hangs`, `mqtt_refused`, `dock_sensor_fails`,
`storage_fails`, `halt_missing`. They are labelled simulated everywhere and cleared by a new
experiment unless the scenario sets them.

## 11. Known limitations

- Wall-clock timeouts (MQTT ack 3 s, connect 10 s) and simulated-time timeouts are mixed by design;
  at high simulation speed a simulated timeout can pass before a wall-clock one.
- The dock contacts are exchanged between step batches (at most 20 ticks in Rescue), so a contact
  change is seen up to one batch late.
- Bay geometry, hatch, lock and sensor tolerances are placeholders, not measurements.
- ARCHITECTURE 4.2 "continue then return" on link loss is not implemented (D-40).
