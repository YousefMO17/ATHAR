# Network monitoring and fault testing (ATH-103)

Status: **Implemented and tested against a real broker** on one computer (loopback). The robots are
virtual. These results say nothing yet about Wi-Fi, distance or interference.

## 1. Network Monitoring page

- **Link probes.** When probing is on (default period: 1 s), Core sends one ping on each link:
  GS→R01, GS→R02 and R01→R02. The R01→R02 probe goes from Jaafar's own client to Sfaroot's.
  - Per link, the page shows: probes, answered, unanswered (count and %), last, min, average,
    95th percentile, maximum and jitter.
  - Jitter is the mean change between consecutive answered probes.
  - The chart shows the last 120 probes per link. An unanswered probe, or a silence of more than
    three periods, breaks the line; nothing is interpolated.
- **What a probe measures.** A probe is an application round trip, timed by the sender's own
  high-resolution clock. It includes each side's processing loop (about 10 ms in a robot process).
  One-way latency is not measured, because the clocks are not synchronised.
- **Throughput.** Messages and bytes per second that the GS client received from each robot,
  sampled every second.
- **Link health.** For each robot client:
  - whether it is connected;
  - its reconnects;
  - publishes refused while offline;
  - "late commands" (lockstep steps that went ahead without a command lost on the network);
  - whether faults are injected.

## 2. Network Fault Testing page

For each robot client, the page offers:

- added delay and random jitter (0–5000 ms), in both directions;
- drop outgoing and drop incoming (0–100 %);
- **Cut link** (two clicks) and **Restore link**.

**Clear faults** removes them all, and so does every new experiment.

How it works (`communication/faults.py`, D-33):

- The robot's **own MQTT client** holds back or discards ATHAR messages, or disconnects itself.
  Windows networking, firewall rules, other programs and other hosts are never touched.
- The broker and the other clients are real, so they react for real: presence, reconnection, and
  commands that are never acknowledged.
- Drop decisions come from a seeded random generator, so a pattern can be repeated.
- Discarded messages are reported as **messages dropped by the fault injector**. They are never
  presented as measured IP packet loss.
- A cut link is a clean disconnect announced with the offline presence. A process that disappears
  without a word is a different case, covered by the broker's last will (tested in ATH-201).

What the operator sees:

- A command lost to injected loss ends as **failed, no acknowledgement**, never as completed.
- After a cut, the robot has stopped manual motion and paused its mission (D-30). After Restore, it
  reconnects with a clean session, reports PAUSED and waits for the operator.

Diagram: [athar_fault_injection.drawio](diagrams/athar_fault_injection.drawio).

## 3. Measurements

Produced by `scripts/measure_network.py`. The script starts a private Core and broker, sends 50
probes per link and condition at 0.2 s intervals, and applies the faults to Sfaroot's client
(R02). Each condition ran once, one after another, on the development PC, which was otherwise in
normal use.

This is a single run, not a benchmark. Repeat it before quoting any number.

Measured 2026-12-15 13:12 on Windows 11, Python 3.12.10, 50 probes per link and condition, loopback.

| Condition | Link | Answered | Median | 95th pct | Max | Jitter |
|---|---|---|---|---|---|---|
| No injected fault | GS→R01 | 50/50 | 14.1 ms | 16.8 ms | 33.4 ms | 1.8 ms |
| No injected fault | GS→R02 | 50/50 | 14.2 ms | 25.6 ms | 28.2 ms | 3.8 ms |
| No injected fault | R01→R02 | 50/50 | 24.0 ms | 31.8 ms | 32.9 ms | 4.1 ms |
| R02: 50 ms delay | GS→R01 | 50/50 | 14.1 ms | 23.9 ms | 34.6 ms | 2.1 ms |
| R02: 50 ms delay | GS→R02 | 50/50 | 130.0 ms | 141.3 ms | 151.7 ms | 6.7 ms |
| R02: 50 ms delay | R01→R02 | 50/50 | 139.8 ms | 154.2 ms | 157.5 ms | 6.3 ms |
| R02: 50 ms delay, jitter up to 50 ms | GS→R01 | 50/50 | 14.5 ms | 16.0 ms | 27.1 ms | 1.1 ms |
| R02: 50 ms delay, jitter up to 50 ms | GS→R02 | 50/50 | 175.3 ms | 215.7 ms | 221.0 ms | 26.6 ms |
| R02: 50 ms delay, jitter up to 50 ms | R01→R02 | 50/50 | 186.4 ms | 223.3 ms | 231.1 ms | 21.9 ms |
| R02: drop 10 % incoming | GS→R01 | 50/50 | 14.2 ms | 15.5 ms | 18.7 ms | 1.4 ms |
| R02: drop 10 % incoming | GS→R02 | 46/50 | 14.5 ms | 25.2 ms | 25.5 ms | 5.5 ms |
| R02: drop 10 % incoming | R01→R02 | 43/50 | 25.1 ms | 33.2 ms | 34.3 ms | 5.7 ms |

