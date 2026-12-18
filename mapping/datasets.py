"""Dataset converters into `athar-map-1` (ATH-503).

Swiss Dwellings v3.0.0 (Standfest et al., Zenodo record 7788422, CC BY 4.0) is the primary source:
its geometries are polygons in metres from architectural plans. One ATHAR map is one floor
(`floor_id`): rooms, walls, railings, doors and entrance doors, and fixed features as obstacles.
Windows are not passable and are ignored. Stairs are obstacles for these ground robots.

HouseExpo (Li et al., MIT-licensed code) gives each house as a free-space outline in metres. It is
derived from SUNCG, whose availability was withdrawn; its maps are converted only on request and are
not part of the default curated set (see docs/MAP_DATASETS.md).

No geometry is ever rescaled. Dimensions read from the plan are tagged `measured` with their source;
wall heights from the dataset are tagged `estimated` (annotated per element, not surveyed).
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
import tarfile
import zipfile
from collections import defaultdict
from pathlib import Path

import numpy as np

from mapping.model import Entity, Environment, Obstacle, Opening, Room, Wall, dimension

SWISS = {"dataset": "Swiss Dwellings v3.0.0", "license": "CC BY 4.0",
         "attribution": "Standfest, M. et al., Swiss Dwellings: a large dataset of apartment models "
                        "including aggregated geolocation-based simulation results, Zenodo, 2023",
         "url": "https://zenodo.org/records/7788422"}
HOUSEEXPO = {"dataset": "HouseExpo", "license": "MIT (code repository); derived from SUNCG",
             "attribution": "Li, T. et al., HouseExpo, 2019", "url": "https://github.com/TeaganLi/HouseExpo"}

ROOM_AREAS = {"ROOM", "BEDROOM", "LIVING_ROOM", "KITCHEN", "DINING", "KITCHEN_DINING", "BATHROOM",
              "CORRIDOR", "STOREROOM", "OFFICE", "LOGGIA", "WINTERGARTEN", "BALCONY", "STAIRCASE",
              "ELEVATOR", "SHAFT", "LIGHTWELL", "TERRACE", "GARDEN", "OIL_TANK", "VOID", "ARCADE",
              "CORRIDORS_AND_HALLS", "LOBBY", "RECEPTION_ROOM", "WAITING_ROOM", "SHOWROOM", "STOREROOM"}
NOT_FLOOR = {"SHAFT", "ELEVATOR", "VOID", "LIGHTWELL", "OIL_TANK", "STAIRCASE"}
PASSABLE = {"DOOR", "ENTRANCE_DOOR"}
_NUM = re.compile(r"-?\d+(?:\.\d+)?(?:[eE]-?\d+)?")


# ---- geometry helpers --------------------------------------------------------------
def parse_polygon(wkt: str) -> list[tuple[float, float]] | None:
    """The outer ring of a WKT POLYGON, or of the largest part of a MULTIPOLYGON."""
    wkt = wkt.strip()
    if wkt.startswith("MULTIPOLYGON"):
        parts = re.findall(r"\(\(([^()]*)\)", wkt)
    elif wkt.startswith("POLYGON"):
        parts = re.findall(r"\(\(([^()]*)\)", wkt)[:1]
    else:
        return None
    rings = []
    for part in parts:
        nums = [float(v) for v in _NUM.findall(part)]
        ring = list(zip(nums[0::2], nums[1::2]))
        if len(ring) >= 4:
            rings.append(ring[:-1] if ring[0] == ring[-1] else ring)
    return max(rings, key=polygon_area) if rings else None


def polygon_area(poly) -> float:
    xs, ys = np.array([p[0] for p in poly]), np.array([p[1] for p in poly])
    return float(abs(np.dot(xs, np.roll(ys, -1)) - np.dot(ys, np.roll(xs, -1))) / 2)


def min_rectangle(poly):
    """Minimum-area bounding rectangle: (centre, long-axis unit vector, long side, short side)."""
    pts = np.array(poly, dtype=float)
    best = None
    for i in range(len(pts)):
        edge = pts[(i + 1) % len(pts)] - pts[i]
        n = np.hypot(*edge)
        if n < 1e-9:
            continue
        u = edge / n
        v = np.array([-u[1], u[0]])
        a, b = pts @ u, pts @ v
        area = (a.max() - a.min()) * (b.max() - b.min())
        if best is None or area < best[0]:
            best = (area, u, v, a.min(), a.max(), b.min(), b.max())
    _, u, v, a0, a1, b0, b1 = best
    centre = u * (a0 + a1) / 2 + v * (b0 + b1) / 2
    la, lb = a1 - a0, b1 - b0
    return (centre, u, la, lb) if la >= lb else (centre, v, lb, la)


def _segment(poly):
    centre, axis, long_side, short_side = min_rectangle(poly)
    a = centre - axis * long_side / 2
    b = centre + axis * long_side / 2
    r = lambda p: (round(float(p[0]), 4), round(float(p[1]), 4))
    return r(a), r(b), float(long_side), float(short_side)


# ---- Swiss Dwellings ---------------------------------------------------------------
def swiss_floors(zip_path: Path, max_floors: int, min_rooms: int = 4):
    """Stream geometries.csv and return the rows of the first `max_floors` floors with enough rooms,
    in file order (deterministic). Stops reading once enough floors are complete."""
    floors: dict[str, list[dict]] = defaultdict(list)
    order: list[str] = []
    with zipfile.ZipFile(zip_path) as z:
        name = next(n for n in z.namelist() if n.endswith("geometries.csv"))
        with z.open(name) as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8", newline=""))
            last = None
            for row in reader:
                f = row["floor_id"]
                if f != last and f not in floors:
                    order.append(f)
                    if len(order) > max_floors * 6:  # enough candidates; rows of a floor are contiguous enough
                        break
                last = f
                floors[f].append(row)
    out = []
    for f in order:
        rows = floors[f]
        rooms = [r for r in rows if r["entity_type"] == "area" and r["entity_subtype"] not in NOT_FLOOR]
        if len(rooms) >= min_rooms:
            out.append((f, rows))
    return out[:max_floors * 3]


def swiss_to_env(floor_id: str, rows: list[dict]) -> Environment:
    walls, openings, rooms, obstacles, notes = [], [], [], [], []
    site = rows[0]["site_id"]
    building = rows[0]["building_id"]
    plan_source = "Swiss Dwellings plan geometry"
    for i, r in enumerate(rows):
        poly = parse_polygon(r["geometry"])
        if not poly:
            continue
        kind, sub = r["entity_type"], r["entity_subtype"]
        height = float(r["height"]) if r.get("height") not in (None, "") else None
        h = dimension(height, "estimated", "Swiss Dwellings element annotation") if height else dimension(None, "unknown")
        if kind == "area":
            if sub in NOT_FLOOR:
                obstacles.append(Obstacle(f"s{i}", sub.lower(), poly, h))
            else:
                rooms.append(Room(f"r{i}", sub.replace("_", " ").title(), sub.lower(), poly))
        elif kind == "separator":
            a, b, _, short = _segment(poly)
            walls.append(Wall(f"w{i}", a, b, dimension(round(short, 3), "measured", plan_source), h, poly))
        elif kind == "opening" and sub in PASSABLE:
            a, b, long_side, short = _segment(poly)
            openings.append(Opening(f"o{i}", "door", a, b, dimension(round(long_side, 3), "measured", plan_source),
                                    round(short, 3)))
        elif kind == "feature":
            obstacles.append(Obstacle(f"f{i}", sub.lower(), poly, h))
    xs = [p[0] for r in rooms for p in r.polygon] + [p[0] for w in walls for p in (w.polygon or [])]
    ys = [p[1] for r in rooms for p in r.polygon] + [p[1] for w in walls for p in (w.polygon or [])]
    bounds = (min(xs) - 0.2, min(ys) - 0.2, max(xs) + 0.2, max(ys) + 0.2)
    env = Environment(
        id=f"swiss-floor-{floor_id}", name=f"Swiss Dwellings floor {floor_id} (site {site}, building {building})",
        source={**SWISS, "source_id": f"floor_id={floor_id}"},
        scale={"basis": "measured", "meters_per_unit": 1.0, "note": "Dataset geometry in metres; not rescaled"},
        bounds=bounds, walls=walls, openings=openings, rooms=rooms, obstacles=obstacles, entities=[],
        outline=None, start={}, notes=notes)
    env.start = choose_start(env)
    return env


# ---- HouseExpo ---------------------------------------------------------------------
def houseexpo_maps(tar_path: Path, limit: int):
    with tarfile.open(tar_path) as tar:
        names = sorted(m for m in tar.getnames() if m.endswith(".json"))[:limit * 4]
        for name in names:
            data = json.loads(tar.extractfile(name).read())
            yield Path(name).stem, data


def houseexpo_to_env(house_id: str, data: dict) -> Environment:
    verts = [(float(x), float(y)) for x, y in data["verts"]]
    rooms = []
    for cat, boxes in (data.get("room_category") or {}).items():
        for j, (x0, y0, x1, y1) in enumerate(boxes):
            rooms.append(Room(f"r-{cat}-{j}", cat.title(), cat, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]))
    xs, ys = [p[0] for p in verts], [p[1] for p in verts]
    env = Environment(
        id=f"houseexpo-{house_id[:12]}", name=f"HouseExpo {house_id[:8]}", source={**HOUSEEXPO, "source_id": house_id},
        scale={"basis": "measured", "meters_per_unit": 1.0, "note": "HouseExpo vertices are in metres; not rescaled"},
        bounds=(min(xs) - 0.2, min(ys) - 0.2, max(xs) + 0.2, max(ys) + 0.2), walls=[], openings=[], rooms=rooms,
        obstacles=[], entities=[], outline=verts, start={},
        notes=["Free-space outline only: wall thickness and doors are not in the source",
               "Room boxes are axis-aligned bounding boxes from the source, not exact room shapes"])
    env.start = choose_start(env)
    return env


# ---- start pose and ground truth -----------------------------------------------------
def choose_start(env: Environment) -> dict:
    """Jaafar's start: the free cell with the most clearance in the largest region it can use.
    Deterministic, chosen from the geometry only."""
    from mapping.grid import clearance, rasterise, reachable
    from mapping.validate import JAAFAR
    grid = rasterise(env, 0.1)
    clear = clearance(grid, unknown_blocks=False)
    ok = clear >= JAAFAR.needed_m + 0.1
    if not ok.any():
        return {}
    best, best_size = None, 0
    seen = np.zeros_like(ok)
    for r, c in zip(*np.nonzero(ok)):
        if seen[r, c]:
            continue
        region = reachable(ok, (r, c))
        seen |= region
        if region.sum() > best_size:
            best, best_size = region, int(region.sum())
    masked = np.where(best, clear, -1)
    r, c = np.unravel_index(int(np.argmax(masked)), masked.shape)
    x, y = grid.centre(int(r), int(c))
    return {"x": round(x, 3), "y": round(y, 3), "yaw": 0.0}


def place_entities(env: Environment, seed: int) -> None:
    """Ground truth for evaluation: a few people and hazards on free floor, drawn from a seeded
    generator. They are simulation targets, never shown to the robots or in previews."""
    from mapping.grid import FREE, clearance, rasterise
    rng = np.random.default_rng(seed)
    grid = rasterise(env, 0.1)
    clear = clearance(grid, unknown_blocks=False)
    cells = np.argwhere((grid.data == FREE) & (clear >= 0.3))
    if len(cells) == 0:
        return
    picks = rng.choice(len(cells), size=min(5, len(cells)), replace=False)
    kinds = ["person", "person", "hazard", "person", "hazard"]
    for k, idx in enumerate(picks):
        x, y = grid.centre(*map(int, cells[idx]))
        env.entities.append(Entity(f"e{k}", kinds[k], round(x, 3), round(y, 3)))


def size_ok(env: Environment, max_m: float = 45.0) -> bool:
    return 4 <= env.width <= max_m and 4 <= env.height <= max_m and math.isfinite(env.width)
