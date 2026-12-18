# Adaptive communication (ATH-603)

Status: **Simulation verified**. The link capacity is simulated in ATHAR's own sending path. Its
numbers are network simulation values, not measurements of a radio.

## Who decides what

| Part | Where | Decides |
|---|---|---|
| Link profile OFF / LOW / MEDIUM / HIGH / AUTO | Dashboard (Adaptive Comms) → ATHAR Core → each robot process | The simulated capacity: assumed 6, 48 and 250 kB/s. AUTO cycles HIGH 60 s, MEDIUM 60 s, LOW 60 s, MEDIUM 40 s |
| Token bucket, P0-P4 (`communication/shaping.py`) | Each robot's send path | When each message may leave |
| Edge decision engine (`robotics/edge.py`) | Each robot | How much camera media to send. It reads its own queues and is not told the profile |

OFF is the default. It keeps the earlier unshaped behaviour and sends no camera media.

## Priorities

| Class | Messages | Rule |
|---|---|---|
| P0 | commands, command acknowledgements | Sent at once, even with an empty bucket (borrowing) |
| P1 | events, semantic, sortie, mission, presence, sync, store acks, autonomy | Served before anything lower |
| P2 | telemetry, status, heartbeat, map updates, edge report | A newer message of the same type replaces an old one |
| P3 | other (buffer, lab) | Only with the whole message in the bucket |
| P4 | camera frames | Only the newest is kept. It needs its size plus a 25% reserve in the bucket. It expires after 2 s, and a frame larger than the link is dropped at once. Frames are never stored or replayed after a lost link |

Durable messages still go through the ATH-301 outbox. The shaper only decides their timing.

## Edge engine policy (deterministic)

| Mode | Live frames |
|---|---|
| HIGH | 640×480 JPEG q75, every second |
| MEDIUM | 320×240 JPEG q60, every 2 s |
| LOW | none; one 160×120 q50 snapshot when a person or hazard track is first observed |

- **Step down** at once, when a frame was dropped as obsolete, a frame waited more than 1.5 s, or
  telemetry waited more than 2 s.
- **Step up** one level after 15 s of clean sending.
- **Back off:** if an upgrade fails within 30 s, the wait before the next attempt doubles, up to
  120 s.

## Frames

Images are rendered by the simulator from the 2D world, column by column: walls, floor, entities
and sensor noise. The robot encodes them as JPEG with Pillow. Measured sizes of one 640×480 render:

| Mode | JPEG size |
|---|---|
| HIGH | about 26.9 KB |
| MEDIUM | about 3.3 KB |
| LOW snapshot | about 1.5 KB |

ATHAR Core keeps only the latest frame of each robot. In the message log the image data is
replaced by a placeholder.

## Measured in testing (simulation)

On the apartment map, Jaafar exploring, with the link switched HIGH → LOW:

- Jaafar's engine stepped HIGH → MEDIUM → LOW by itself.
- Commands (P0) never waited.
- Semantic messages (P1) waited at most 0.5 s.
- Before the D-57 rule that keeps media out of debt, P1 had waited up to 4.3 s behind a large frame.

When the link was cut, frames were dropped. Every frame after reconnection was fresh: at most 2 s
old on arrival.
