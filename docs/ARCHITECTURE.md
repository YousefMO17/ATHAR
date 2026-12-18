# ATHAR — System Architecture

Decisions D-05 to D-16 are **Accepted**; the rest of this design is **Proposed**. The virtual
robots, ATHAR Core and dashboard exist (ATH-101, [SIMULATOR_AND_DASHBOARD.md](SIMULATOR_AND_DASHBOARD.md));
everything involving a network, lifecycle or hardware does not. Editable diagram:
[diagrams/athar_architecture.drawio](diagrams/athar_architecture.drawio) (open in draw.io).
Decision and open-question IDs (`D-`, `O-`) refer to [DECISIONS.md](DECISIONS.md).

## 1. Layers

| Layer | Runs on | Responsible for | If it fails |
|---|---|---|---|
| L0 Hardware safety | Physical E-stop, fuses, BMS, drivers | Cutting motor power | — |
| L1 Real-time control | ESP32 on each robot | Motor PID, encoders, limits, interlocks, command watchdog | Motors disabled |
| L2 Robot autonomy | Linux computer on each robot | Localisation, navigation, lifecycle, local storage | L1 watchdog stops the robot |
| L3 Mission coordination | Jaafar | Broker, mission manager, aggregation, rendezvous | Sfaroot follows its agreed contingency plan |
| L4 Operator | Ground station | Dashboard, database, heavy mapping | Robots continue locally |
| L5 Cloud (optional) | AWS | Archive, remote view, optional compute | No mission effect |

A layer may depend on layers below it, never on layers above it for safety.

## 2. Data flow

```
Sfaroot sensors -> R02 agent -> [durable store] --Link 1 (Wi-Fi)--> Jaafar broker / file receiver
                                                                      |
Jaafar sensors  -> R01 agent -> AI adapter -> semantic transport -----+-> Jaafar store
                                                                      |
                                          Link 2 (separate interface) v
                                      Ground station: ingest -> DB / files -> dashboard, mapping
                                                                      |
                                                                      v optional
                                                                     AWS
```

### Links

| | Link 1: R02 to R01 | Link 2: R01 to ground station or cloud |
|---|---|---|
| Bearer | Jaafar access point, 192.168.50.0/24 (example) | Separate network interface |
| Internet | Not required | Only for cloud |
| Small messages | MQTT 5 | MQTT 5 through a broker bridge |
| Bulk data | HTTP with resumable, checksummed upload | Same protocol |
| Semantic saving | Only if segmentation runs on Sfaroot | Yes, if segmentation runs on Jaafar |

**Perception deployment (D-62, owner 2026-12-18).** The AI team's final perception model runs on
the Raspberry Pi hardware, not on the ground-station laptop. Until hardware integration, ATHAR's
simulated classifier stands in for it behind the same model-independent interface
(`ai_interfaces/`), and every observation says whether it is `simulated` or `hardware`. SCTNet
deployment and hardware inference verification are **Deferred** to hardware integration;
ATHAR Command Center does not depend on SCTNet.

**Consequence for the research question.** If SCTNet runs on Jaafar, Sfaroot still sends images
over Link 1, so the semantic saving appears on Link 2 only. Reports must state results per link.

## 3. Components

| Component | Location | Repository path | Phase |
|---|---|---|---|
| Robot agent (telemetry, commands, lifecycle) | Both robots, or simulator | `robotics/`, `simulation/` | Simulated since ATH-101 |
| Mission manager | Jaafar | `robotics/` | P4 |
| Message contracts | Shared | `communication/schemas/` | P0 |
| MQTT broker | Jaafar | `infrastructure/` | P2 |
| Durable store and sync | Both robots | `communication/` | P3 |
| Semantic transport, modes A, B, C | Jaafar | `communication/` | P11 |
| AI adapter | Jaafar or ground station | `ai_interfaces/` | P11 |
| Policy engine | Jaafar | `communication/` | P12 |
| Ingest API and database | Ground station | `backend/` | P3 |
| ATHAR Core and dashboard | Ground station | `backend/`, `dashboard/` | Since ATH-101 |
| Motor and safety firmware | ESP32 | `firmware/` | P5 |
| Mapping | Open, O-01 | `mapping/` | P10 |

