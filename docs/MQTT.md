# MQTT communication (ATH-201)

Status: **Implemented and tested against a real broker** (Eclipse Mosquitto 2.1.4 on Windows 11,
loopback only). Both robots are still virtual. Nothing here has run on a physical robot or across
a real Wi-Fi network.

## 1. What changed

Until ATH-105, Core and each robot process talked through local queues. Now each party has its own
MQTT client, credentials and access rules, and every message goes through a broker that ATHAR
starts and owns:

| Client | Identity | Runs in | May command |
|---|---|---|---|
| `athar-gs` | GS (ground station, ATHAR Core) | Core process | R01, R02 |
| `athar-r01` | R01 Jaafar | its own robot process | R02, mission commands only |
| `athar-r02` | R02 Sfaroot | its own robot process | nobody |

Core no longer relays anything between the robots. It listens to all traffic (for the dashboard,
Message Inspector and recordings) and sends only its own commands. Messages between Jaafar and
Sfaroot go robot → broker → robot.

Local IPC is still available (Modes and Settings → Robot transport). It is the only mode in which
an experiment is exactly repeatable (section 7). If the broker cannot start, Core falls back to
local IPC and says so in the top bar, System Diagnostics and the MQTT Broker page.

## 2. ATHAR's broker instance (O-14, resolved)

The owner chose native Mosquitto on Windows and authorised its installation (ATH-201). It was
installed silently from mosquitto.org into `C:\Program Files\mosquitto`.

Note: mosquitto.org publishes no checksum or signature for the Windows installer, and the installer
is not Authenticode-signed. The SHA-256 of the installer used here is recorded in
`PROJECT_STATUS.md`.

The installer also registered a Windows service called `mosquitto` on port 1883. **ATHAR never
uses, stops or changes it.** ATHAR runs its own process:

| Item | Value |
|---|---|
| Executable | Found in this order: `ATHAR_MOSQUITTO`, `C:\Program Files\mosquitto\mosquitto.exe`, `PATH`, `/usr/sbin/mosquitto` |
| Address | `127.0.0.1:1884`; the port is set with `ATHAR_BROKER_PORT`, and the address is never a LAN one |
| Files | `data/broker/`: `mosquitto.conf`, `passwords` (hashed), `acl`, `credentials.json`, `broker.pid` |
| Log | `data/logs/broker.log` |
| Persistence | Off: nothing survives a broker restart, so no command can be replayed from disk |
| Started by | Core at start-up; stopped by Core at shutdown, or from the MQTT Broker page |

`data/` is ignored by Git. If ATHAR crashed and left its broker running, the next start stops it.
It does so only when all three of these hold:

- the PID matches the one ATHAR recorded;
- the operating system reports that process as Mosquitto;
- that process is the one listening on ATHAR's port.

A broker on any other port, or one that ATHAR did not record, is never stopped. If the port is in
use by something else, ATHAR reports `port_in_use` and uses local IPC.

## 3. Security

- **Authentication.** Each identity has a random 24-byte password, generated on first start.
  `mosquitto_passwd` hashes the password file in place (SHA-512 PBKDF2), so no password appears on
  a command line. Anonymous clients are refused. Passwords are never logged, sent to the dashboard
  or committed.
- **Authorisation.** The ACL denies everything that is not listed:

  | Identity | Publish | Read |
  |---|---|---|
  | GS | `athar/v1/#` | `athar/v1/#`, `$SYS/#` |
  | R01 | Its own topics, including the sortie topics `state/sortie` and `sim/sortie` (ATH-401), `sim/store/ack` (ATH-301), and `sync/status`, `sim/sync/request` (ATH-303); `R02/command`; lab requests to R02 and GS | Its commands and lab requests; R02's published topics; GS lab answers and presence |
  | R02 | Its own topics, including `sim/buffer`, `sync/manifest` and `sim/sync/chunk`; lab requests to R01 and GS | Its commands and lab requests; R01's published topics and `sim/store/ack`; GS lab answers and presence |

  A robot never sees commands addressed to another robot.
- **Application checks.** The broker is not trusted to decide anything. Every receiver still
  validates the schema, the sender, the session, the TTL and the sequence (INTERFACES §3). Sfaroot
  accepts from Jaafar only `STOP`, `MISSION_START`, `MISSION_PAUSE`, `MISSION_RESUME` and
  `MISSION_CANCEL`. Manual driving stays with the ground station.
