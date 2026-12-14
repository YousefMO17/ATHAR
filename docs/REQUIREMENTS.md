# ATHAR — System Requirements

Priority: **M** = required for the MVP, **S** = required for the full system, **O** = optional.
Verification: **T** software test, **Sim** simulation, **HW** physical test, **R** review.
All requirements are Proposed. `TBD` values need hardware data and must not be guessed.
Numbers marked † are initial targets chosen for testing, not measured results.

## Functional

| ID | Requirement | Pri | Verify |
|---|---|---|---|
| FR-01 | Each robot has a unique identity carried in every message | M | T |
| FR-02 | Both robots report pose, speed, battery, state and link status at independently configurable rates | M | Sim |
| FR-03 | The sortie lifecycle follows ARCHITECTURE §4, including fault states, timeouts and bounded retries | M | Sim |
| FR-04 | Invalid state transitions are rejected and logged | M | T |
| FR-05 | Jaafar assigns exploration zones, limits, fallback point and return deadline; Sfaroot acknowledges before departure | M | Sim |
| FR-06 | Each robot moves independently | M | Sim, later HW |
| FR-07 | Rendezvous selection considers reachability, localisation confidence and battery, not the geometric midpoint | S | Sim |
| FR-08 | Docking alignment uses a visual marker or equivalent plus mechanical guidance | S | HW |
| FR-09 | Each robot localises and avoids obstacles locally | S | Sim, HW |
| FR-10 | Maps distinguish observed, unknown, blocked and per-robot traversable space, and record which robot observed what | S | Sim |
| FR-11 | The lifecycle can repeat within one mission | S | Sim |

## Communication and data

| ID | Requirement | Pri | Verify |
|---|---|---|---|
| CR-01 | Robot-to-robot communication works with no Internet | M | T |
| CR-02 | All messages validate against a versioned schema; invalid ones are rejected and counted | M | T |
| CR-03 | Commands carry TTL, session ID and sequence; stale, duplicate and old-session commands are never executed | M | T |
| CR-04 | Commands receive explicit application acknowledgement and execution status | M | T |
| CR-05 | Critical events and required files survive link loss and process restart | M | T |
| CR-06 | Buffers are bounded, with a defined discard policy per data class | M | T |
| CR-07 | Retries use bounded exponential backoff with jitter | M | T |
| CR-08 | Final sync compares a manifest, transfers only missing files and verifies size and SHA-256 | M | T |
| CR-09 | Source data is kept until the receiver confirms verified persistence | M | T |
| CR-10 | Sequence gaps, duplicates, throughput, latency and transmitted bytes are measured per stream and link | M | T |
| CR-11 | Historical replay is rate-limited and marked as replayed | S | T |
| CR-12 | Policy engine adapts across good, limited, poor and disconnected modes with hysteresis | S | Sim |

## Semantic communication

| ID | Requirement | Pri | Verify |
|---|---|---|---|
| SR-01 | Modes A and B run on the same input set with identical depth and pose | M | T |
| SR-02 | Byte accounting includes geometry, metadata, class map, fallback images and retransmissions | M | T |
| SR-03 | Mask encoding is lossless: decoded class IDs equal the input | M | T |
| SR-04 | Synthetic masks are labelled synthetic in metadata and reports | M | T |
| SR-05 | Mode C has an interface and returns "not available" without a trained codec | S | T |
| SR-06 | RGB fallback triggers on configurable conditions and is counted | S | T |

## Safety

| ID | Requirement | Pri | Verify |
|---|---|---|---|
| SF-01 | Physical emergency stop on Jaafar removes motor power without software (Sfaroot: O-13) | S | HW |
| SF-02 | Motors stop when no valid motion command arrives within a timeout (500 ms†) | M | Sim, later HW |
| SF-03 | Interlocks I-1 to I-8 hold in every state | M | T, later HW |
| SF-04 | Transport lock holds without electrical power | S | HW |
| SF-05 | Loss of broker, Linux computer, ground station or cloud does not cause motion | M | Sim, later HW |
| SF-06 | Invalid localisation leads to a stop with data preserved | S | Sim |

## Operator, security and operations

| ID | Requirement | Pri | Verify |
|---|---|---|---|
| OR-01 | Dashboard shows both robots, lifecycle, link quality, sync progress and data age | M | Sim |
| OR-02 | Simulated, physical, replayed and disconnected data are visibly distinct | M | T, R |
| OR-03 | Operator commands are authenticated, authorised, validated and audited | S | T |
| OR-04 | Broker rejects anonymous clients; each robot can use only its own topics | M | T |
| OR-05 | No secrets in Git | M | R |
| OR-06 | A clean checkout runs the MVP from documented commands | M | T |
| OR-07 | Scenarios are deterministic for a given seed | M | T |

## Physical (targets unknown)

| ID | Requirement | Value |
|---|---|---|
| PH-01 | Total mass, Jaafar with Sfaroot docked | TBD |
| PH-02 | Sfaroot envelope and mass | TBD |
| PH-03 | Obstacle height and slope, each robot | TBD |
| PH-04 | Narrowest passage for Sfaroot | TBD |
| PH-05 | Mission and sortie duration | TBD |
| PH-06 | Link 1 usable range, line of sight and through walls | TBD, measure |
| PH-07 | Budget | TBD |
| PH-08 | Competition size, weight and wireless limits | TBD, O-06 |
