"""What ATHAR Core knows of the robots' maps, and how they compare with the ground truth (ATH-502).

Core merges the `sim.map.update` patches each robot publishes into one map per robot and one
combined map, exactly as the robots merge each other's. The evaluation layer is the simulator's:
it compares those maps with the inserted environment's ground truth. Only the engineer sees it, and
it is labelled as evaluation, never fed back to a robot. Every number is measured from the maps; if
there is nothing to measure, the value is None.
"""
from __future__ import annotations

import io

import numpy as np

from mapping.grid import FREE, OCCUPIED, UNKNOWN, clearance, rasterise, reachable
from mapping.occupancy import LocalMap

COLOURS = {"free": (36, 64, 96, 255), "occupied": (226, 234, 244, 255), "unknown": (0, 0, 0, 0),
           "truth_free": (40, 160, 110, 70), "truth_wall": (255, 200, 80, 140)}


class ExplorationView:
    def __init__(self, env, footprints: dict[str, float], start: tuple[float, float]):
        self.env = env
        self.truth = rasterise(env)
        self.maps = {r: LocalMap(self.truth.blank(UNKNOWN), "unknown") for r in ("R01", "R02")}
        self.updates = {"R01": 0, "R02": 0}
        self.bytes = {"R01": 0, "R02": 0}
        self._evaluated: tuple | None = None
        self._evaluation: dict | None = None
        clear = clearance(self.truth, unknown_blocks=False)
        s = self.truth.cell(*start)
        # the floor a robot could ever observe: free cells joined to the start for the smaller footprint
        self.reachable_floor = reachable(clear >= min(footprints.values()), s) if self.truth.inside(*s) else None
        if self.reachable_floor is not None:
            grown = self.reachable_floor.copy()
            for _ in range(int(round(min(footprints.values()) / self.truth.resolution)) + 1):
                pad = np.pad(grown, 1)
                grown = grown | pad[2:, 1:-1] | pad[:-2, 1:-1] | pad[1:-1, 2:] | pad[1:-1, :-2]
            self.reachable_floor = grown & (self.truth.data == FREE)

    def merge(self, robot_id: str, patch: dict, size: int) -> None:
        if robot_id in self.maps:
            m = self.maps[robot_id]
            m.merge(patch)
            m.own = m.seen  # Core's copy of a robot's map holds only that robot's own observations
            self.updates[robot_id] += 1
            self.bytes[robot_id] += size

    def combined(self) -> LocalMap:
        out = LocalMap(self.truth.blank(UNKNOWN), "unknown")
        for m in self.maps.values():
            take = m.seen & ~out.seen
            out.grid.data[take] = m.grid.data[take]
            out.seen |= m.seen
        return out

    def layer(self, name: str) -> LocalMap:
        return self.combined() if name == "combined" else self.maps[name]

    # ---- evaluation against the ground truth (engineer only) ------------------------
    def evaluation(self) -> dict:
        key = tuple(self.updates.values())
        if key == self._evaluated and self._evaluation is not None:
            return self._evaluation
        cell = self.truth.resolution ** 2
        truth_free = self.truth.data == FREE
        floor = self.reachable_floor if self.reachable_floor is not None else truth_free
        out = {"reachable_floor_m2": round(float(floor.sum()) * cell, 2), "layers": {}}
        for name in ("R01", "R02", "combined"):
            m = self.layer(name)
            seen_free = m.seen & (m.grid.data == FREE)
            known = m.seen & (m.grid.data != UNKNOWN)
            wrong_free = seen_free & (self.truth.data == OCCUPIED)
            wrong_occ = m.seen & (m.grid.data == OCCUPIED) & truth_free
            n_known = int(known.sum())
            rooms = []
            for room in self.env.rooms:
                mask = _room_mask(self.truth, room.polygon) & truth_free
                if mask.sum():
                    rooms.append(float((seen_free & mask).sum()) / float(mask.sum()))
            out["layers"][name] = {
                "covered_m2": round(float((seen_free & floor).sum()) * cell, 2),
                "coverage_pct": round(100.0 * float((seen_free & floor).sum()) / float(floor.sum()), 1) if floor.sum() else None,
                "cells_known": n_known,
                "accuracy_pct": round(100.0 * (n_known - int(wrong_free.sum()) - int(wrong_occ.sum())) / n_known, 2) if n_known else None,
                "free_marked_wrongly": int(wrong_free.sum()), "occupied_marked_wrongly": int(wrong_occ.sum()),
                "rooms_seen_half": sum(1 for f in rooms if f >= 0.5), "rooms_total": len(rooms),
            }
        out["map_updates"] = dict(self.updates)
        out["map_bytes"] = dict(self.bytes)
        self._evaluated, self._evaluation = key, out
        return out

    def png(self, name: str, with_truth: bool = False) -> bytes:
        """The layer as an image, north up, one pixel per cell."""
        from PIL import Image
        m = self.layer(name)
        rgba = np.zeros(m.grid.shape + (4,), dtype=np.uint8)
        if with_truth:
            rgba[self.truth.data == FREE] = COLOURS["truth_free"]
            rgba[self.truth.data == OCCUPIED] = COLOURS["truth_wall"]
        rgba[m.seen & (m.grid.data == FREE)] = COLOURS["free"]
        rgba[m.seen & (m.grid.data == OCCUPIED)] = COLOURS["occupied"]
        buf = io.BytesIO()
        Image.fromarray(rgba[::-1]).save(buf, format="PNG", optimize=True)
        return buf.getvalue()


def _room_mask(grid, polygon) -> np.ndarray:
    from mapping.grid import _fill, _points
    mask = np.zeros(grid.shape, dtype=bool)
    px, py = _points(grid)
    _fill(mask, grid, px, py, polygon)
    return mask