- **Encryption.** None. That is acceptable only because the listener is loopback-only. Any use on
  a LAN needs TLS, with a certificate per client, and a recorded decision first.

## 4. Topics and quality of service

Topics follow INTERFACES §2: `athar/v1/{mission}/{robot}/{type, dots as slashes}`. A command is
published under the **receiver's** ID; everything else under the sender's.

| Traffic | QoS | Retained | Notes |
|---|---|---|---|
| `heartbeat`, `telemetry.*`, `sim.status` | 0 | No | Latest only |
| `command`, `sim.command` | 1 | **Never** | MQTT message expiry = TTL (2 s), checked again by the robot |
| `*.ack`, `event`, `state.robot`, `sim.mission` | 1 | No | |
| `sim.presence` | 1 | Yes | `online` on connect; `offline` as the last will and on a clean stop |
| `sim.lab.*` | 1 | No | Communication Lab |

The simulator schema is now `sim-1.2`. The change is additive: `sim.presence`, `sim.lab.request`,
`sim.lab.response` and `sim.lab.result`. Contract v1.0 is unchanged.

## 5. Reliability rules

- **MQTT 5 with a clean start and a session expiry of 0.** The broker keeps nothing for a client
  that is away, so after a reconnect nothing old arrives. Old-session commands are refused anyway
  (D-07).
- **No buffering while disconnected.** `publish` returns `False` at once and the message is counted
  as refused. Telemetry is not stored for later in this task; durable buffering is a separate task
  (Offline Buffering).
- **Reconnection.** Automatic, after 0.5 s, then doubling up to 8 s. Subscriptions are restored on
  every connect. Keepalive is 5 s.
- **Duplicates.** QoS 1 can deliver twice. A repeated command ID only repeats the stored final ACK
  and is never executed twice. A repeated lab request is answered once.
- **PUBACK is not execution.** A broker acknowledgement only means the broker has the message.
  Command status on the dashboard comes from the robot's own `command.ack` (decided by R01 or R02).
- **Identity of the sender.** Every message carries an MQTT 5 user property `athar-sender`. Core
  uses it to sort traffic per robot. It then checks that property against the message's own
  `sender_id` and the topic, so a mismatch is rejected and counted.

## 6. Communication Lab

On the Communication Lab page, any identity can send a request to another:

- Ping
- Status request
- Position request
- Battery request
- Notification

The sender's own client publishes the request and the receiver's own client answers it. The
**sender** measures the round-trip time with a high-resolution clock (`perf_counter`), so no clock
synchronisation is assumed. The time includes each side's processing loop (about 10 ms polling in
a robot process). It is therefore an application round trip, not network latency, and the page
says so.

If there is no answer within 3 s, the outcome is `timeout` and the time is empty. A value is never
filled in. One-way latency is not measured, because the clocks are not synchronised.

Measured on this computer during development (loopback, one sample each, not a benchmark):

| Link | Round trip |
|---|---|
| GS→R01 | 5–30 ms |
| R01→R02 | 14–25 ms |
| R02→GS | 20–65 ms |

ATH-103 adds repeated measurements and statistics. Section 14 has the repeated robot-to-robot
measurements made after the owner's acceptance fix.

**Notification** is a request with an answer under `sim-1.2`: the receiver sends a
`sim.lab.response` whose `data.received` repeats the text, as a receipt. It is not a one-way event,
so a notification without a receipt is a real failure, not expected behaviour.

**Delivery trace.** Each request carries a `trace` with only the steps ATHAR Core has evidence
for, listed in protocol order and timed when Core observed them (messages from two robots can reach
Core in either order):

| Stage | Evidence |
|---|---|
| `created` | Core made the request |
| `published` | The sender's client accepted it for sending (QoS 1) |
| `seen_on_broker` | A robot's request reached Core's own subscription, so it passed the broker |
| `destination_answered` / `destination_refused` | Core saw the destination's `sim.lab.response` |
| `response_received` | The sender reported `answered` (robot) or GS received the answer |
| `completed`, `refused`, `timeout`, `not_sent`, `validation_error` | Final outcome |

For a timeout, `stopped_at` names the last place evidence ends: `sender`, `request`,
`destination`, `response` or `result`. The broker's PUBACK to each client is not visible to Core
and is not shown. A connected client is not treated as a healthy link: the Communication health
table calls a link Healthy only when recent requests over it were answered.

## 7. Lockstep and determinism

