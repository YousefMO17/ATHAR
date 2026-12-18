# Map datasets and the Map Library (ATH-503)

Status: **Software verified** on one computer. Maps are architectural floor plans, not LiDAR or
SLAM maps. Nothing in `datasets/` is committed (`.gitignore`).

## Sources

| Dataset | Licence | Metric | Used | Notes |
|---|---|---|---|---|
| Swiss Dwellings v3.0.0, Zenodo [7788422](https://zenodo.org/records/7788422) | CC BY 4.0 (attribution in every map's `source`) | Yes, metres | **Primary: the 20 curated maps** | 932 MB zip; `geometries.csv` holds polygons per element |
| HouseExpo, [GitHub](https://github.com/TeaganLi/HouseExpo) | MIT for the repository; the layouts are derived from SUNCG, whose distribution was withdrawn | Yes, metres | Converter only, **off by default** (`--houseexpo N`) | Free-space outline; no doors or wall thickness |
| CubiCasa5K, Zenodo 2613548 | CC BY-NC-SA 4.0 | **No** (pixels) | **Blocked** | Download from Zenodo ran at roughly 30 KB/s and stalled at 65 MB of 5.47 GB on 2026-12-18; the partial file was deleted. A converter would need an explicit, assumed scale and the non-commercial licence noted. |
| ProcTHOR | — | — | Not started (optional in the spec) | |

## Conversion (Swiss Dwellings, `mapping/datasets.py`)
One ATHAR map = one floor (`floor_id`).
- `area` → room polygon; shafts, elevators, voids and staircases → obstacles (not floor for these robots).
- `separator` (walls, railings) → walls with their exact polygon; thickness from the minimum
  rectangle, basis `measured` (plan geometry).
- `opening` DOOR and ENTRANCE_DOOR → passable openings, width `measured`; windows are ignored.
- `feature` (kitchen, bathtub, toilet, stairs, …) → obstacles.
- Heights come from the dataset's per-element annotation: basis `estimated`.
- Floor = union of rooms, plus doors carved through walls. Coordinates are translated to centre the
  map and never scaled (test: `test_prepared_maps_keep_their_metric_geometry`).
- Jaafar's start pose: the most open cell of the largest region it can use (deterministic).
- Ground-truth people and hazards are placed with a seed derived from the geometry. They are for the
  simulator and evaluation only: never in previews, `/api/maps/{id}` or a robot's map.

## Curation (`scripts/prepare_maps.py`)
Deterministic: candidates in file order, one floor per building, 4-45 m per side, same geometry only
once, valid for navigation (start free for Jaafar, at least 8 m² reachable). Writes
`datasets/processed/maps/*.json`, `thumbnails/*.svg`, `catalog.json` and `rejected.json` (every
rejected candidate with its reason). On 2026-12-18: 20 maps kept from 300 candidate floors.

## Reproduce
```powershell
New-Item -ItemType Directory -Force datasets\raw
curl.exe -L -C - -o datasets\raw\swiss-dwellings-v3.0.0.zip "https://zenodo.org/records/7788422/files/swiss-dwellings-v3.0.0.zip?download=1"
.venv\Scripts\python scripts\prepare_maps.py --candidates 300
```
Restart ATHAR; the maps appear in **Map Library**. Without them, only the four synthetic maps show,
and the dataset tests are skipped (CI uses the synthetic maps).

## Validation stats in the library
"Reachable" is the area where a robot's **centre** can be with its footprint and margin, so it is
smaller than the floor area. "Scout only" counts space where Jaafar's body would fit but that only
Sfaroot can reach.
