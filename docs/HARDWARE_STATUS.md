# ATHAR — Hardware Status

**No hardware is confirmed as selected, purchased, assembled or tested. It is not ready, and its
availability date is unknown (D-18). Do not plan against an assumed delivery date.**
If the team already owns any part, record it here with the exact model and a photo or datasheet.

| Subsystem | Candidate from the brief | Selected part | Status | Blocked by |
|---|---|---|---|---|
| Jaafar computer | Raspberry Pi 5, 8 GB preferred | — | Proposed | Benchmark |
| Jaafar controllers | ESP32, probably two | — | Proposed | O-09 |
| Jaafar drive | Six geared motors with encoders | — | Proposed | O-02 |
| Jaafar drivers | Sized from stall and continuous current | — | Blocked | Motor choice |
| Jaafar depth camera, LiDAR | RGB-D; optional 2D LiDAR | — | Proposed | O-07 |
| Jaafar battery, BMS, regulators, fuses | — | — | Blocked | Power budget |
| Physical E-stop | Independent circuit | — | Proposed | Driver choice |
| Lift, lock, limit switches | Four concepts | — | Blocked | O-04, Sfaroot mass |
| Sfaroot computer | ESP32 plus Linux board recommended | — | Proposed | O-03 |
| Sfaroot chassis, motors, battery, sensors | — | — | Blocked | O-02 |
| Dock contacts, wake and power latch | Concept in ARCHITECTURE §5 | — | Proposed | P6 |
| Link 2 adapter | Second Wi-Fi adapter | — | Proposed | O-08 |

## Inputs needed before sizing anything
Budget; total mass target; Sfaroot envelope and mass; obstacle height and slope; narrowest
passage; speed; mission and sortie time; competition limits.

## Order of calculation
Requirements → mass budget → wheel torque and power → motors → drivers → battery and protection →
chassis and lift → centre of gravity with Sfaroot lowered, raised and partly extended.
