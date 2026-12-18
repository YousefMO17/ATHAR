"""Simulated range sensor (ATH-502, ATH-601): ray casting against the world's ground truth.

Only the simulator runs this. The robot receives the scan (bearing, range, hit) and nothing else.
Field of view, ray count and range are assumptions in config, not the specifications of a real
LiDAR, which has not been chosen (HARDWARE_STATUS). No noise yet (known poses, D-50).
"""
from __future__ import annotations

import numpy as np

from mapping.grid import OCCUPIED


class RangeSensor:
    def __init__(self, world, fov_deg: float, rays: int, max_range_m: float):
        self.world = world
        self.max_range_m = max_range_m
        span = np.radians(fov_deg)
        full = fov_deg >= 359.9
        self.bearings = (np.linspace(-np.pi, np.pi, rays, endpoint=False) if full
                         else np.linspace(-span / 2, span / 2, rays))
        self.step = world.grid.resolution * 0.5
        self.samples = np.arange(1, int(max_range_m / self.step) + 1) * self.step

    def scan(self, x: float, y: float, yaw: float) -> list[tuple[float, float, bool]]:
        g = self.world.grid
        angles = yaw + self.bearings
        px = x + np.outer(np.cos(angles), self.samples)
        py = y + np.outer(np.sin(angles), self.samples)
        cols = ((px - g.origin[0]) / g.resolution).astype(int)
        rows = ((py - g.origin[1]) / g.resolution).astype(int)
        inside = (rows >= 0) & (rows < g.shape[0]) & (cols >= 0) & (cols < g.shape[1])
        blocked = np.ones(rows.shape, dtype=bool)
        blocked[inside] = g.data[rows[inside], cols[inside]] == OCCUPIED
        hit = blocked.any(axis=1)
        first = np.argmax(blocked, axis=1)
        ranges = np.where(hit, self.samples[first] - self.step, self.max_range_m)
        return [(float(b), float(max(r, 0.0)), bool(h)) for b, r, h in zip(self.bearings, ranges, hit)]
