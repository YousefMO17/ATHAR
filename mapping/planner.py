"""Footprint-aware A* path planning on an occupancy grid (ATH-501).

A robot is a disc of `radius_m` plus a safety `margin_m` (simulation assumptions until the real
chassis is measured). A cell is traversable when its clearance to the nearest blocking cell is at
least that much. Unknown cells block: a planner never assumes unexplored space is free.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass

import numpy as np

from mapping.grid import Grid, clearance

SQRT2 = math.sqrt(2)


@dataclass(frozen=True)
class Footprint:
    radius_m: float
    margin_m: float = 0.05

    @property
    def needed_m(self) -> float:
        return self.radius_m + self.margin_m


class Planner:
    """Plans on one grid for one footprint. Rebuild it when the grid changes."""

    def __init__(self, grid: Grid, footprint: Footprint, clear: np.ndarray | None = None):
        self.grid, self.footprint = grid, footprint
        self.clear = clearance(grid) if clear is None else clear
        self.free = self.clear >= footprint.needed_m

    def traversable(self, x: float, y: float) -> bool:
        r, c = self.grid.cell(x, y)
        return self.grid.inside(r, c) and bool(self.free[r, c])

    def nearest_free(self, x: float, y: float, within_m: float = 1.0) -> tuple[int, int] | None:
        r0, c0 = self.grid.cell(x, y)
        reach = int(within_m / self.grid.resolution)
        best, best_d = None, math.inf
        for r in range(max(0, r0 - reach), min(self.grid.shape[0], r0 + reach + 1)):
            for c in range(max(0, c0 - reach), min(self.grid.shape[1], c0 + reach + 1)):
                if self.free[r, c] and (d := (r - r0) ** 2 + (c - c0) ** 2) < best_d:
                    best, best_d = (r, c), d
        return best

    def plan(self, start: tuple[float, float], goal: tuple[float, float]) -> list[tuple[float, float]] | None:
        """World-coordinate path from start to goal, or None if the goal is not reachable."""
        s = self.nearest_free(*start, within_m=max(0.5, self.footprint.needed_m * 2))
        g = self.nearest_free(*goal, within_m=0.3)
        if s is None or g is None:
            return None
        cells = self._astar(s, g)
        if cells is None:
            return None
        path = [self.grid.centre(*cell) for cell in self._shortcut(cells)]
        path[0], path[-1] = start, self.grid.centre(*g)
        return path

    def _astar(self, s, g):
        rows, cols = self.free.shape
        # prefer cells away from walls a little: cost grows near the clearance limit
        open_set = [(0.0, 0.0, s)]
        came: dict = {s: None}
        cost = {s: 0.0}
        gr, gc = g
        while open_set:
            _, here_cost, cell = heapq.heappop(open_set)
            if cell == g:
                path = []
                while cell is not None:
                    path.append(cell)
                    cell = came[cell]
                return path[::-1]
            if here_cost > cost[cell]:
                continue
            r, c = cell
            for dr, dc, step in ((1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
                                 (1, 1, SQRT2), (1, -1, SQRT2), (-1, 1, SQRT2), (-1, -1, SQRT2)):
                nr, nc = r + dr, c + dc
                if not (0 <= nr < rows and 0 <= nc < cols) or not self.free[nr, nc]:
                    continue
                if dr and dc and not (self.free[r, nc] and self.free[nr, c]):
                    continue  # no corner cutting
                near_wall = 1.0 + 0.5 * max(0.0, 1 - (self.clear[nr, nc] - self.footprint.needed_m) / 0.3)
                new = here_cost + step * near_wall
                if new < cost.get((nr, nc), math.inf):
                    cost[(nr, nc)] = new
                    came[(nr, nc)] = cell
                    heapq.heappush(open_set, (new + math.hypot(nr - gr, nc - gc), new, (nr, nc)))
        return None

    def _line_free(self, a, b) -> bool:
        (r0, c0), (r1, c1) = a, b
        n = max(abs(r1 - r0), abs(c1 - c0)) * 2 + 1
        for i in range(n + 1):
            t = i / n
            r, c = round(r0 + (r1 - r0) * t), round(c0 + (c1 - c0) * t)
            if not self.free[r, c]:
                return False
        return True

    def _shortcut(self, cells):
        """Keep only the cells needed for straight, collision-free legs."""
        out, i = [cells[0]], 0
        while i < len(cells) - 1:
            j = len(cells) - 1
            while j > i + 1 and not self._line_free(cells[i], cells[j]):
                j -= 1
            out.append(cells[j])
            i = j
        return out


def path_length(path: list[tuple[float, float]]) -> float:
    return sum(math.dist(path[i], path[i + 1]) for i in range(len(path) - 1))
