# ATHAR — Interface Contracts v1.0

Status: the approach is accepted (D-05 to D-07). Message content is **Proposed** until the AI team,
mapping and backend members have reviewed their sections.
Machine-readable source of truth:
[`communication/schemas/athar-message-v1.schema.json`](../communication/schemas/athar-message-v1.schema.json).
Examples that must pass and must fail are beside it and are checked by
[`tests/test_message_contracts.py`](../tests/test_message_contracts.py).

## 1. Common envelope

| Field | Meaning |
|---|---|
| `schema_version` | `1.0`. Unknown versions are rejected |
| `msg_id` | UUID; duplicate detection |
| `type` | Message type, section 2 |
| `sender_id` | `R01`, `R02` or `GS` (ground station) |
| `mission_id`, `sortie_id` | Sortie is `null` outside a sortie |
| `session_id` | New UUID each time Sfaroot and Jaafar establish application communication |
| `stream_id`, `seq` | Sequence is **per stream**, so unrelated data never waits on each other |
| `ts`, `time_basis` | UTC time, and whether the clock is `synced` to Jaafar |
| `source` | `physical`, `simulated` or `synthetic` |
| `replayed` | `true` for buffered history sent later |
| `priority` | `critical`, `operational`, `mapping`, `normal`, `optional` |
| `frame` | Coordinate frame; required for pose, frame and map messages |
| `ttl_ms` | Required for commands |
| `payload` | Defined per type |

Units are SI and written in the field name. Angles are radians. Axes follow ROS REP-103.

## 2. Message types

| Type | From → to | Initial rate | Delivery class | MQTT QoS |
|---|---|---|---|---|
| `heartbeat` | R01, R02 → all | 1 Hz | Latest only | 0 |
| `state.robot` | R01, R02 → all | On change, plus 0.2 Hz | Durable, retained | 1 |
| `state.sortie` | R01 → all | On change | Durable, retained | 1 |
| `telemetry.pose` (with speed) | R01, R02 → all | 5 Hz | Latest only; sampled track stored | 0 |
| `telemetry.battery` | R01, R02 → all | Every 5 s | Latest only | 0 |
| `telemetry.link` | R01, R02 → all | Every 2 s | Latest only | 0 |
| `event` | Any → all | On event | Durable until application-confirmed | 1 |
| `command` | R01, GS → robot | On demand | **Expires; never stored or replayed** | 1 |
| `command.ack` | Robot → issuer | On demand | Durable within the session | 1 |
| `sync.manifest`, `sync.status` | R02 ↔ R01 | During sync | Durable | 1 |
| `frame.bundle` | R02 → R01 → GS | By policy | Ordered mapping data; files separate | 1 |
| `ai.segmentation` | AI adapter → R01 or GS | Per processed frame | Durable with its frame | 1 |
| `map.update` | Mapping → all | By mapping rate | Versioned; `base_version` detects gaps | 1 |

Rates come from the brief §18 and are configuration, not requirements. IMU monitoring (up to
10 Hz) is left out of v1.0 until a consumer exists; SLAM reads the IMU locally through ROS 2.

### MQTT topics

```
athar/v1/{mission_id}/{robot_id}/{type with dots as slashes}
athar/v1/M-001/R02/telemetry/pose
athar/v1/M-001/R02/command          # addressed to R02; only R01 and GS may publish
```

ACL principle: each robot publishes only under its own ID; only R01 and GS publish commands.

## 3. Command safety

A receiver executes a command only if **all** checks pass, in this order:

1. Valid schema and an authorised issuer.
2. `session_id` equals the current session. A reconnect creates a new session, so commands
   delayed across a disconnection are rejected **even if clocks are wrong**.
3. `command_id` is new. A duplicate gets the stored acknowledgement again, not a second execution.
4. `seq` is higher than the last accepted command in the stream.
5. With both clocks `synced`: age is at most `ttl_ms`. With an unsynced clock, commands that can
   start motion are rejected with `clock_unsynced`.
6. The current lifecycle state and interlocks allow it.

Exceptions and limits:
- `STOP` and `DISABLE_MOTORS` from an authorised issuer skip checks 2, 4 and 5, because acting on
  a late stop is safer than ignoring it.
