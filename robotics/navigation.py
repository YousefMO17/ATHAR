"""Robot-side navigation on the robot's own map (ATH-501, ATH-502).

The navigator plans with its own footprint on the map the robot itself holds: the imported map in
LOCAL - KNOWN MAP, or the map it has discovered with its range sensor in LOCAL - UNKNOWN ENVIRONMENT.
It never sees the simulator's ground truth. Unknown cells are never treated as free.

It replans when the goal changes, when its map has changed since the last plan, or when the body is
blocked. It reports a goal it cannot reach instead of driving at a wall.
"""
from __future__ import annotations

import math

import numpy as np

from mapping.grid import OCCUPIED, UNKNOWN, Grid, downsample
from mapping.occupancy import LocalMap
from mapping.planner import Footprint, Planner
from robotics.motion import ARRIVAL_TOLERANCE_M, go_to

VERTEX_TOLERANCE_M = 0.08  # under half a coarse cell diagonal: no cutting of corners
LOOK_AHEAD_M = 0.15  # local guard: the point checked before each forward step
ALIGN_TOLERANCE_M = 0.03  # after a guard stop the first vertex (back onto the path) is really reached
GUARD_LIMIT = 400         # consecutive guard stops (20 s at 50 ms) before the target is called blocked
PLAN_RESOLUTION_M = 0.10


