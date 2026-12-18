# Durable store and offline queue (ATH-301)

Status: **Software verified** in simulation (real robot processes, real Mosquitto on 127.0.0.1).
Not hardware verified: no physical robot, SD card or Wi-Fi link has been tested.

Requirements: CR-05 (critical events survive link loss and restart), CR-06 (bounded buffers with a
discard policy per class), CR-07 (bounded exponential backoff with jitter), CR-09 (source kept until
the receiver confirms), CR-11 (replay rate-limited and marked as replayed), MVP-07.

## 1. What is kept, and where

| Robot | File | Role |
|---|---|---|
| Sfaroot (R02) | `<data>/robots/R02/outbox.sqlite` | Every event Sfaroot raises, until Jaafar confirms it stored it |
| Jaafar (R01) | `<data>/robots/R01/inbox.sqlite` | Every durable message received from Sfaroot, once, by `msg_id` |

`<data>` is ATHAR's data folder (`.athar-data` by default). SQLite comes with Python, so no new
dependency is needed. Writes use `synchronous=FULL`: a committed row is on disk.

Only `event` messages are durable in this stage. Telemetry is latest-only (INTERFACES section 2).
**Commands are never stored or replayed**: `Outbox.put` refuses them, and nothing in the command path
changed. Since ATH-303 Jaafar has its own outbox, confirmed by the ground station, and files are synced at docking ([DATA_SYNC](DATA_SYNC.md)).

## 2. Flow

```
Sfaroot raises an event
  -> outbox.put (committed to disk)        <- before any send
  -> MQTT publish (QoS 1)                  <- PUBACK only means "the broker took it"
Jaafar receives it
  -> inbox.store (committed; duplicate msg_id ignored)
  -> sim.store.ack {receiver: R01, msg_ids: [...]}
Sfaroot receives the confirmation
  -> outbox.confirm: only now the row is deleted
```

No confirmation in 3 s (configurable `CONFIRM_WAIT_S`): the message is sent again with the same
`msg_id`, `session_id`, `seq` and `ts`, and `replayed: true`. Each further wait doubles, up to 30 s,
with ±20 % jitter. At most 5 buffered messages are sent per robot tick (`REPLAY_PER_TICK`).

A link loss is now recorded by Sfaroot itself as `LINK_LOST` (warning), which it could not send
before ATH-301. Pausing the mission on link loss is unchanged (D-30, D-40).

## 3. Receivers and replayed data

- Jaafar stores replayed messages but never applies them as live state: the sortie manager and peer
  tracking ignore them.
- ATHAR Core logs them, counts them per robot, and shows an event once (by `msg_id`) with
  "replayed, from <original time>" in its detail. A replayed message never updates a robot's live
  pose, state or registry.

## 4. Limits and discard policy (CR-06)

| Class | Messages | Capacity | When full |
|---|---|---|---|
| `critical` | events of severity `critical` | 1000 | the new message is refused and counted (`refused_full`); nothing critical is discarded |
| `event` | all other events | 2000 | the oldest `event` row is discarded and counted (`discarded_oldest`) |

Capacities are configuration (`communication/durable.py` `CAPS`), not measured requirements.
Jaafar's inbox is not bounded in this stage; its retention policy belongs to ATH-303.

## 5. Security

Only Jaafar may publish `sim/store/ack` (broker ACL); Sfaroot may read it but cannot clear its own
outbox. A confirmation is applied only when its `receiver` equals its MQTT sender.

## 6. Visibility

Each robot publishes `sim.buffer` every 2 s: pending rows per class, capacity, oldest age, and
counts of stored, confirmed, retransmitted, discarded and refused messages; Jaafar adds its inbox
counts (live, replayed, duplicates). Core puts them in the snapshot under `buffers`. Dashboard
panels are ATH-402.

## 7. Tests

| Test | Shows |
|---|---|
| `tests/test_durable.py` (6) | Rows survive reopening; PUBACK does not delete; retries keep the ID, are marked replayed and back off within the bound; replay order and limit; class limits; commands refused; inbox dedup |
| `tests/test_durable_mqtt.py` (4) | Real broker: an event raised while the link is cut reaches Jaafar's inbox exactly once, marked replayed, and is then removed from Sfaroot; an unsent event survives killing and restarting Sfaroot's process; buffer statistics reach Core; only Jaafar may confirm |
| `tests/test_sim_contract.py` | `sim.store.ack` and `sim.buffer` examples, valid and invalid |

## 8. Not done here

- Jaafar's outbox to the ground station, file transfer and manifest sync: ATH-302 and ATH-303.
- Dashboard panels for buffers: ATH-402.
- Semantic observations as a durable class: ATH-602.