The simulator and the real robots use **the same contracts and the same agent code**; only the
hardware adapter differs. That is what lets software verified in simulation be reused later.

## 4. Sortie lifecycle

One sortie is one deploy–explore–recover cycle. Jaafar's mission manager owns the sortie state.
Sfaroot owns its own robot state and can always refuse or stop. Timeouts are configuration
values: defaults below are **starting points for simulation**, not measured hardware figures.

### 4.1 Sortie state machine (Jaafar)

| State | Entered when | Leaves to, on condition | Timeout | On timeout or failure |
|---|---|---|---|---|
| `DOCKED_OFF` | Start, or sortie closed | `WAKING`: scout needed, Jaafar healthy | — | — |
| `WAKING` | Wake line asserted | `PREPARING`: R02 connected with a new session | 90 s | Retry twice, then `SORTIE_ABORTED` |
| `PREPARING` | R02 online | `DEPLOYING`: R02 `READY`, plan and fallback acknowledged, R01 stationary | 60 s | `SORTIE_ABORTED` |
| `DEPLOYING` | Lock released, lift lowering | `COOPERATING`: platform down, R02 clear of platform | 60 s | `MECH_FAULT` |
| `COOPERATING` | R02 clear | `RENDEZVOUS`: work finished, battery reserve, deadline or operator recall | Return deadline | `RENDEZVOUS` |
| `RENDEZVOUS` | Recall issued or fallback active | `RECOVERING`: both at the point, R01 stationary, marker visible | 300 s | One replan, then `R02_UNRECOVERED` |
| `RECOVERING` | Docking approach | `SECURED`: on platform, lifted, lock sensor confirmed | 120 s | Three approach attempts, then `MECH_FAULT` |
| `SECURED` | Lock confirmed | `SYNCING`: R02 motors confirmed disabled | 10 s | `MECH_FAULT` |
| `SYNCING` | Manifest requested | `POWERING_DOWN`: all required files verified and stored on R01 | 300 s | `SYNC_INCOMPLETE` |
| `POWERING_DOWN` | Shutdown commanded | `DOCKED_OFF`: hardware halt signal, then power removed | 60 s | `POWER_FAULT` |

Fault states, all requiring an explicit operator or policy decision to leave:

| State | Meaning | Safe behaviour |
|---|---|---|
| `SORTIE_ABORTED` | R02 never became ready | R02 stays locked; Jaafar may continue alone |
| `MECH_FAULT` | Lift, lock or platform problem | Both robots' drive motors disabled, lift stopped, manual procedure |
| `R02_UNRECOVERED` | R02 cannot return or be reached | R02 stopped with data kept; last known pose recorded |
| `SYNC_INCOMPLETE` | Required files missing or corrupt | **Source data kept**, R02 not marked clean, failure reported |
| `POWER_FAULT` | No halt confirmation | Report; do not blindly cut power to a running Linux system |

### 4.2 Robot state machine (Sfaroot)

`OFF` → `BOOTING` → `SELF_CHECK` → `READY` → `DEPLOYING` → `EXPLORING` → `RETURNING` →
`DOCKING` → `SECURED` → `SYNCING` → `HALTING` → `OFF`

From any powered state: `SAFE_STOP` (motors disabled, data kept) and `FAULT`.
Link loss is a **flag, not a state**, because behaviour depends on the state it occurs in:

| State when the link drops | Behaviour |
|---|---|
| `READY`, `DEPLOYING`, `DOCKING` | Stop, wait for a new session |
| `EXPLORING` | Continue inside the assigned zone until the agreed contingency time, then `RETURNING` |
| `RETURNING` | Continue to the agreed fallback point while localisation is valid |
| Any, with localisation invalid | `SAFE_STOP`, preserve data |

**Current simulation policy (D-30, D-40, accepted 2026-12-18):** on link loss the robot stops
manual movement and Go To and pauses a running mission, and nothing resumes by itself when the
link returns. The table above is the hardware target; autonomous recovery and return are to be
re-evaluated during hardware integration.

