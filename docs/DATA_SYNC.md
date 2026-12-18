# Final data sync and persistent history (ATH-303)

Status: **Software verified** in simulation (real robot processes, real Mosquitto on 127.0.0.1).
Not hardware verified. Builds on the durable outbox and inbox of ATH-301 ([DURABLE_BUFFER](DURABLE_BUFFER.md)).

Requirements: CR-05, CR-08 (manifest, missing files only, size and SHA-256), CR-09 (source kept until
verified persistence), MVP-02 (link cut during exploration), MVP-06 (sync cannot finish).

## 1. Sfaroot's sortie files

Sfaroot writes its sortie data to its own disk while the sortie runs, in
`<data>/robots/R02/sorties/`:

| File | Content | Written |
|---|---|---|
| `<sortie_id>.track.csv` | Simulated pose every 1 s of simulated time, with state and `source` | Deploying to docking, appended and fsynced |
| `<sortie_id>.events.jsonl` | Every event message Sfaroot raised during the sortie | As raised, until the manifest is taken |
| `<sortie_id>.json` | The sortie record (ATH-401) | At `SCOUT_SHUTDOWN` |
| `synced.index` | File IDs Jaafar has verified | After a complete sync |

Files are **never deleted** by the robot. A verified file is only left out of later manifests.
Once a sortie's manifest is taken, its event file is closed: later events (for example
`SCOUT_HALTING`) still reach Jaafar through the durable outbox, so a file never changes after
Jaafar was given its size and checksum.

## 2. Sync at docking

```
Jaafar: SECURED -> SYNCING, sends SCOUT_SHUTDOWN
Sfaroot: saves its record, acks "executing", sends v1 sync.manifest (every file not yet verified)
Jaafar: compares with <data>/robots/R01/scout_data/, sends sim.sync.request for missing files only
Sfaroot: answers with sim.sync.chunk (16 KiB each, base64), read from disk
Jaafar: rebuilds each file, checks size and SHA-256, writes it atomically, publishes v1 sync.status
Sfaroot: on "complete" with every required file verified: marks them, acks "completed", halts
```

- A mismatched file is not kept and is asked for again, up to 3 times. A file that stays silent
  for 3 s (wall clock) is asked for again, with the same limit. After that the sync is
  `incomplete`.
- Sfaroot sends the manifest again every 3 s until Jaafar answers. Jaafar ignores a manifest it
  already has, but repeats its status.
- `file_id` is derived from the file name and its SHA-256, so changed content is a new file.
- A file already held by Jaafar with the same size and checksum is not transferred again.
- Jaafar's sortie report carries `sync`: phase, required total, verified, failed, mismatches.

### When the sync cannot finish (MVP-06)

Jaafar's sortie state machine gives the sync `sync_timeout_s` (30 s simulated, a placeholder). After
that it enters `SYNC_INCOMPLETE`. Sfaroot stays powered in the bay with its data; it does not halt on
unverified data. The operator can:

- retry with **Shut down** (a new `SCOUT_SHUTDOWN`): the same files are offered again, and only those
  Jaafar still lacks are transferred;
- or acknowledge the fault, which cuts power without `HALT_OK` (I-7, existing). The files stay on
  Sfaroot's disk and are offered in the manifest of the next sortie (offline recovery).

The transfer runs over MQTT chunks as an **interim** for the resumable HTTP transfer of
INTERFACES section 4, which is ATH-302 (deferred). The manifest and status messages are the
accepted v1 types, so ATH-302 only replaces the file bytes path (D-46).

## 3. Durable path to the ground station

Jaafar now has its own outbox. ATHAR Core stores each durable message from a robot in
`<data>/gs_inbox.sqlite` before it confirms Jaafar's with `sim.store.ack` (`receiver: GS`). Each
robot accepts a confirmation only from its own confirmer: Sfaroot from Jaafar, Jaafar from the
ground station.

## 4. Persistent history

`<data>/history.sqlite`, kept by ATHAR Core across restarts:

| Table | Content |
|---|---|
| `missions` | Every waypoint mission record, updated as acknowledgements and reports arrive |
| `sorties` | The latest report of each sortie: state, stage, reason, stages, sync result |
| `experiments` | Each archived experiment, including the one running when Core stops |

The last 50 missions and 20 experiments are loaded into the views at start. `GET /api/history`
returns up to 200 missions, 100 sorties, 100 experiments and the ground-station inbox counts.
Nothing is deleted automatically; retention is left to the operator (data folder).

## 5. Simulated faults

Scout Operations has two new switches, labelled as simulated:

| Switch | Effect |
|---|---|
| `sync_corrupt` | The first copy of each file reaches Jaafar with one byte changed |
| `sync_stalls` | Sfaroot sends no file data |

## 6. Tests

| Test | Shows |
|---|---|
| `tests/test_sync.py` (5) | Chunked transfer verified and identical; source kept; only missing files requested; corruption rejected then resent; silent scout ends `incomplete`; history survives reopening |
| `tests/test_sync_mqtt.py` (6) | Real broker: a full sortie ends with byte-identical files on Jaafar and Sfaroot; corruption detected and resent; a stalled sync gives `SYNC_INCOMPLETE` with the data kept, and an operator retry completes it; link cut during exploration: `LINK_LOST` once in the event file and in Jaafar's store; history outlives a Core restart; the ground station confirms Jaafar's events |

## 7. Not done here

- Resumable HTTP file transfer for large files (images): ATH-302.
- Dashboard history, buffer and sync views: ATH-402. Only the sync line and the two fault switches
  were added to Scout Operations.
- Retention limits for Jaafar's inbox and the ground-station stores: not set; TBD with the owner.