Reading the table:

- Without faults, a round trip through the broker takes about 14 ms between GS and a robot. It
  takes about 24 ms between the two robots, because both ends are robot processes with a 10 ms
  polling loop.
- A 50 ms delay applies twice to a link that includes R02, once in and once out, so about +100 ms
  is expected. The measured increase was about +116 ms. On Windows, `threading.Timer` wakes up on
  a coarse system timer (about 15.6 ms), which adds roughly one tick. The injected delay is
  therefore a minimum, not an exact value.
- With 10 % dropped incoming messages at R02, 4 of 50 GS→R02 probes and 7 of 50 R01→R02 probes got
  no answer. Those are binomial samples of a 10 % rate. GS→R01 was unaffected, as it should be.

## 4. Tests

- `tests/test_mqtt.py` has ten ATH-103 tests, all against a real broker:
  - the injector is inactive by default and its drops are seeded and repeatable;
  - fault values are bounded;
  - per-link probe statistics are produced;
  - an injected delay shows up in the measured round trip;
  - injected loss produces unanswered probes with no invented times;
  - a command lost to loss is reported as failed;
  - a cut link pauses the mission, and Restore does not resume it;
  - a new experiment clears faults;
  - throughput is measured per robot;
  - fault testing is refused without MQTT.
- Browser test `test_network_monitoring_and_fault_testing`: probes on all three links, a 150 ms
  delay seen in the round trip, a cut and restored link, and screenshots.
- Dashboard tests:
  - statistics, including a line broken at an unanswered probe;
  - fault form values sent to one robot only;
  - Cut link needs two clicks.

## 5. Limitations

- Loopback only. Real radio effects need hardware, or an approved network emulator on Linux.
- Faults are injected in the robot clients only, not in the GS client or the broker.
- Probes add a little traffic of their own (3 small messages per period, plus answers).
- Throughput is what the GS received; per-link byte accounting with semantic payloads is a later
  research task.

## 6. Screens

Real screenshots from the browser test:

- `network-monitoring.png`: probes before, during and after a 150 ms delay on R02.
- `network-fault-testing.png`: Sfaroot's link cut.

![Network Monitoring](screenshots/network-monitoring.png)

![Network Fault Testing](screenshots/network-fault-testing.png)

## 7. Correction after owner acceptance (2026-12-17)

Before the fix in [MQTT](MQTT.md) section 14, robot-to-robot probes (R01→R02) could all show as
unanswered after fault testing had dropped some of a robot's messages, although the robots answered.
The same waits also inflated GS→R02 round trips (about 1 s). Section 3 was measured with the old
code, so its rows with injected faults may include such waits; it is re-measured below.

Re-run with the fixed code, 2026-12-17 15:51, Windows 11, Python 3.12.10, 50 probes per link and
condition, loopback (one run, not a benchmark):

| Condition | Link | Answered | Median | 95th pct | Max | Jitter |
|---|---|---|---|---|---|---|
| No injected fault | GS→R01 | 50/50 | 14.8 ms | 16.8 ms | 24.7 ms | 1.2 ms |
| No injected fault | GS→R02 | 50/50 | 25.8 ms | 27.3 ms | 35.7 ms | 5.1 ms |
| No injected fault | R01→R02 | 50/50 | 25.2 ms | 38.1 ms | 47.4 ms | 8.2 ms |
| R02: 50 ms delay | GS→R02 | 50/50 | 126.9 ms | 149.1 ms | 158.7 ms | 13.1 ms |
| R02: 50 ms delay | R01→R02 | 50/50 | 138.3 ms | 157.5 ms | 161.2 ms | 14.0 ms |
| R02: 50 ms delay, jitter up to 50 ms | GS→R02 | 50/50 | 182.8 ms | 219.3 ms | 227.5 ms | 21.5 ms |
| R02: 50 ms delay, jitter up to 50 ms | R01→R02 | 50/50 | 186.5 ms | 236.6 ms | 241.9 ms | 23.0 ms |
| R02: drop 10 % incoming | GS→R02 | 46/50 | 25.3 ms | 26.8 ms | 28.4 ms | 5.4 ms |
| R02: drop 10 % incoming | R01→R02 | 43/50 | 25.6 ms | 38.0 ms | 40.5 ms | 7.3 ms |

GS→R01 stayed at 14.6–15.2 ms median in every condition. The fault rows agree with section 3
within a few milliseconds, so the old waits did not change those numbers noticeably. The no-fault
GS→R02 median differs between the two runs (14.2 and 25.8 ms), which shows how much a single run
on a PC in normal use can vary.