### 4.2.1 Cooperative sortie (D-61, owner ruling 2026-12-18)

Jaafar and Sfaroot explore independently and concurrently, then return to an agreed rendezvous
point. Jaafar is stationary during deployment and during the final return and docking, not
during the whole sortie. A recall starts only once Jaafar is stationary. D-39 (Jaafar holds its
position for the whole sortie) is not accepted.

### 4.3 Interlocks (must hold in every state)

| ID | Rule |
|---|---|
| I-1 | Motors are disabled at boot until the state machine enables them |
| I-2 | Lift moves only if R01 is confirmed stationary and its drive is inhibited |
| I-3 | R01 cannot drive unless the platform is raised and locked, or lowered-clear is confirmed with the platform stowed |
| I-4 | R02 motors stay disabled while the lock sensor reads locked |
| I-5 | Lock must hold with no electrical power |
| I-6 | No R02 departure without an acknowledged fallback point and return deadline |
| I-7 | Power is cut only after the hardware halt signal, or by explicit operator override |
| I-8 | E-stop overrides every state and is not cleared by software |

## 5. Power lifecycle concept (Sfaroot)

"Main power off" and "wake over Wi-Fi" are incompatible, so waking must be a hardware signal:

1. Docked: main rail open. Only a low-leakage latch circuit stays connected to R02's battery.
2. Jaafar's ESP32 pulses the isolated `WAKE` dock contact; the latch closes the main rail.
3. R02's ESP32 boots and asserts `PWR_HOLD` to keep the latch closed. Motors stay disabled.
4. After recovery and sync, R02's Linux computer shuts down and raises `HALT_OK` on a GPIO.
5. The ESP32 repeats `HALT_OK` to Jaafar over a **dock contact**, because Wi-Fi is already down,
   then releases `PWR_HOLD`.

The simulation adds a `BOOT_OK` dock contact and a PREPARING timeout that ends in an orderly
shutdown, only while Sfaroot is safely recoverable (in the bay, lock engaged; D-42, accepted for
simulation). Physical dock contacts and their electrical specification are **unverified**.

ESP32 deep sleep is a fallback option: simpler, but the standing current and the companion
computer's rail still need switching. The batteries are never connected to each other directly;
charging, if added, goes through a proper charger. Circuit design and test are P6 work.

## 6. Time

Robots have no Internet and therefore no public NTP. Jaafar is the mission time source and
Sfaroot synchronises to it (chrony proposed). Each message says how trustworthy its clock is
(`time_basis`). Command safety does not rely on clocks alone: see session IDs in
[INTERFACES.md](INTERFACES.md#3-command-safety).

## 7. Known engineering constraints found in P0

| ID | Constraint | Basis | Effect |
|---|---|---|---|
| C-1 | ESP32 has 8 hardware pulse counters; ESP32-S3 has 4 | [ESP-IDF v5.3 `soc_caps.h`](https://github.com/espressif/esp-idf/tree/v5.3/components/soc) | Six quadrature encoders fit the original ESP32's counters, not the S3's |
| C-2 | Six motors need about 24 pins (6 PWM, 6 direction, 12 encoder) before UART, I2C, E-stop, lift, lock and limits | Our pin count; original ESP32 modules expose fewer than 30 usable GPIO, some input-only | One ESP32 is probably not enough for drive **and** lift. Options in O-09 |
| C-3 | AWS IoT Core rejects MQTT payloads over 128 KB | AWS limits page | Images and maps never go through IoT Core |
| C-4 | The Pi 5 workload (camera, navigation, broker, segmentation) has no measurement | — | Benchmark before fixing O-01 and O-05 |
| C-5 | A Wi-Fi access point cannot be emulated faithfully on the laptop | WSL2 virtual network | Simulator impairs traffic in software; real range needs hardware |
| C-6 | A dropped MQTT connection can deliver queued commands late | MQTT persistent sessions | Command topics use clean sessions, no retain, TTL and session ID |

## 8. Security baseline

Per-robot broker credentials, per-robot topic ACLs, TLS on Link 2 and on Link 1 once certificates
are automated, WPA2/WPA3 on the access point, secrets outside Git. Detailed work in P2 and P13.