- `STOP` over the network is **not** the emergency stop. The E-stop is a physical circuit.
- Senders never queue commands offline. Command topics are never retained and use MQTT 5 message expiry.
- Acknowledgement flow: `accepted` or `rejected`, then `executing`, then `completed` or `failed`.
  An MQTT PUBACK is not an acknowledgement of the command.
- These commands are goals. Wheel-level commands exist only between each robot's Linux computer
  and its ESP32 (section 5), never over Wi-Fi.

## 4. File transfer (Link 1 and Link 2)

Binary data travels over HTTP; MQTT carries only references (`file_id`, size, SHA-256).

| Operation | Behaviour |
|---|---|
| `HEAD /v1/files/{file_id}` | Returns bytes already received |
| `PUT /v1/files/{file_id}` with `Content-Range` | Uploads or resumes; repeat-safe |
| `POST /v1/files/{file_id}/commit` | Receiver checks size and SHA-256, flushes to disk, then returns `persisted` |

The sender may mark a file deletable only after `persisted`. Final sync: R02 sends
`sync.manifest`; R01 requests missing files; R01 publishes `sync.status`. The sortie is clean
only when `required_verified == required_total` and the manifest says `complete`.

## 5. Linux computer to ESP32 (detailed in P5)

| Direction | Content |
|---|---|
| Down | Velocity setpoint, enable or disable, lift command, heartbeat |
| Up | Encoder counts, IMU, battery, limit and lock switches, fault bits, firmware version |

Framed binary with sequence and CRC. The ESP32 disables motors if no valid setpoint arrives
within the watchdog time (initial value 500 ms, to be tuned on hardware).

## 6. AI team interface

| | Contract |
|---|---|
| We give | RGB image, `frame_id`, capture time, resolution, colour order (RGB) |
| We need | `ai.segmentation` message plus mask file: single-channel, class IDs, lossless, same width and height as declared |
| Class map | Versioned file mapping ID to name, e.g. `ade20k-150`. Any change needs a new `class_map_id` |
| Confidence | Mean confidence, or `null`. Never an invented value |
| Frame match | `frame_id` is copied unchanged; that is how masks are joined to depth and pose |
| Learned features (mode C) | Reserved: `features` blob and `codec_id`. Tensor layout to be defined by the AI team |

**Requested from the AI team:** 20 or more sample frames with input RGB, mask, class map,
preprocessing description, and preferred export format. Also which ADE20K classes can stand in
for openings and debris, and where they expect inference to run.

## 7. Mapping team interface

Input is `frame.bundle`: depth, depth scale, intrinsics, camera pose, frame, timestamp, and RGB or
mask by mode. Camera-to-robot extrinsics come from the robot description, versioned with it.
Output is `map.update` with contributors and alignment uncertainty.

**Open risk:** mode B removes RGB, which RGB-D visual tracking normally needs. Mode B mapping
therefore depends on pose estimated on the robot before transmission. This must be tested, not
assumed, and is a central research question.

### Simulator environments (ATH-501)
The simulator's maps (`athar-map-1`), the Map Library API and the `environment` and `robots[].nav`
fields of `/api/state` are described in [NAVIGATION.md](NAVIGATION.md). They are dashboard and
simulator interfaces, not cross-device contract messages; no schema changed. A future map from the
robots' ROS 2 stack enters through a map provider (`mapping/provider.py`), not by changing them.

## 8. Server and dashboard interface

| Interface | Use |
|---|---|
| MQTT bridge, `athar/v1/#` | Live ingest from Jaafar |
| File API, section 4 | Large files |
| REST `/v1/missions`, `/sorties`, `/events`, `/maps` | History and export; detailed in P3 |
| WebSocket `/v1/live` | Dashboard updates |

The dashboard must show `source`, `replayed`, data age and disconnection. It never issues commands
directly to the broker; commands go through the backend, which authorises and audits them.

### Implemented in ATH-101
Local API of ATHAR Core, on 127.0.0.1 only. Paths in the table above remain the target for mission
history.