Core still advances both robots together on a tick counter. Before each step, a robot waits until
it has received every message Core sent it. Over MQTT it counts only messages from GS, because it
also hears its peer.

If a message is lost on the network, the robot waits 2 s at most, then continues and counts a
"late command". It does not stop the experiment.

Core itself does not wait for a robot's messages over MQTT (D-34). Over local IPC, after a control
request, Core reads until it has every message the robot reports as sent. Over MQTT that count can
never be reached once a message was lost (QoS 0 telemetry, injected faults) or while one is delayed,
so Core only reads what has arrived and the network pump delivers the rest.

**Experiments over MQTT are not claimed to be exactly repeatable.** Robot-to-robot messages
arrive in real time, and their timing depends on the operating system. Use local IPC for the
replay fingerprint check; the History table still shows the fingerprints for comparison.

## 8. Robot-to-robot coordination

Jaafar is the mission authority (D-12). On the Communication Lab page, the operator asks Jaafar to
assign Sfaroot a waypoint mission. The order goes from Jaafar's client to Sfaroot's client:

- Jaafar addresses Sfaroot's live session, learned from Sfaroot's own messages. If Sfaroot has not
  been heard, Jaafar refuses.
- Sfaroot applies every normal check. It refuses while it already has a mission (`unsafe_state`),
  and Jaafar reports `SCOUT_REFUSED`.
- Jaafar follows Sfaroot's ACK and mission reports and raises `SCOUT_ACCEPTED`, then
  `SCOUT_COMPLETED`, `SCOUT_CANCELLED` or `SCOUT_FAILED`.
- The ground station can still pause, stop or cancel Sfaroot directly; its STOP always wins.

How the operator asks Jaafar is a simulator control request (the same channel as power and
sensor overrides), because contract v1.0 has no "assign scout" command yet. Everything between
the two robots is real MQTT traffic.

Diagram: [athar_mqtt_scout_assignment.drawio](diagrams/athar_mqtt_scout_assignment.drawio).

## 9. Offline behaviour foundation

When a robot loses its connection to the broker (D-29, proposed):

- Manual movement and Go To stop, a running mission is **paused** ("link to the broker lost"), and
  the motors stop.
- `state.robot` carries `link_lost: true` as soon as it can be sent again.
- When the link returns, the robot reports its state, the mission (still PAUSED) and a
  `LINK_RESTORED` event. Nothing resumes by itself; the operator decides.
- If a robot process disappears without disconnecting, the broker publishes its last will: the
  Broker page shows that robot as Offline.

Not in this task: storing data while offline, resuming transfers, and choosing a per-state
behaviour from D-14 (for example, a scout that continues exploring while offline). Those belong to
Offline Buffering and Data Synchronization.

Diagram: [athar_mqtt_link_loss.drawio](diagrams/athar_mqtt_link_loss.drawio).

## 10. Operating it

- Start ATHAR as before. The launcher says whether the robots use MQTT, and on which port.
- **MQTT Broker** page: broker state, PID, uptime, the three clients with connection and presence,
  statistics from the broker's own `$SYS` topics (shown as "unavailable" when not received), and
  the access rules. **Stop broker** (two clicks) is a way to watch link loss happen. **Start**
  brings it back.
- **System Diagnostics** shows each robot's link, reconnects and publishes refused while offline.
- **Message Inspector** shows the transport `mqtt` and robot-to-robot traffic with direction `peer`.

## 11. Tests

`tests/test_mqtt.py` has 20 tests, all against a real Mosquitto started by the test, with no
mocked MQTT client:

| Area | What the tests check |
|---|---|
| Broker set-up | Loopback only, own configuration; passwords stored hashed and never shown |
| Access | Anonymous and wrong passwords refused; ACL enforcement; ACL contents |
| Message handling | No retained commands; publishing while disconnected; reconnection |
| Commands | GS command acknowledged by the robot; expired and duplicate commands |
| Communication Lab | Measured round trips; timeout against a powered-off robot |
| Coordination | Jaafar→Sfaroot assignment completed; busy Sfaroot refuses; robot-to-robot refused without MQTT |
| Failures | Last will; link loss pauses the mission; broker restart |
| Broker ownership | Orphan replacement; fallback when the port is taken |

The browser test `test_communication_lab_and_broker_over_real_mqtt` drives both pages. CI installs
Mosquitto (`apt` on Ubuntu, Chocolatey on Windows) and sets `ATHAR_REQUIRE_MOSQUITTO=1`, so a
missing broker fails the run instead of skipping.

