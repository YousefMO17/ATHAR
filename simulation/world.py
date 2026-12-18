"""The simulated world's ground truth (ATH-501): collision and, later, sensing.

Only the simulator uses this module: the simulated body (collision), the simulated sensors and the
evaluation. Robot software (robotics/) never imports it; robots get a map only through the
navigation knowledge their mode allows (simulation/robot_process.py).
"""
from __future__ import annotations

from mapping.grid import clearance, rasterise
from mapping.model import Environment


class World:
    def __init__(self, env: Environment, resolution: float = 0.05):
        self.env = env
        self.grid = rasterise(env, resolution)
        self.clear = clearance(self.grid, unknown_blocks=False)

    def clearance_at(self, x: float, y: float) -> float:
        r, c = self.grid.cell(x, y)
        return float(self.clear[r, c]) if self.grid.inside(r, c) else 0.0

    def fits(self, x: float, y: float, radius: float) -> bool:
        return self.clearance_at(x, y) >= radius
