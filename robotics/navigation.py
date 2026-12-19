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

from mapping.grid import Grid, clearance, downsample
from mapping.occupancy import LocalMap
from mapping.planner import Footprint, Planner
from robotics.motion import ARRIVAL_TOLERANCE_M, go_to

VERTEX_TOLERANCE_M = 0.08  # under half a coarse cell diagonal: no cutting of corners
LOOK_AHEAD_M = 0.15  # local guard: the point checked before each forward step
ALIGN_TOLERANCE_M = 0.03  # after a guard stop the first vertex (back onto the path) is really reached
GUARD_LIMIT = 400         # ticks (20 s at 50 ms) after a guard stop without net progress before the target is blocked
STALL_PROGRESS_M = 0.3    # net progress that ends a stall: getting this far from where the guard first stopped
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
        self._stall: list | None = None  # [x, y, ticks]: where the guard first stopped and ticks since,
                                          # until the robot has really moved on (not single small steps)
        self._align = False   # re-centre on the planned path before going on (after a guard stop)
        self._escape: tuple[float, float] | None = None  # where to back away to after a guard stop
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
        self._stall = None

    def steer(self, pose, goal: tuple[float, float], speed: float, turn: float,
              tight_goal: bool = False) -> tuple[float, float, float]:
        """(linear, angular, remaining straight-line distance to the goal). Sets `status`.

        `tight_goal`: the goal is a fixed docking geometry (the approach point behind Jaafar's hatch).
        It may lie inside the planning margin as long as the robot's body fits there on its own map;
        the path then ends with a short last leg under the local guard."""
        self._tight = tight_goal
        here = (pose.x_m, pose.y_m)
        remaining = math.dist(here, goal)
        if remaining <= ARRIVAL_TOLERANCE_M:
            self.status, self._stall = "arrived", None
            return 0.0, 0.0, remaining
        if goal != self.goal:
            self._stall = None
        if self._stall is not None:
            # A stall ends only with real net progress. Small steps back and forth (stepping to more
            # room, then driving into the same narrow place again) do not count as progress.
            if math.dist(here, self._stall[:2]) > STALL_PROGRESS_M:
                self._stall = None
            else:
                self._stall[2] += 1
                if self._stall[2] >= GUARD_LIMIT:
                    self.status, self.path, self._stall = "unreachable", [], None
                    self.reason = (f"blocked by the local guard near ({pose.x_m:.2f}, {pose.y_m:.2f}): no progress for "
                                   f"{GUARD_LIMIT * 0.05:.0f} s, too narrow to pass safely")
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
            # (or has not seen) closer than its footprint. Stop, step away from the walls to where
            # there is more room (if such a point is near), then plan again from there.
            self.guard_stops += 1
            if self._stall is None:
                self._stall = [pose.x_m, pose.y_m, 0]
            self.path, self._align = [], True
            self._escape = self._roomier_point(pose)
            linear = 0.0
        self.status = "following"
        return linear, angular, remaining

    def _ahead_is_clear(self, pose) -> bool:
        """Every half cell up to LOOK_AHEAD_M ahead must keep the footprint off every wall this robot
        has seen and every cell it has not seen, or at least get no closer to one than where it
        stands (moving away is always allowed). Measured with the same chamfer clearance as the
        simulator's contact rule (`mapping.grid.clearance`), on a small window of the robot's own map,
        so a step this guard allows is one the simulated body allows for walls the robot has seen."""
        reach = self.footprint.radius_m + LOOK_AHEAD_M + 0.1
        clear, at = self._local_clearance(pose.x_m, pose.y_m, reach)
        here = at(pose.x_m, pose.y_m)
        x1 = pose.x_m + LOOK_AHEAD_M * math.cos(pose.yaw_rad)
        y1 = pose.y_m + LOOK_AHEAD_M * math.sin(pose.yaw_rad)
        for cx, cy in self._cells_along(pose.x_m, pose.y_m, x1, y1):  # every cell the step can end in
            ahead = at(cx, cy)
            if ahead < self.footprint.radius_m and ahead <= here + 1e-9:
                return False
        return True

    def body_fits(self, x: float, y: float) -> bool:
        """The footprint without its planning margin fits at (x, y) on this robot's own map."""
        _, at = self._local_clearance(x, y, self.footprint.radius_m + LOOK_AHEAD_M + 0.1)
        return at(x, y) >= self.footprint.radius_m

    ESCAPE_M = 0.15
    ESCAPE_GAIN_M = 0.02

    def _roomier_point(self, pose) -> tuple[float, float] | None:
        """The point within ESCAPE_M with the most clearance that the robot can reach in a straight
        line without getting closer to anything on the way (so the guard and the simulated body
        both allow it), if it gains at least ESCAPE_GAIN_M; else None."""
        reach = self.footprint.radius_m + LOOK_AHEAD_M + 0.1
        _, at = self._local_clearance(pose.x_m, pose.y_m, reach)
        here = at(pose.x_m, pose.y_m)
        best, best_clear = None, here + self.ESCAPE_GAIN_M
        for k in range(16):
            a = k * math.pi / 8
            for d in (0.05, 0.10, self.ESCAPE_M):
                x1, y1 = pose.x_m + d * math.cos(a), pose.y_m + d * math.sin(a)
                cells = self._cells_along(pose.x_m, pose.y_m, x1, y1)
                if not cells or any(at(cx, cy) <= here for cx, cy in cells):
                    break  # this direction gets no roomier, or closes in on something first
                end = at(*cells[-1])
                if end >= best_clear:
                    best, best_clear = cells[-1], end
        return best

    def _cells_along(self, x0: float, y0: float, x1: float, y1: float):
        """Centres of every grid cell the segment crosses after the start cell (Amanatides-Woo)."""
        g = self.grid
        res = g.resolution
        r, c = g.cell(x0, y0)
        r_end, c_end = g.cell(x1, y1)
        dx, dy = x1 - x0, y1 - y0
        step_c, step_r = (1 if dx > 0 else -1), (1 if dy > 0 else -1)
        def first(p, o, d, i, s):
            edge = o + (i + (1 if s > 0 else 0)) * res
            return (edge - p) / d if d else math.inf
        t_c, t_r = first(x0, g.origin[0], dx, c, step_c), first(y0, g.origin[1], dy, r, step_r)
        dt_c = res / abs(dx) if dx else math.inf
        dt_r = res / abs(dy) if dy else math.inf
        out = []
        while (r, c) != (r_end, c_end) and min(t_c, t_r) <= 1.0 and len(out) < 64:
            if abs(t_c - t_r) < 1e-12:      # exactly through a corner: both neighbours can be entered
                out.append(g.centre(r, c + step_c))
                out.append(g.centre(r + step_r, c))
                r, c, t_c, t_r = r + step_r, c + step_c, t_c + dt_c, t_r + dt_r
            elif t_c < t_r:
                c, t_c = c + step_c, t_c + dt_c
            else:
                r, t_r = r + step_r, t_r + dt_r
            out.append(g.centre(r, c))
        return out

    def _local_clearance(self, x: float, y: float, reach: float):
        """Chamfer clearance of the window around (x, y) on this robot's own map (occupied and, in
        UNKNOWN mode, unseen cells block), capped at `reach`; and a lookup by world point."""
        g = self.grid
        r, c = g.cell(x, y)
        n = int(math.ceil((reach + LOOK_AHEAD_M) / g.resolution)) + 2
        r0, c0 = max(0, r - n), max(0, c - n)
        r1, c1 = min(g.shape[0], r + n + 1), min(g.shape[1], c + n + 1)
        window = Grid(g.data[r0:r1, c0:c1].copy(), g.resolution,
                      (g.origin[0] + c0 * g.resolution, g.origin[1] + r0 * g.resolution))
        clear = clearance(window, unknown_blocks=True, cap_m=reach + LOOK_AHEAD_M + 0.2)

        def at(px: float, py: float) -> float:
            rr, cc = window.cell(px, py)
            if not window.inside(rr, cc):
                return 0.0
            # The window's own edge counts as blocking in `clearance`, but every queried point is
            # farther than `reach` from it, and nothing beyond `reach` changes a decision: cap there.
            return min(float(clear[rr, cc]), reach)
        return clear, at

    def blocked(self, pose) -> None:
        """The body hit something the map did not show: plan again from here."""
        if self.goal:
            self._replan((pose.x_m, pose.y_m), self.goal)

    def _replan(self, here, goal) -> None:
        self.goal = goal
        self.replans += 1
        planner = self.planner()
        if not planner.traversable(*goal) and not (getattr(self, "_tight", False) and self.body_fits(*goal)):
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
            # (after a guard stop: first the roomier point next to the robot if there is one, else the
            # start cell, which is the way back onto the path)
            if self._align and self._escape:
                self.path = [self._escape] + path[1:] + [goal]
            else:
                self.path = (path if self._align else path[1:]) + [goal]
            self._escape = None
            self.status, self.reason = "following", ""

    def view(self) -> dict:
        return {"knowledge": self.knowledge, "status": self.status, "goal": list(self.goal) if self.goal else None,
                "path": [[round(x, 3), round(y, 3)] for x, y in self.path][:200], "replans": self.replans, "reason": self.reason,
                "footprint_m": self.footprint.radius_m, "map_version": self.version, "guard_stops": self.guard_stops,
                "coverage_m2": self.local.coverage_m2(own=True)}