## 12. Limitations

- Everything runs on one computer over loopback. Results say nothing yet about Wi-Fi loss,
  distance or interference.
- No TLS (section 3).
- An event a robot sends at the moment it reconnects (for example `LINK_RESTORED`) can reach a
  restarted broker before ATHAR Core's client has subscribed again; the broker keeps no sessions
  across its own restart, so that event is then lost. The robot's state and mission are published
  again on its next telemetry, so what the dashboard shows catches up; the event line may be missing.
- On Ubuntu 26.04, `/usr/sbin/mosquitto` runs under an AppArmor profile that does not let it read
  ATHAR's `data/broker/` folder, so ATHAR's broker cannot start from the packaged binary there. CI
  adds one read-only local rule for its test folder (`/etc/apparmor.d/local/mosquitto`); AppArmor
  stays on. A Linux PC or robot would need the same kind of narrow rule, or the config under
  `/etc/mosquitto`. That is a system change for the owner to approve, not made by ATHAR.
- The robot-side Communication Lab answers come from simulated sensors.
- Telemetry sent while disconnected is lost, not buffered.
- MQTT experiments are not exactly repeatable (section 7).
- Network delay, loss and disconnection injection, and per-link statistics over time: see
  [NETWORK_MONITORING](NETWORK_MONITORING.md) (ATH-103).

## 14. Owner acceptance fix: robot-to-robot Lab requests (2026-12-17)

**Reported.** R01→R02 and R02→R01 Lab requests (ping, battery, notify) showed "no answer within
6 s" while GS→R02 requests were answered.

**Root cause, found from the running app's own message log.**

1. R02 received every request and answered, and R01 reported `answered` with a measured round
   trip. The network path was fine.
2. Messages that fault testing dropped inside a robot's client still count as sent. After the
   owner's fault experiments, Core's count of the robot's messages could never catch up.
3. After each control request to a robot, Core waited for that count (up to 1 s) and kept reading.
   Within that second the whole exchange finished, so the robot's `sim.lab.result` was read
   before Core had stored the request. The result matched nothing and was dropped. Six seconds
   later Core's backstop marked the request `timeout`.
4. GS requests were stored before their answer could arrive, so they worked. Probes R01→R02 hit
   the same fault: the owner's instance showed 174 probes and 0 answered. The 1 s waits also held
   the engine, which explains a false 1065 ms average for GS→R02.

**Fix** (`backend/core.py`):

- `lab_request` stores the entry before the request leaves.
- `_receive_from` does not wait for counted messages over MQTT (D-34).

R02's answers to R01 are now logged as peer traffic to R01, not as traffic to GS.

**Before and after**, same sequence (three of R01's messages lost to fault testing, faults
cleared, then requests one at a time with faults off; loopback, `scripts/measure_peer_lab.py`):

| Requests | Before the fix | After the fix |
|---|---|---|
| R01→R02 ping, battery, status | 0 of 30 answered | 75 of 75 answered, median 28.5–29.5 ms |
| R02→R01 ping, battery | 20 of 20 answered (only R01 had lost messages) | 50 of 50 answered |
| R02→R01 notify | — | 25 of 25 answered |
| GS→R01, GS→R02 ping | — | 50 of 50 answered |
| 20 concurrent requests, different IDs | — | 20 of 20 answered |
| R01→R02 while Sfaroot runs a mission | — | 25 of 25 answered |

Round trips after the fix were 11–60 ms (one run, not a benchmark). Regression tests in
`tests/test_mqtt.py` reproduce the owner's sequence and fail on the old code.

## 13. Screens

Real screenshots from the browser test, at 1366 × 768:

- `communication-lab.png` and `comm-r01-to-r02-ping.png`: Jaafar→Sfaroot ping answered, with its flow and
  link health; `comm-r02-to-r01.png`: the reverse direction (battery request).
- `map-assignment-draft.png`: three destinations clicked on the map, reordered and numbered;
  `sfaroot-executing-assignment.png`: Sfaroot running it, ACK accepted; `assignment-completed.png`:
  completed, Jaafar informed (`SCOUT_COMPLETED`).
- `communication-diagnostics.png`: link health and a request's delivery trace;
  `mission-control-map.png`: the redesigned shared map.
- `docs/screenshots/mqtt-broker.png` shows the broker, the three clients and the `$SYS`
  statistics.

![Communication Lab](screenshots/communication-lab.png)

![MQTT Broker](screenshots/mqtt-broker.png)
