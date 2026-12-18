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


# ---- simulated image (ATH-603) ---------------------------------------------------------------
# A first-person render of the 2D world, column by column, for the media path: walls as shaded
# vertical slices, entities as coloured blobs, floor and ceiling as gradients, plus sensor noise.
# It exists so that media traffic carries real image bytes. It is a synthetic picture, not a photo,
# and nothing is learnt from it.
KIND_COLOUR = {"person": (196, 120, 92), "hazard": (232, 122, 34), "fire": (240, 90, 30)}
ENTITY_HEIGHT = {"person": 0.45, "hazard": 0.7}
WALL_HEIGHT_M = 2.6
EYE_M = 0.35


def render(world, entities, x: float, y: float, yaw: float, size: tuple[int, int], fov_deg: float,
           max_range_m: float, rng: np.random.Generator) -> np.ndarray:
    width, height = size
    sensor = RangeSensor(world, fov_deg, width, max_range_m)
    bearings = sensor.bearings[::-1]  # left to right on screen
    scan = sensor.scan(x, y, yaw)[::-1]
    dist = np.array([r for _, r, _ in scan])
    hit = np.array([h for _, _, h in scan])
    rows = np.arange(height)[:, None]
    horizon = height / 2
    focal = (width / 2) / math.tan(math.radians(fov_deg) / 2)
    img = np.empty((height, width, 3), dtype=np.float32)
    # ceiling and floor gradients
    top = rows < horizon
    shade = np.abs(rows - horizon) / horizon
    img[:] = 0
    img[..., 0] = np.where(top, 40 + 30 * shade, 55 + 70 * shade)
    img[..., 1] = np.where(top, 44 + 30 * shade, 50 + 60 * shade)
    img[..., 2] = np.where(top, 52 + 34 * shade, 45 + 45 * shade)
    # walls
    corrected = np.maximum(dist * np.cos(bearings), 0.05)
    wall_top = horizon - focal * (WALL_HEIGHT_M - EYE_M) / corrected
    wall_bottom = horizon + focal * EYE_M / corrected
    brightness = np.clip(1.0 - corrected / (max_range_m * 1.2), 0.15, 1.0) * hit
    wall = (rows >= wall_top[None, :]) & (rows <= wall_bottom[None, :]) & hit[None, :]
    tone = (170 * brightness)[None, :].repeat(height, 0)
    for c, k in enumerate((1.0, 0.97, 0.9)):
        img[..., c] = np.where(wall, tone * k, img[..., c])
    # entities, nearest last so they cover farther ones
    cols = np.arange(width)
    angles = yaw + bearings
    dx, dy = np.cos(angles), np.sin(angles)
    for e in sorted(entities, key=lambda e: -math.dist((x, y), (e.x, e.y))):
        fx, fy = x - e.x, y - e.y
        b = fx * dx + fy * dy
        disc = b * b - (fx * fx + fy * fy - e.radius_m ** 2)
        t = -b - np.sqrt(np.maximum(disc, 0))
        visible = (disc >= 0) & (t > 0) & (t < dist)
        if not visible.any():
            continue
        tc = np.maximum(t * np.cos(bearings), 0.05)
        h = ENTITY_HEIGHT.get(e.kind, 0.8)
        top_px = horizon - focal * (h - EYE_M) / tc
        bot_px = horizon + focal * EYE_M / tc
        mask = (rows >= top_px[None, :]) & (rows <= bot_px[None, :]) & visible[None, cols]
        colour = KIND_COLOUR.get(e.kind, (120, 100, 80))
        light = np.clip(1.0 - tc / (max_range_m * 1.2), 0.2, 1.0)[None, :]
        for c in range(3):
            img[..., c] = np.where(mask, colour[c] * light, img[..., c])
    img += rng.normal(0, 6.0, size=img.shape)  # sensor noise
    return np.clip(img, 0, 255).astype(np.uint8)
