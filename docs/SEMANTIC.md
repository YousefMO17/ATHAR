# Semantic observations (ATH-602)

Status: **Simulation verified**. This is application-level semantic messaging. The robots send what
they concluded instead of their raw sensor stream. It is **not** physical-layer semantic
communication or DeepJSCC.

## Path

```
camera blob → classifier (ATH-601) → detection (class, confidence, position)
  → robot track (robotics/semantic.py) → sim.semantic (durable) → Jaafar / ATHAR Core
  → fused entry (backend/semantic.py) → dashboard → operator review
```

## Robot tracks

- A detection within 0.6 m of one of the robot's tracks joins it. The position becomes a running
  mean, and the class gets one vote. An `unknown` detection adds no vote.
- The track's class is the majority vote. The track becomes `observed` after 3 detections with at
  least 60% of the votes. Before that it is a `candidate`.
- A message is sent when a track is new, when its class or status changes, or after every 5 more
  detections.

## Looking again (active verification, ATH-402)

Exploration is driven by the 360° range sensor, but the camera looks forward over 90°. A
possible person or hazard is therefore often seen only once in passing.

While exploring, a robot that has such a candidate track does four things, if the track was seen
fewer than 3 times, is within camera range, and is in line of sight on the robot's own map:

1. it pauses exploring;
2. it turns to face the track;
3. it watches for about 2.5 s;
4. it carries on.

It does this at most twice per track, and logs a `LOOK_AGAIN` event each time.

On Apartment A-01 this turned a single sighting of the person into an observed track seen by both
robots. The engineer evaluation for that run found 3 of 3 entities, with 0 false positives
(single-sighting clutter stays at candidate) and 0 missed. That is one simulated run, not a
benchmark.

## Durability

`sim.semantic` is a durable class (`semantic`: 2,000 kept, oldest discarded when full).

- Sfaroot's messages wait in its outbox until Jaafar stores them.
- Jaafar's messages wait until ATHAR Core stores them.

An observation that arrives late, as a replay, is still merged. Duplicates are ignored by `msg_id`.

## Victims

A robot can only report a **possible person**. The schema refuses `victim` as a class. An
operator confirms or rejects an entry on the Exploration page, through
`POST /api/semantic/{id}/review`. The dashboard then shows "confirmed victim (operator)". The
review is logged as an event with its time.

## Measured comparison

Core shows two byte counts, both measured:

- **semantic**: the bytes of every `sim.semantic` message Core received;
- **raw**: what each robot would have sent by publishing every camera frame's blobs as JSON.

Camera frames are not images in this simulator, so this raw stream is already compact. In one
apartment run the ratio was only about 1.3. ATH-603 adds simulated image frames, so the
comparison will include real image bytes.

## Engineer evaluation

Core matches observed entries with the simulator's entities within 0.75 m. It counts:

- correct entries;
- entries with the wrong class;
- false positives;
- missed entities;
- people found.

Example run (Apartment A-01, UNKNOWN mode, autonomy with a sortie):

| Measure | Count |
|---|---|
| Entities found with the right class | 3 of 3 (including the person) |
| False positives (wall clutter tracked as an object or hazard) | 3 |

These figures are from one simulated run, not a benchmark.