class Navigator:
    def __init__(self, grid: Grid, footprint: Footprint, knowledge: str):
        self.knowledge = knowledge          # "known" or "unknown"
        self.local = LocalMap(grid, knowledge)  # what the robot has seen, and its planning map
        self.grid = grid                    # the robot's own map at full resolution
        self.footprint = footprint
        self._planner: Planner | None = None
        self._planned_version = -1
        self.guard_stops = 0
        self._guard_run = 0   # consecutive guard stops without a forward step
        self._align = False   # re-centre on the planned path before going on (after a guard stop)
        self.goal: tuple[float, float] | None = None
        self.path: list[tuple[float, float]] = []
        self.status = "idle"                # idle, following, arrived, unreachable
        self.reason = ""                    # why a goal is unreachable
        self.replans = 0

    # ---- map ------------------------------------------------------------------------
    @property
    def version(self) -> int:
        return self.local.version

    def map_changed(self) -> None:
        self.local.version += 1

    def traversable(self) -> np.ndarray:
        """Where the robot's centre may be, on the full-resolution grid."""
        p = self.planner()
        f = round(p.grid.resolution / self.grid.resolution)
        out = np.zeros(self.grid.shape, dtype=bool)
        up = np.kron(p.free, np.ones((f, f), dtype=bool))
        rows, cols = min(up.shape[0], out.shape[0]), min(up.shape[1], out.shape[1])
        out[:rows, :cols] = up[:rows, :cols]
        return out

    def planner(self) -> Planner:
        if self._planner is None or self._planned_version != self.version:
            factor = max(1, round(PLAN_RESOLUTION_M / self.grid.resolution))
            self._planner = Planner(downsample(self.grid, factor), self.footprint)
            self._planned_version = self.version
        return self._planner

    def reachable(self, start: tuple[float, float], goal: tuple[float, float]) -> list | None:
        return self.planner().plan(start, goal)

    # ---- following ------------------------------------------------------------------
    def cancel(self) -> None:
        self.goal, self.path, self.status = None, [], "idle"

    def steer(self, pose, goal: tuple[float, float], speed: float, turn: float) -> tuple[float, float, float]:
        """(linear, angular, remaining straight-line distance to the goal). Sets `status`."""
        here = (pose.x_m, pose.y_m)
        remaining = math.dist(here, goal)
        if remaining <= ARRIVAL_TOLERANCE_M:
            self.status = "arrived"
            return 0.0, 0.0, remaining
        if goal != self.goal or self._planned_version != self.version or not self.path:
            self._replan(here, goal)
        if self.status == "unreachable":
            return 0.0, 0.0, remaining
        tolerance = ALIGN_TOLERANCE_M if self._align else VERTEX_TOLERANCE_M
        while len(self.path) > 1 and math.dist(here, self.path[0]) <= tolerance:
            self.path.pop(0)
            self._align, tolerance = False, VERTEX_TOLERANCE_M
        target = self.path[0]
        linear, angular, _ = go_to(pose, target, speed, turn)
        if len(self.path) > 1 and linear == 0.0 and angular == 0.0:
            self.path.pop(0)  # reached an intermediate vertex exactly
            self._align = False
        if linear > 0.0 and not self._ahead_is_clear(pose):
            # Local guard on the robot's own map: never drive deeper towards something it knows of
            # (or has not seen) closer than its footprint. Stop, plan again from here, and first get
            # back onto the planned path (its start cell) instead of skipping that short leg.
            self.guard_stops += 1
            self._guard_run += 1
            self.path, self._align = [], True
            linear = 0.0
            if self._guard_run >= GUARD_LIMIT:
                self.status = "unreachable"
                self.reason = f"blocked by the local guard near ({pose.x_m:.2f}, {pose.y_m:.2f}): too narrow to enter safely"
                self._guard_run = 0
                return 0.0, 0.0, remaining
        elif linear > 0.0:
            self._guard_run = 0
        self.status = "following"
        return linear, angular, remaining

    def _ahead_is_clear(self, pose) -> bool:
        """The look-ahead point keeps the footprint off every wall this robot knows of and every cell it
        has not seen, or at least gets no closer to one than where it stands (moving away is always
        allowed). Measured like the simulator's contact rule, from cell centres on the fine map: the
        straight-line distance used here is never larger than the simulator's chamfer distance, so a
        move this guard allows is one the simulated body allows too, for walls the robot has seen."""
        reach = self.footprint.radius_m + LOOK_AHEAD_M + 0.1
        here = self._wall_distance(pose.x_m, pose.y_m, reach)
        step = self.grid.resolution
        for k in range(1, int(round(LOOK_AHEAD_M / step)) + 1):  # every cell along the way, not only the end
            d = k * step
            ahead = self._wall_distance(pose.x_m + d * math.cos(pose.yaw_rad), pose.y_m + d * math.sin(pose.yaw_rad), reach)
            if ahead < self.footprint.radius_m and ahead <= here:
                return False
        return True

    def _wall_distance(self, x: float, y: float, reach: float) -> float:
        """From the centre of the cell holding (x, y) to the nearest blocking cell centre of this
        robot's own map (occupied, or unknown in UNKNOWN mode), up to `reach`."""
        g = self.grid
        r, c = g.cell(x, y)
        x, y = g.centre(r, c)
        n = int(math.ceil(reach / g.resolution))
        r0, r1 = max(0, r - n), min(g.shape[0], r + n + 1)
        c0, c1 = max(0, c - n), min(g.shape[1], c + n + 1)
        if r0 >= r1 or c0 >= c1:
            return 0.0
        window = g.data[r0:r1, c0:c1]
        rows, cols = np.nonzero((window == OCCUPIED) | (window == UNKNOWN))
        if not len(rows):
            return reach
        cx = g.origin[0] + (cols + c0 + 0.5) * g.resolution
        cy = g.origin[1] + (rows + r0 + 0.5) * g.resolution
        return float(np.sqrt((cx - x) ** 2 + (cy - y) ** 2).min())

    def blocked(self, pose) -> None:
        """The body hit something the map did not show: plan again from here."""
        if self.goal:
            self._replan((pose.x_m, pose.y_m), self.goal)

    def _replan(self, here, goal) -> None:
        self.goal = goal
        self.replans += 1
        planner = self.planner()
        if not planner.traversable(*goal):
            # the planner could end near the goal, but the robot can never stand on it: say so
            # instead of driving the last stretch into a wall
            self.path, self.status = [], "unreachable"
            self.reason = "the target is too close to a wall or obstacle for this robot's footprint" \
                if self.knowledge == "known" or planner.grid.value(*goal) != -1 else "the target is in unexplored space"
            return
        path = planner.plan(here, goal)
        if path is None:
            self.path, self.status, self.reason = [], "unreachable", "no path to the target on the robot's map"
        else:
            # follow every planned vertex, then the last short leg from the goal cell's centre to the goal
            # (after a guard stop the start cell is kept: it is the way back onto the path)
            self.path = (path if self._align else path[1:]) + [goal]
            self.status, self.reason = "following", ""

    def view(self) -> dict:
        return {"knowledge": self.knowledge, "status": self.status, "goal": list(self.goal) if self.goal else None,
                "path": [[round(x, 3), round(y, 3)] for x, y in self.path][:200], "replans": self.replans, "reason": self.reason,
                "footprint_m": self.footprint.radius_m, "map_version": self.version, "guard_stops": self.guard_stops,
                "coverage_m2": self.local.coverage_m2(own=True)}
