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

## 8. Server and dashboard interface

| Interface | Use |
|---|---|
| MQTT bridge, `athar/v1/#` | Live ingest from Jaafar |
| File API, section 4 | Large files |
| REST `/v1/missions`, `/sorties`, `/events`, `/maps` | History and export; detailed in P3 |
| WebSocket `/v1/live` | Dashboard updates |

The dashboard must show `source`, `replayed`, data age and disconnection. It never issues commands
directly to the broker; commands go through the backend, which authorises and audits them.

## 9. Changing a contract

Adding an optional field raises the minor version; anything else raises the major version. Change
the schema, examples, this document and tests together.
