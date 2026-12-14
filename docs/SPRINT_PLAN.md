# ATHAR — 30-Day Implementation Plan

Days are relative: **Day 1 is the day P0 is approved**. If that is 2026-12-15, Day 30 is
2027-01-13; move it if it clashes with exams. The plan is an estimate, not a promise.

Priorities: **P1** must ship (MVP), **P2** should ship, **P3** only if ahead.

## Track A — software (with Claude Code)

| Days | Task | Pri | Output | Gate |
|---|---|---|---|---|
| 1–2 | ATH-001, ATH-002 | P1 | P0 corrections, private GitHub remote, CI running the contract tests | CI green |
| 3–7 | P1 simulator | P1 | Two robot processes, motion, battery, faults, seeded scenarios | **G1:** both robots simulated, deterministic |
| 8–10 | P2 networking | P1 | Mosquitto, credentials, access rules, command safety | **G2:** MVP-03, 04, 10 pass |
| 11–14 | P3 buffering and sync | P1 | Durable store, resumable transfer, manifest | **G3:** MVP-02, 05, 06, 07 pass |
| 15–17 | P4 lifecycle | P1 | Sortie state machine, faults, interlocks | **G4:** MVP-01, 08, 09, 11 pass |
| 18–19 | Dashboard slice | P1 | Minimal live view | MVP-13 passes |
| 20–21 | P11 slice | P1 | Modes A and B, byte report | **G5: MVP complete**, MVP-12, 14 pass |
| 22–24 | P5 firmware base | P2 | Hardware abstraction, watchdog, framed protocol, host tests and build | Builds; not flashed |
| 22–24 | P6 concepts | P2 | Lift trade study, power-latch concept, parametric calculation sheet | Owner review |
| 25–28 | P7 bring-up | P3 | Jazzy and Gazebo Harmonic, two simple robot models driving independently | Both move |
| 29–30 | Buffer, evidence, handoff | P1 | Demo recording, report, next plan | Sprint review |

If a gate slips, cut P7 first, then P6 and P5. Never cut G1–G5 tests to save time.

**Not in the sprint:** P8 navigation, P9 docking, P10 SLAM, P12 adaptive communication, full P13,
P14 beyond basic CI, P15 AWS, P16 physical integration.

## Track B — human team, in parallel

This is the **critical path for April 2027**. Hardware cannot wait for P16: ordering, shipping,
printing and rework take calendar time that software effort cannot recover.

| By day | Needed | Unblocks |
|---|---|---|
| 3 | Competition name and rulebook (O-06); backend and dashboard owners (O-12) | Size, weight and radio limits |
| 5 | Budget, mass target, obstacle height, passage width, mission time (O-02) | Motor and battery sizing |
| 10 | Choices O-02, O-03, O-07, O-08, O-09, O-13; first order approved by the owner | Firmware pin map, CAD |
| 18 | AI-team sample frames, class map and export plan (O-05) | Real masks in MVP-12 |
| 24 | Lift mechanism chosen (O-04) | CAD and fabrication |

## After the sprint (outline, to be re-planned on Day 30)

| Period | Focus |
|---|---|
| January–February 2027 | Jaafar chassis and firmware bring-up, Pi 5 benchmark, local navigation, SLAM baseline |
| February–March 2027 | Sfaroot build, dock and lift, rendezvous, adaptive communication |
| March 2027 | Integrated experiments, then **feature freeze about four weeks before the competition** |
| April 2027 | Competition |
| May 2027 | Final experiments, thesis and delivery |

## Main risks

| Risk | Effect | Response |
|---|---|---|
| Hardware ordered late | No physical robot in April | Track B dates above |
| Competition rules conflict with design | Redesign | Get the rulebook by Day 3 |
| Detachable rover and lift take too long | Contribution 2 fails | Fallback: manual docking, automated rendezvous and sync kept |
| Mode B mapping needs RGB features | Weak research result | Test pose-on-robot early; report honestly |
| AI outputs late | Mode B on synthetic data only | Fixtures; report labelled as synthetic |
| Pi 5 overloaded | Poor navigation | Move AI and mapping to the ground station |
| Limited Claude usage | Slower delivery | One task per session, focused reads, P3 items cut first |
