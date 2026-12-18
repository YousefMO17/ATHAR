"""Geometry and navigation validation of an environment (ATH-501, ATH-503).

A map is navigation-ready only if it rasterises, Jaafar's start is free for its footprint, and a
meaningful area is reachable. The report also measures where only the smaller scout fits, which is
what makes a deployment worth considering. Footprints are simulation assumptions (config).
"""
from __future__ import annotations

import numpy as np

from mapping.grid import FREE, clearance, rasterise, reachable
from mapping.model import Environment
from mapping.planner import Footprint

JAAFAR = Footprint(0.30, 0.05)   # assumed: physical chassis not measured yet
SFAROOT = Footprint(0.12, 0.05)  # assumed
MIN_REACHABLE_M2 = 8.0
MAX_SIZE_M = 120.0


def validate(env: Environment, jaafar: Footprint = JAAFAR, sfaroot: Footprint = SFAROOT,
             resolution: float = 0.05) -> dict:
    problems, stats = [], {}
    if env.width <= 1 or env.height <= 1 or env.width > MAX_SIZE_M or env.height > MAX_SIZE_M:
        problems.append(f"implausible size {env.width:.1f} x {env.height:.1f} m")
        return {"ok": False, "problems": problems, "stats": stats}
    if not env.walls and not env.outline:
        problems.append("no walls and no outline")
    grid = rasterise(env, resolution)
    clear = clearance(grid, unknown_blocks=False)
    cell_m2 = resolution * resolution
    start = env.start or {}
    if "x" not in start:
        problems.append("no start pose")
        return {"ok": False, "problems": problems, "stats": stats}
    s = grid.cell(start["x"], start["y"])
    if not grid.inside(*s) or clear[s] < jaafar.needed_m:
        problems.append("Jaafar's start pose is not free for its footprint")
        return {"ok": False, "problems": problems, "stats": stats}
    j = reachable(clear >= jaafar.needed_m, s)
    f = reachable(clear >= sfaroot.needed_m, s)
    free = grid.data == FREE
    stats = {
        "width_m": round(env.width, 3), "height_m": round(env.height, 3),
        "free_m2": round(float(free.sum()) * cell_m2, 2),
        "reachable_jaafar_m2": round(float(j.sum()) * cell_m2, 2),
        "reachable_sfaroot_m2": round(float(f.sum()) * cell_m2, 2),
        # space where Jaafar's body would fit but that only the scout can reach: rooms behind a narrow
        # passage, not the strips along walls that Jaafar simply cannot hug
        "sfaroot_only_m2": round(float((f & ~j & (clear >= jaafar.needed_m)).sum()) * cell_m2, 2),
        "rooms": len(env.rooms), "walls": len(env.walls), "openings": len(env.openings),
        "obstacles": len(env.obstacles),
        "narrowest_opening_m": min((o.width["value"] for o in env.openings if o.width["value"]), default=None),
    }
    if stats["reachable_jaafar_m2"] < MIN_REACHABLE_M2:
        problems.append(f"only {stats['reachable_jaafar_m2']} m2 reachable by Jaafar")
    return {"ok": not problems, "problems": problems, "stats": stats}


def sfaroot_only_mask(env: Environment, resolution: float = 0.05):
    """Cells the scout can reach from Jaafar's start but Jaafar cannot: for tests and evaluation."""
    grid = rasterise(env, resolution)
    clear = clearance(grid, unknown_blocks=False)
    s = grid.cell(env.start["x"], env.start["y"])
    return grid, (reachable(clear >= SFAROOT.needed_m, s) & ~reachable(clear >= JAAFAR.needed_m, s)
                  & (clear >= JAAFAR.needed_m))


__all__ = ["validate", "sfaroot_only_mask", "JAAFAR", "SFAROOT", "np"]
