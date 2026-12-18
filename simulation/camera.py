"""Simulated camera (ATH-601). Simulator side only.

The camera looks forward over an assumed field of view. Rays stop at walls (from the world's ground
truth) and at entities (discs). Consecutive rays on the same entity form one blob; now and then a
patch of wall is also reported as a blob (clutter), so a classifier has to reject backgrounds.
Each blob is handed to the robot as (bearing, range, angular width, appearance features). The
entity's kind and id stay here: the robot never receives them (D-55).
"""
from __future__ import annotations

import math

import numpy as np

from simulation.appearance import class_of, features
from simulation.sensors import RangeSensor


class Camera:
    def __init__(self, world, entities, fov_deg: float = 90.0, rays: int = 91, max_range_m: float = 4.0,
                 clutter_rate: float = 0.3, seed: int = 0):
        self.walls = RangeSensor(world, fov_deg, rays, max_range_m)
        self.entities = list(entities)
        self.max_range_m = max_range_m
        self.fov_deg = fov_deg
        self.clutter_rate = clutter_rate
        self.rng = np.random.default_rng(seed)

    def frame(self, x: float, y: float, yaw: float) -> list[dict]:
        scan = self.walls.scan(x, y, yaw)
        hits: list[tuple[int, float] | None] = []
        for bearing, wall_range, _ in scan:
            a = yaw + bearing
            dx, dy = math.cos(a), math.sin(a)
            best = None
            for i, e in enumerate(self.entities):
                # ray-disc intersection: nearest t >= 0 with |p + t d - c| = r
                fx, fy = x - e.x, y - e.y
                b = fx * dx + fy * dy
                c = fx * fx + fy * fy - e.radius_m ** 2
                disc = b * b - c
                if disc < 0:
                    continue
                t = -b - math.sqrt(disc)
                if 0 <= t < wall_range and (best is None or t < best[1]):
                    best = (i, t)
            hits.append(best)
        blobs: list[dict] = []
        run: list[int] = []
        for k in range(len(scan) + 1):
            same = k < len(scan) and hits[k] is not None and run and hits[run[0]][0] == hits[k][0]
            if same:
                run.append(k)
                continue
            if run:
                blobs.append(self._blob(scan, hits, run))
            run = [k] if k < len(scan) and hits[k] is not None else []
        walls = [k for k, (_, r, hit) in enumerate(scan) if hit and hits[k] is None]
        if walls and self.rng.random() < self.clutter_rate:
            k = int(self.rng.choice(walls))
            bearing, r, _ = scan[k]
            blobs.append({"bearing_rad": bearing, "range_m": r, "width_rad": math.radians(self.fov_deg) / len(scan) * 3,
                          "features": features("background", r, self.rng).round(4).tolist()})
        return blobs

    def _blob(self, scan, hits, run: list[int]) -> dict:
        entity = self.entities[hits[run[0]][0]]
        r = min(hits[k][1] for k in run)
        bearing = float(np.mean([scan[k][0] for k in run]))
        width = abs(scan[run[-1]][0] - scan[run[0]][0]) + math.radians(self.fov_deg) / len(scan)
        return {"bearing_rad": bearing, "range_m": round(r, 4), "width_rad": round(width, 5),
                "features": features(class_of(entity.kind), r, self.rng).round(4).tolist()}
