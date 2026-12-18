# Indoor environments and navigation (ATH-501)

Status: **Simulation verified** on one computer. No hardware, no SLAM.

## What exists
| Part | File | What it does |
|---|---|---|
| Map format `athar-map-1` | `mapping/model.py` | Walls (thickness, height), openings (door, opening, width), rooms (polygon, category, area), obstacles, ground-truth entities, outline, start pose. Every dimension carries a basis: `measured`, `estimated`, `assumed` or `unknown` (D-48). Metres; never resized. |
| Synthetic test maps | `mapping/synthetic.py` | Four original maps drawn for ATHAR: Apartment A-01, Narrow Passage Test, Obstructed Building Test, Open Hall. Used by tests and CI; no dataset needed. |
| Occupancy grid | `mapping/grid.py` | 5 cm cells, ROS convention: free 0, occupied 100, unknown -1. Brushfire clearance in metres. |
| Planner | `mapping/planner.py` | A* on a 10 cm grid, inflated by the robot's footprint, no corner cutting, a cost near walls, then line-of-sight shortcutting. Unknown cells block. |
| Validation | `mapping/validate.py` | Size, start pose free for Jaafar, reachable area per robot, area only the scout can reach. |
| Catalog and providers | `mapping/provider.py` | Synthetic maps, processed dataset cache (ATH-503), and a ROS 2 provider placeholder that is explicitly not implemented. |
| World (ground truth) | `simulation/world.py` | Collision in `SimulatedHardware.step`. Moving deeper into a wall is refused with `collision: ...`; moving away is always allowed. A carried scout cannot collide. |
| Robot navigation | `robotics/navigation.py` | The robot's own `Navigator`: plans, follows, replans when the goal or map changes, reports `unreachable` (event `PATH_NOT_FOUND`, the command or mission fails with a clear reason). |

## Two LOCAL modes
- **KNOWN MAP**: each robot receives the imported floor plan, without the people and hazards.
- **UNKNOWN ENVIRONMENT**: each robot starts with an all-unknown map. Until range sensing and
  frontier exploration land (ATH-502, ATH-601), every goal is reported unreachable. This is
  intentional: unknown is never treated as free.

## Assumptions (D-49)
Jaafar 0.30 m and Sfaroot 0.12 m radius, plus a 0.05 m margin: simulation values, not measurements.

## API
- `GET /api/maps?q=`: the Map Library, with source, licence, scale basis, rooms, reachable areas, readiness, SVG preview.
- `GET /api/maps/{id}`: geometry without ground-truth entities.
- `POST /api/maps/{id}/insert` `{"knowledge": "known"|"unknown"}`: a new experiment on that map. Refused (409) while the simulation runs, a mission is open or a sortie is out.
- `/api/state`: `environment` (map, knowledge, footprints) and `robots[].nav` (status, path, replans).

## Not done yet
Robot-to-robot avoidance, range sensing, frontier exploration and evaluation are ATH-502/601.
Dataset maps: [MAP_DATASETS.md](MAP_DATASETS.md) (ATH-503).

## Evidence
`tests/test_navigation.py` (14 tests, two of them with real robot processes and a real broker).
Screenshot: `docs/screenshots/ath-501/known-map-go-to-kitchen.jpg` (Jaafar's trail goes through the kitchen door).
Screenshot: `docs/screenshots/ath-501/swiss-dwellings-floor-12974.jpg` (a real 30 x 31 m floor, Jaafar following its plan).
