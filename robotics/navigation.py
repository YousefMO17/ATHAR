"""Robot-side navigation on the robot's own map (ATH-501, ATH-502).

The navigator plans with its own footprint on the map the robot itself holds: the imported map in
LOCAL - KNOWN MAP, or the map it has discovered with its range sensor in LOCAL - UNKNOWN ENVIRONMENT.
It never sees the simulator's ground truth. Unknown cells are never treated as free.

It replans when the goal changes, when its map has changed since the last plan, or when the body is
blocked. It reports a goal it cannot reach instead of driving at a wall.
"""
from __future__ import annotations

import math

from mapping.grid import Grid, downsample
from mapping.planner import Footprint, Planner
from robotics.motion import ARRIVAL_TOLERANCE_M, go_to

VERTEX_TOLERANCE_M = 0.15
PLAN_RESOLUTION_M = 0.10


class Navigator:
    def __init__(self, grid: Grid, footprint: Footprint, knowledge: str):
        self.knowledge = knowledge          # "known" or "unknown"
        self.grid = grid                    # the robot's own map at full resolution
        self.footprint = footprint
        self.version = 0                    # bumped whenever the robot's map changes
        self._planner: Planner | None = None
        self._planned_version = -1
        self.goal: tuple[float, float] | None = None
        self.path: list[tuple[float, float]] = []
        self.status = "idle"                # idle, following, arrived, unreachable
        self.replans = 0

    # ---- map ------------------------------------------------------------------------
    def map_changed(self) -> None:
        self.version += 1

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
        while len(self.path) > 1 and math.dist(here, self.path[0]) <= VERTEX_TOLERANCE_M:
            self.path.pop(0)
        target = self.path[0] if len(self.path) > 1 else goal
        linear, angular, _ = go_to(pose, target, speed, turn)
        if len(self.path) > 1 and linear == 0.0 and angular == 0.0:
            self.path.pop(0)  # reached an intermediate vertex exactly
        self.status = "following"
        return linear, angular, remaining

    def blocked(self, pose) -> None:
        """The body hit something the map did not show: plan again from here."""
        if self.goal:
            self._replan((pose.x_m, pose.y_m), self.goal)

    def _replan(self, here, goal) -> None:
        self.goal = goal
        self.replans += 1
        path = self.planner().plan(here, goal)
        if path is None:
            self.path, self.status = [], "unreachable"
        else:
            self.path, self.status = path[1:] or [goal], "following"

    def view(self) -> dict:
        return {"knowledge": self.knowledge, "status": self.status, "goal": list(self.goal) if self.goal else None,
                "path": [[round(x, 3), round(y, 3)] for x, y in self.path][:200], "replans": self.replans,
                "footprint_m": self.footprint.radius_m, "map_version": self.version}
