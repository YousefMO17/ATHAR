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
| `tests/test_message_contracts.py` | CR-02, plus the contract part of CR-03, SR-01, SR-06, OR-02 | 36 passed, 2026-12-14, locally on Windows and in CI on Windows and Ubuntu, Python 3.12 |

CI (`.github/workflows/ci.yml`) runs them on every pull request and on pushes to `main`.

The contract tests check message **shape** only. Behaviour such as rejecting an expired command is
not implemented and is tested from P2.

## Research experiments (designed later, P11–P16)
Comparisons: one robot or two; mode A or B (then C); fixed or adaptive; local or ground-station
mapping; connected or interrupted. Same recorded scenes for every communication mode. Report
bytes per link with geometry, metadata, fallback and retransmissions, together with map quality,
because fewer bytes with a worse map is not an improvement. State sample size and spread.
