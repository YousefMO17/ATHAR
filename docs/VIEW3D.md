# 3D view (ATH-404)

Status: **Software verified** (`tests/test_model3d.py`, browser e2e). The viewer was checked
visually: `docs/screenshots/ath-404/swiss-floor-12974-mode-a.jpg`.

## Modes

| Mode | What it is | Status |
|---|---|---|
| **A: extrusion** | The 2D map raised to known or assumed heights | Implemented |
| **B: measured 3D** | Depth camera or 3D LiDAR geometry, for example a ROS 2 mesh | Interface only (`MeasuredGeometry` in `backend/model3d.py`). No such sensor is chosen or simulated, so the API answers 503 with that reason and generates nothing in its place |

## Mode A sources

- **Floor plan:** the inserted map's geometry.
  - Walls are the rasterised wall cells, with doors and openings carved out, merged into boxes.
  - Obstacles are prisms of their polygons.
  - The floor is a thin slab over the map's extent.
- **Discovered by the robots:** the combined map of ATH-502.
  - Occupied cells become walls.
  - Seen free cells become floor.
  - Nothing unseen is drawn.

## Heights are labelled

Every part carries its height and basis: measured, estimated or assumed.

- A height the source does not give is drawn at an assumed value and labelled so: walls 2.6 m,
  obstacles 0.8 m.
- Swiss Dwellings floors carry *estimated* heights.
- The synthetic maps give none, so their heights are *assumed*.
- The discovered map always uses an assumed height: a 2D range sensor does not measure height.

Metric scale is preserved: metres, no rescaling. The same footprint appears in 2D and 3D (tested).

## Export

`GET /api/3d/<plan|discovered>.glb` returns a glTF 2.0 binary:

- one mesh and node per part;
- a material colour per kind;
- each node's `extras` hold `height_m`, `height_basis` and a note;
- the scene's `extras` hold the map id, source and mode.

The file follows the glTF 2.0 specification directly. A test checks its structure: header, chunk
alignment, accessor bounds and index ranges.

`GET /api/3d/<source>.json` gives the same geometry for the dashboard's viewer.

## Viewer

The 3D View page is ATHAR's own small WebGL viewer: drag to orbit, wheel to zoom, one directional
light. No 3D library was added (D-60): three.js was not an approved dependency, and it can replace
this viewer if the owner approves it.