| Path under `/api` | Use |
|---|---|
| `GET /health`, `/state`, `/robots/{id}`, `/messages` | Readiness, snapshot, message log |
| `WS /live` | Snapshot plus new telemetry, 10 Hz |
| `POST /commands`, `/stop-all` | Robot commands |
| `POST /robots/{id}/power`, `/overrides`, `/restart` | Simulator controls, not robot messages |
| `POST /simulation/{run,pause,reset}`, `/simulation-step`, `PUT /simulation-speed` | Clock |
| `GET, POST /scenarios`, `POST /experiment` | Scenarios and experiments |
| `/recordings`, `/recordings/{id}/telemetry.csv`, `/events.csv` | Recording and export |
| `GET, PUT /modes`, `/settings`; `POST /shutdown` | Modes (physical refused), preferences, stop |

## 9. Simulator extension and proposed amendment (O-15)

Contract v1.0 is **unchanged**. It carries goals such as `ASSIGN_ZONE`, so it cannot express four
things ATH-101 needs. They live in a separate schema, `simulation/schemas/athar-sim-v1.schema.json`,
with the same envelope, `schema_version` `sim-1.8` and `source` fixed to `simulated`. Examples are in
`simulation/schemas/examples/`. Version 1.1 (ATH-105) added the `MISSION_*` commands, the
`sim.mission` report and the `mission` movement ([WAYPOINT_MISSIONS](WAYPOINT_MISSIONS.md)). Version
1.2 (ATH-201) adds `sim.presence` (retained online/offline, also the MQTT last will) and the
Communication Lab messages `sim.lab.request`, `sim.lab.response` and `sim.lab.result`
([MQTT](MQTT.md) sections 4 and 6). Over MQTT, R01 may send R02 `STOP` and the `MISSION_START`,
`MISSION_PAUSE`, `MISSION_RESUME` and `MISSION_CANCEL` commands; R02 refuses everything else from R01.

Version 1.3 (ATH-401, [SORTIE_LIFECYCLE](SORTIE_LIFECYCLE.md)) adds the scout sortie:

- `sim.command` `SCOUT_DEPLOY` (`sortie_id`, `exit` point, `rendezvous` pose), `SCOUT_RETURN`
  (`sortie_id`, `approach` point, `bay` pose) and `SCOUT_SHUTDOWN` (`sortie_id`, `reason`). The target
  is always R02. Sfaroot accepts them only from R01 and only in Operational Rescue.
- `sim.sortie`, sent by R01 only: the sortie state, its stage, the dock contacts as Jaafar senses
  them, the prepared mission, the stages reached, and for each operator action the reason it is
  blocked (or null).
- The `sim.status` movement values `deploying`, `returning` and `docking`.

The v1 `state.sortie` is used unchanged by Jaafar, and the envelope's `sortie_id` is set during a
sortie. In Operational Rescue Sfaroot refuses `MISSION_START` from GS ("missions come through
Jaafar"). GS `STOP` is always accepted.

Version 1.4 (ATH-301, [DURABLE_BUFFER](DURABLE_BUFFER.md)) adds:

- `sim.store.ack`, sent by R01 only: `receiver` (equal to the sender) and 1 to 100 `msg_ids` that
  Jaafar has committed to its inbox. Only this removes a message from Sfaroot's outbox; an MQTT
  PUBACK never does.
- `sim.buffer`, sent by R01 and R02 every 2 s: outbox and inbox statistics (pending per class,
  capacity, oldest age, stored, confirmed, retransmitted, discarded, refused, duplicates).

Buffered events sent again keep their `msg_id`, `session_id`, `seq` and `ts` and carry
`replayed: true`. Receivers store them but never apply them as live state.

Version 1.5 (ATH-303, [DATA_SYNC](DATA_SYNC.md)) adds the interim file path of the final sync,
around the v1 `sync.manifest` (R02) and `sync.status` (R01):

- `sim.sync.request`, R01 only: `manifest_id` and 1 to 50 `file_ids` Jaafar still lacks.
- `sim.sync.chunk`, R02 only: `manifest_id`, `file_id`, `index`, `count`, `offset` and `data_b64`
  (at most 16 KiB of file data). Jaafar keeps a file only if its size and SHA-256 match the manifest.
- `sim.sortie` gains `sync` (phase, required total, verified, failed, mismatches).
- `sim.store.ack` may also come from GS (`receiver: GS`), confirming Jaafar's durable messages.

ATH-302 will move the file bytes to the HTTP transfer of section 4; the manifest and status stay.

Version 1.6 (ATH-502, [EXPLORATION](EXPLORATION.md)) adds simulated exploration and LOCAL autonomy:

- A mission waypoint may carry `explore: {radius_m: number | null, deploy_scout?: boolean}`. On
  arrival the robot explores frontiers within `radius_m` of the point (null: the whole map) with its
  own sensor and map. A `MISSION_START` to R01 with one such waypoint and a null radius starts LOCAL
  autonomy; pause, resume, cancel and STOP apply as to any mission.
- `sim.map.update`, R01 and R02: `map_id`, `knowledge`, the grid frame (`resolution_m`, `origin`,
  `shape`), the patch window (`r0`, `c0`, `rows`, `cols`), `encoding` `int8-zlib-base64`, `data`
  (cells 0 free, 100 occupied, -1 no information), `coverage_m2` and `full`. It carries only cells
  the sender's own sensor saw. Peers and ATHAR Core merge it; a known cell never becomes unknown.
- `sim.autonomy`, R01 only: Jaafar's autonomy state (EXPLORING, PAUSED, RETURNING, AT_RENDEZVOUS,
  WAITING_FOR_SCOUT, COMPLETED, INCOMPLETE, ABORTED), its reason, coverage, frontiers left, regions
  only Sfaroot fits, the last 50 decisions and the current rendezvous.
