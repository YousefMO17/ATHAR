# ATHAR — End-to-End MVP Definition

**One sentence:** two simulated robots, running as separate processes over a real MQTT broker and
a real file transfer, complete one full deploy–explore–recover sortie, survive a link failure
without losing required data, and show it live on a dashboard clearly marked as simulated.

The MVP is a **software** result. Passing it earns "Software verified" or "Simulation verified",
never "Hardware verified".

## Included
- Jaafar and Sfaroot agents as separate processes, using the v1 message contracts.
- Authenticated MQTT 5 broker with per-robot access rules.
- Commands with acknowledgement, TTL, session and duplicate protection.
- Full lifecycle of ARCHITECTURE §4 for one sortie, with fault injection.
- Durable store, resumable file transfer, manifest-based final sync.
- Minimal dashboard: both robots, lifecycle, link, sync, data age, source label.
- Modes A and B serialised and byte-counted on labelled fixtures.

## Excluded
Physical robots, firmware on a device, Gazebo, SLAM, 3D maps, real navigation, mode C, adaptive
policy, AWS, and any claim about accuracy, range or bandwidth saving in real conditions.

## Acceptance tests

Targets marked † are initial engineering targets, not results.

| ID | Scenario | Pass condition |
|---|---|---|
| MVP-01 | Nominal sortie, fixed seed | All states visited in the specified order; ends `DOCKED_OFF`; repeated with the same seed gives the same state sequence |
| MVP-02 | Link 1 cut for 60 s during exploration | Sfaroot follows its contingency; after reconnect all critical events and required files arrive exactly once in Jaafar's store |
| MVP-03 | Command delayed across a reconnect | Rejected with `wrong_session`; no state or motion change |
| MVP-04 | Duplicate command | Executed once, acknowledged twice |
| MVP-05 | Corrupted file during sync | Checksum mismatch detected, re-sent, then verified |
| MVP-06 | Sync cannot finish | `SYNC_INCOMPLETE`; source files still present on Sfaroot |
| MVP-07 | Sfaroot process killed and restarted during exploration | Durable data survives; motors stay disabled until a new authorised command |
| MVP-08 | Docking fails three times | `MECH_FAULT`, both simulated drives disabled, no endless retry |
| MVP-09 | Sfaroot never wakes | `SORTIE_ABORTED` after bounded retries |
| MVP-10 | Anonymous client, and Sfaroot credentials publishing a command | Both refused by the broker |
| MVP-11 | No Internet, no ground station | Sortie still completes |
| MVP-12 | Modes A and B on the same 20+ frames† | Report bytes per frame per mode and link, including depth and metadata; mask decodes losslessly; input labelled synthetic or AI-team |
| MVP-13 | Dashboard during MVP-02 | Shows `SIMULATED`, data age rising, disconnected state, then recovery |
| MVP-14 | Clean checkout on the laptop | Documented commands start the system and run the test suite |

Mode B is **not** required to be smaller than mode A. The MVP measures; it does not presume the answer.
