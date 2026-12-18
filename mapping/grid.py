"""Occupancy grids (ATH-501): rasterised ground truth, robot clearance and footprint-inflated maps.

Cell values: FREE 0, OCCUPIED 100, UNKNOWN -1 (the ROS `nav_msgs/OccupancyGrid` convention, so a
future ROS 2 map can be read the same way). Row 0 is the bottom of the map (minimum y).
"""
from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass

import numpy as np

from mapping.model import Environment

FREE, OCCUPIED, UNKNOWN = 0, 100, -1
DEFAULT_RESOLUTION_M = 0.05
DEFAULT_WALL_M = 0.10  # used only where a wall has no known thickness; the basis says so


@dataclass
class Grid:
    data: np.ndarray  # int8, shape (rows, cols)
    resolution: float
    origin: tuple[float, float]  # world coordinates of the corner of cell (0, 0)

    @property
    def shape(self) -> tuple[int, int]:
        return self.data.shape

    def cell(self, x: float, y: float) -> tuple[int, int]:
        return int((y - self.origin[1]) // self.resolution), int((x - self.origin[0]) // self.resolution)

    def centre(self, row: int, col: int) -> tuple[float, float]:
        return (self.origin[0] + (col + 0.5) * self.resolution, self.origin[1] + (row + 0.5) * self.resolution)

    def inside(self, row: int, col: int) -> bool:
        return 0 <= row < self.data.shape[0] and 0 <= col < self.data.shape[1]

    def value(self, x: float, y: float) -> int:
        r, c = self.cell(x, y)
        return int(self.data[r, c]) if self.inside(r, c) else OCCUPIED

    def blank(self, fill: int) -> "Grid":
        return Grid(np.full(self.data.shape, fill, dtype=np.int8), self.resolution, self.origin)

    def as_list(self) -> dict:
        return {"resolution": self.resolution, "origin": list(self.origin), "rows": self.data.shape[0],
                "cols": self.data.shape[1], "data": self.data.flatten().tolist()}


def _points(grid: Grid) -> tuple[np.ndarray, np.ndarray]:
    rows, cols = grid.shape
    xs = grid.origin[0] + (np.arange(cols) + 0.5) * grid.resolution
    ys = grid.origin[1] + (np.arange(rows) + 0.5) * grid.resolution
    return np.meshgrid(xs, ys)


def _segment_distance(px, py, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = np.clip(((px - ax) * dx + (py - ay) * dy) / length2, 0, 1) if length2 else 0
    return np.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _in_polygon(px, py, polygon) -> np.ndarray:
    inside = np.zeros(px.shape, dtype=bool)
    n = len(polygon)
    for i in range(n):
        (x1, y1), (x2, y2) = polygon[i], polygon[(i + 1) % n]
        crosses = (y1 > py) != (y2 > py)
        with np.errstate(divide="ignore", invalid="ignore"):
            x_at = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
        inside ^= crosses & (px < x_at)
    return inside


def _fill(mask, grid, px, py, polygon) -> None:
    """Set the cells whose centres are inside `polygon`, testing only its bounding box."""
    xs, ys = [p[0] for p in polygon], [p[1] for p in polygon]
    r0, c0 = grid.cell(min(xs), min(ys))
    r1, c1 = grid.cell(max(xs), max(ys))
    r0, c0 = max(r0 - 1, 0), max(c0 - 1, 0)
    r1, c1 = min(r1 + 2, mask.shape[0]), min(c1 + 2, mask.shape[1])
    if r0 < r1 and c0 < c1:
        mask[r0:r1, c0:c1] |= _in_polygon(px[r0:r1, c0:c1], py[r0:r1, c0:c1], polygon)


def rasterise(env: Environment, resolution: float = DEFAULT_RESOLUTION_M) -> Grid:
    """Ground-truth occupancy of an environment. Doors and openings are carved out of the walls."""
    min_x, min_y, max_x, max_y = env.bounds
    cols, rows = math.ceil((max_x - min_x) / resolution), math.ceil((max_y - min_y) / resolution)
    grid = Grid(np.zeros((rows, cols), dtype=np.int8), resolution, (min_x, min_y))
    px, py = _points(grid)
    occupied = np.zeros((rows, cols), dtype=bool)
    if env.outline:
        occupied |= ~_in_polygon(px, py, env.outline)
    elif env.rooms:  # no footprint given: only the rooms (and the doors carved below) are floor
        floor = np.zeros((rows, cols), dtype=bool)
        for r in env.rooms:
            _fill(floor, grid, px, py, r.polygon)
        occupied |= ~floor
    for w in env.walls:
        if w.polygon:
            _fill(occupied, grid, px, py, w.polygon)
            continue
        lo, hi = min(w.a[0], w.b[0]), max(w.a[0], w.b[0])
        half = (w.thickness["value"] or DEFAULT_WALL_M) / 2
        box = (px >= lo - half - resolution) & (px <= hi + half + resolution) & \
              (py >= min(w.a[1], w.b[1]) - half - resolution) & (py <= max(w.a[1], w.b[1]) + half + resolution)
        if box.any():
            occupied[box] |= _segment_distance(px[box], py[box], w.a, w.b) <= half
    for o in env.openings:  # a gap as wide as the opening, deep enough to cut any wall
        if o.width["value"] is None:
            continue
        lo, hi = min(o.a[0], o.b[0]) - 0.5, max(o.a[0], o.b[0]) + 0.5
        box = (px >= lo) & (px <= hi) & (py >= min(o.a[1], o.b[1]) - 0.5) & (py <= max(o.a[1], o.b[1]) + 0.5)
        if box.any():
            ax, ay = o.a
            bx, by = o.b
            length = math.dist(o.a, o.b) or 1e-9
            ux, uy = (bx - ax) / length, (by - ay) / length
            along = (px[box] - ax) * ux + (py[box] - ay) * uy
            across = np.abs(-(px[box] - ax) * uy + (py[box] - ay) * ux)
            depth = max(0.35, (o.depth_m or 0) / 2 + 0.05)
            carve = (along >= 0) & (along <= length) & (across <= depth)
            occupied[box] &= ~carve
    for o in env.obstacles:
        _fill(occupied, grid, px, py, o.polygon)
    grid.data[occupied] = OCCUPIED
    return grid


def clearance(grid: Grid, unknown_blocks: bool = True, cap_m: float = 3.0) -> np.ndarray:
    """Distance in metres from each cell centre to the nearest blocking cell (8-connected chamfer,
    weights 1 and sqrt 2, the same metric as a brushfire), capped at `cap_m`. Outside the grid counts
    as blocking half a cell away. With `unknown_blocks`, unknown cells count as blocking, so a planner
    never treats unexplored space as free."""
    blocking = grid.data == OCCUPIED
    if unknown_blocks:
        blocking |= grid.data == UNKNOWN
    cap = cap_m / grid.resolution
    dist = np.pad(np.where(blocking, 0.0, cap), 1, constant_values=-0.5)
    inner = (slice(1, -1), slice(1, -1))
    rows, cols = grid.shape
    steps = [(dr, dc, 1.0 if dr == 0 or dc == 0 else 1.4142)
             for dr in (-1, 0, 1) for dc in (-1, 0, 1) if dr or dc]
    for _ in range(int(cap) + 2):
        best = dist[inner].copy()
        for dr, dc, w in steps:
            np.minimum(best, dist[1 + dr:1 + dr + rows, 1 + dc:1 + dc + cols] + w, out=best)
        if np.array_equal(best, dist[inner]):
            break
        dist[inner] = best
    return np.minimum(dist[inner], cap) * grid.resolution


def reachable(free: np.ndarray, start: tuple[int, int]) -> np.ndarray:
    """Cells connected to `start` through free cells (8-connected)."""
    rows, cols = free.shape
    seen = np.zeros_like(free, dtype=bool)
    if not (0 <= start[0] < rows and 0 <= start[1] < cols) or not free[start]:
        return seen
    seen[start] = True
    queue = deque([start])
    while queue:
        r, c = queue.popleft()
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                nr, nc = r + dr, c + dc
                if 0 <= nr < rows and 0 <= nc < cols and free[nr, nc] and not seen[nr, nc]:
                    seen[nr, nc] = True
                    queue.append((nr, nc))
    return seen


def downsample(grid: Grid, factor: int) -> Grid:
    """Coarser grid for planning: a coarse cell is occupied if any fine cell is, unknown if any is
    unknown and none is occupied."""
    if factor == 1:
        return grid
    rows, cols = grid.shape[0] // factor, grid.shape[1] // factor
    d = grid.data[:rows * factor, :cols * factor].reshape(rows, factor, cols, factor)
    out = np.full((rows, cols), FREE, dtype=np.int8)
    out[(d == UNKNOWN).any(axis=(1, 3))] = UNKNOWN
    out[(d == OCCUPIED).any(axis=(1, 3))] = OCCUPIED
    return Grid(out, grid.resolution * factor, grid.origin)