- `sim.sortie` gains `rendezvous` (`version`, pose, reason) and `decision` (why Sfaroot was sent).

Version 1.7 (ATH-602, [SEMANTIC](SEMANTIC.md)) adds `sim.semantic`, sent by R01 and R02. It is one tracked observation:

- `track_id` (`R01-T3`), `observer`;
- `class` (person, hazard, object or unknown, never victim) and `label` ("possible person");
- `status` (candidate or observed);
- position, `size_m`, `observations`, `votes`, `best_confidence`;
- first and last seen;
- `backend`: the perception model that produced the detections.

It is durable (class `semantic`). Sfaroot's go to Jaafar's inbox; Jaafar's are confirmed by ATHAR Core.

Version 1.8 (ATH-603, [ADAPTIVE_COMMS](ADAPTIVE_COMMS.md)) adds two types, both from R01 or R02:

- `sim.frame`: a simulated camera image (`jpeg-base64`, at most about 300 KB) with:
  - the frame number and capture time;
  - `reason` (live or snapshot);
  - the media `mode`, size, quality and byte count.

  Frames are never durable and never replayed.
- `sim.edge`: the robot's edge decision engine (mode, last decisions) and its P0-P4 sending statistics (sent, bytes, queued, waits, drops).

Version 1.9 (ATH-604, D-62, [PERCEPTION](PERCEPTION.md#model-independent-interface-ath-604-d-62)) adds two required fields to `sim.semantic`:

- `source`: `simulated` (ATHAR's simulated classifier) or `hardware` (a model running on the robot, for example on the Raspberry Pi);
- `model_version`: the model's version, or null.

Tracks and ATHAR Core's fused entries never mix the two sources. Inside a robot, any model's output
for one frame is an `athar-model-detections-1` document (`ai_interfaces/schemas/model-detections.schema.json`).
It is a local interface between the model and the robot software, not an MQTT message.

| Needed | Used now | Proposed for v1 later |
|---|---|---|
| Bounded manual motion | `sim.command` `MOVE`, `RENEW_LEASE`, `SET_SPEED` | Add the three names to `command` |
| Drive to a point | `sim.command` `GO_TO` | Add `GO_TO` |
| A command stopped or replaced | Ack status `cancelled`, reasons `stopped`, `superseded` | Add to `command.ack` |
| Odometer, movement, target | `sim.status` | New type `telemetry.motion` |
| Ordered waypoint missions | `sim.command` `MISSION_*`, `sim.mission` | New `MISSION_*` commands and a `mission.status` type, or `ASSIGN_ZONE` with waypoints |
| Client presence and link tests | `sim.presence`, `sim.lab.*` | Presence as a v1 type; link tests may stay tooling only |

`STOP` and `DISABLE_MOTORS` already use the v1 `command`. Two v1 fields need care when read from the
simulator: `localization_confidence` is 1 because the true pose is known, and `voltage_v` is a
placeholder scale. An accepted command that is later stopped has no v1 status; that is the main
reason for the amendment.

## 10. Changing a contract

Adding an optional field raises the minor version; anything else raises the major version. Change
the schema, examples, this document and tests together.
