"""A robot's own occupancy map, built from its range sensor (ATH-502).

Robot-side and dashboard-side code: it never sees the simulator's ground truth. A scan is a list of
(bearing, range, hit) from the robot's pose; cells along each ray up to the hit become free and seen,
the hit cell becomes occupied. In LOCAL - KNOWN MAP the occupancy comes from the imported plan and a
scan only marks cells as seen. Unknown is never free.

Maps travel between the robots, and to ATHAR Core, as patches: the bounding box of the cells changed
since the last patch, int8 values (-1 = no information, so a patch never erases knowledge), zlib and
base64. Every map shares the frame of the inserted map ("map", metres).
"""
from __future__ import annotations

import base64
import math
import zlib

import numpy as np

from mapping.grid import FREE, OCCUPIED, UNKNOWN, Grid, reachable

ENCODING = "int8-zlib-base64"


class LocalMap:
    def __init__(self, grid: Grid, knowledge: str):
        self.grid = grid                          # occupancy the robot plans on
        self.knowledge = knowledge                # "known" or "unknown"
        self.seen = np.zeros(grid.shape, dtype=bool)   # known to this robot, from any robot
        self.own = np.zeros(grid.shape, dtype=bool)    # seen by this robot's own sensor: what it shares
        self.version = 0
        self._dirty: list[int] | None = None      # r0, c0, r1, c1 changed since the last patch
        self.scans = 0

    # ---- sensing -----------------------------------------------------------------
    def integrate(self, pose: tuple[float, float, float], scan: list[tuple[float, float, bool]],
                  max_range_m: float) -> bool:
        """Add one scan; True if the map the robot plans on changed."""
        x, y, yaw = pose
        res = self.grid.resolution
        step = res * 0.5
        free_r, free_c, hit_r, hit_c = [], [], [], []
        for bearing, rng, hit in scan:
            a = yaw + bearing
            length = min(rng, max_range_m)
            n = max(1, int(length / step))
            d = np.arange(n) * step
            px, py = x + np.cos(a) * d, y + np.sin(a) * d
            free_r.append(((py - self.grid.origin[1]) / res).astype(int))
            free_c.append(((px - self.grid.origin[0]) / res).astype(int))
            if hit:
                hx, hy = x + math.cos(a) * (rng + res * 0.5), y + math.sin(a) * (rng + res * 0.5)
                r, c = self.grid.cell(hx, hy)
                hit_r.append(r)
                hit_c.append(c)
        rows, cols = self.grid.shape
        fr, fc = np.concatenate(free_r), np.concatenate(free_c)
        keep = (fr >= 0) & (fr < rows) & (fc >= 0) & (fc < cols)
        fr, fc = fr[keep], fc[keep]
        hr, hc = np.array(hit_r, dtype=int), np.array(hit_c, dtype=int)
        keep = (hr >= 0) & (hr < rows) & (hc >= 0) & (hc < cols)
        hr, hc = hr[keep], hc[keep]
        before = self.grid.data.copy() if self.knowledge == "unknown" else None
        newly_seen = bool((~self.own[fr, fc]).any() or (len(hr) and (~self.own[hr, hc]).any()))
        self.seen[fr, fc] = True
        self.seen[hr, hc] = True
        self.own[fr, fc] = True
        self.own[hr, hc] = True
        changed = False
        if self.knowledge == "unknown":
            self.grid.data[fr, fc] = np.where(self.grid.data[fr, fc] == OCCUPIED, OCCUPIED, FREE)
            self.grid.data[hr, hc] = OCCUPIED
            self._fill_gaps()
            diff = np.nonzero(before != self.grid.data)
            changed = len(diff[0]) > 0
            if changed:
                self._mark(diff[0].min(), diff[1].min(), diff[0].max(), diff[1].max())
        if newly_seen and len(fr):
            self._mark(min(fr.min(), hr.min() if len(hr) else fr.min()), min(fc.min(), hc.min() if len(hc) else fc.min()),
                       max(fr.max(), hr.max() if len(hr) else fr.max()), max(fc.max(), hc.max() if len(hc) else fc.max()))
        self.scans += 1
        if changed:
            self.version += 1
        return changed

    def _fill_gaps(self) -> None:
        """A cell missed between two neighbouring rays, with seen free cells on at least three of
        its four sides and nothing seen occupied around it, is free. Cells next to anything
        occupied are never filled, so a wall a ray only grazed stays unknown."""
        data = self.grid.data
        free = np.pad(self.seen & (data == FREE), 1)
        occ = np.pad(data == OCCUPIED, 1)
        rows, cols = data.shape
        sides = sum(free[1 + dr:1 + dr + rows, 1 + dc:1 + dc + cols].astype(np.int8)
                    for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        near_occ = np.zeros((rows, cols), dtype=bool)
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                near_occ |= occ[1 + dr:1 + dr + rows, 1 + dc:1 + dc + cols]
        fill = ~self.seen & (data == UNKNOWN) & (sides >= 3) & ~near_occ
        data[fill] = FREE
        self.seen |= fill
        self.own |= fill

    def _mark(self, r0, c0, r1, c1) -> None:
        if self._dirty is None:
            self._dirty = [int(r0), int(c0), int(r1), int(c1)]
        else:
            d = self._dirty
            self._dirty = [min(d[0], int(r0)), min(d[1], int(c0)), max(d[2], int(r1)), max(d[3], int(c1))]

    # ---- coverage and frontiers ------------------------------------------------------
    def coverage_m2(self, own: bool = False) -> float:
        """Known free floor (with `own`, only what this robot's sensor saw), in square metres."""
        mask = self.own if own else self.seen
        return round(float((mask & (self.grid.data == FREE)).sum()) * self.grid.resolution ** 2, 2)

    def frontier_mask(self) -> np.ndarray:
        """Seen free cells next to space that is neither seen nor known to be occupied."""
        seen_free = self.seen & (self.grid.data == FREE)
        # gaps between distant rays are not frontiers: only space beyond the seen area counts
        closed = ~_dilate(~_dilate(self.seen, 1), 1)  # closing: fills one-cell gaps, keeps the boundary
        open_unseen = ~closed & (self.grid.data != OCCUPIED)
        pad = np.pad(open_unseen, 1)
        near = np.zeros_like(open_unseen)
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr or dc:
                    near |= pad[1 + dr:1 + dr + open_unseen.shape[0], 1 + dc:1 + dc + open_unseen.shape[1]]
        return seen_free & near

    # ---- sharing -------------------------------------------------------------------
    def patch(self, full: bool = False) -> dict | None:
        """The changed area (or every known cell with `full`) as a message body; None if nothing changed."""
        if full:
            known = np.nonzero(self.own)
            if not len(known[0]):
                return None
            box = [known[0].min(), known[1].min(), known[0].max(), known[1].max()]
        elif self._dirty is None:
            return None
        else:
            box = self._dirty
        self._dirty = None
        r0, c0, r1, c1 = (int(v) for v in box)
        values = np.where(self.own[r0:r1 + 1, c0:c1 + 1], self.grid.data[r0:r1 + 1, c0:c1 + 1], UNKNOWN).astype(np.int8)
        return {"frame_id": "map", "resolution_m": self.grid.resolution,
                "origin": [round(self.grid.origin[0], 4), round(self.grid.origin[1], 4)],
                "shape": list(self.grid.shape), "r0": r0, "c0": c0, "rows": r1 - r0 + 1, "cols": c1 - c0 + 1,
                "encoding": ENCODING, "data": base64.b64encode(zlib.compress(values.tobytes(), 6)).decode("ascii"),
                "coverage_m2": self.coverage_m2(own=True), "full": full}

    def merge(self, patch: dict) -> bool:
        """Add another robot's observations. Cells this robot already saw keep its own value; a
        patch never makes a known cell unknown. True if the planning map changed."""
        values = decode(patch)
        if values is None or tuple(patch["shape"]) != self.grid.shape:
            return False
        r0, c0 = patch["r0"], patch["c0"]
        window = (slice(r0, r0 + values.shape[0]), slice(c0, c0 + values.shape[1]))
        info = (values != UNKNOWN) & ~self.seen[window]
        if not info.any():
            return False
        changed = False
        if self.knowledge == "unknown":
            current = self.grid.data[window]
            update = info & (current != values)
            if update.any():
                current[update] = values[update]
                changed = True
        self.seen[window] |= info
        if changed:
            self.version += 1
        return changed


def decode(patch: dict) -> np.ndarray | None:
    if patch.get("encoding") != ENCODING:
        return None
    raw = zlib.decompress(base64.b64decode(patch["data"]))
    values = np.frombuffer(raw, dtype=np.int8)
    if values.size != patch["rows"] * patch["cols"]:
        return None
    return values.reshape(patch["rows"], patch["cols"])


def frontier_targets(local: LocalMap, traversable: np.ndarray, start_cell: tuple[int, int],
                     reach_m: float, min_cells: int = 6, ignore: np.ndarray | None = None,
                     avoid: np.ndarray | None = None) -> list[dict]:
    """Frontier clusters and, for each, the nearest cell the robot can stand on within `reach_m` of
    it (a viewpoint), nearest first: [{cell, frontier, size, distance_cells}]. `traversable` is the
    robot's footprint-inflated free mask on the same grid. Frontier cells themselves are next to
    unknown space, which blocks the footprint, so the robot stops short of them and looks.
    `avoid`: cells not to use as viewpoints (ones already tried for a frontier that stayed)."""
    frontier = local.frontier_mask()
    if ignore is not None:
        frontier &= ~ignore
    if not frontier.any():
        return []
    start_cell = nearest(traversable, start_cell, 12) or start_cell  # the robot may stand just off the free set
    dist = _bfs(traversable, start_cell)
    k = max(1, int(math.ceil(reach_m / local.grid.resolution)))
    out, seen = [], np.zeros_like(frontier)
    joined = _dilate(frontier, 2)  # sparse rays leave a broken frontier line: join nearby pieces
    for r, c in zip(*np.nonzero(frontier)):
        if seen[r, c]:
            continue
        cluster = reachable(joined, (r, c)) & frontier
        seen |= cluster
        size = int(cluster.sum())
        if size < min_cells:
            continue
        rows, cols = np.nonzero(cluster)
        r0, r1 = max(rows.min() - k, 0), min(rows.max() + k + 1, frontier.shape[0])
        c0, c1 = max(cols.min() - k, 0), min(cols.max() + k + 1, frontier.shape[1])
        reach = np.isfinite(dist[r0:r1, c0:c1])
        if avoid is not None:
            reach &= ~avoid[r0:r1, c0:c1]
        ring = cluster[r0:r1, c0:c1]
        found = None
        for _ in range(k):  # grow from the frontier until a reachable cell is met: the closest viewpoint
            hits = ring & reach
            if hits.any():
                d = np.where(hits, dist[r0:r1, c0:c1], np.inf)
                found = np.unravel_index(int(np.argmin(d)), d.shape)
                break
            ring = _dilate(ring, 1)
        if found is None:
            continue
        centre = (int(rows[len(rows) // 2]), int(cols[len(cols) // 2]))
        out.append({"cell": (int(found[0] + r0), int(found[1] + c0)), "frontier": centre, "size": size,
                    "distance_cells": float(dist[found[0] + r0, found[1] + c0]), "mask": cluster})
    return sorted(out, key=lambda t: t["distance_cells"])


def nearest(mask: np.ndarray, cell: tuple[int, int], within: int) -> tuple[int, int] | None:
    r0, c0 = cell
    window = mask[max(r0 - within, 0):r0 + within + 1, max(c0 - within, 0):c0 + within + 1]
    hits = np.argwhere(window)
    if not len(hits):
        return None
    off = np.array([max(r0 - within, 0), max(c0 - within, 0)])
    best = hits[np.argmin(((hits + off - np.array(cell)) ** 2).sum(axis=1))] + off
    return int(best[0]), int(best[1])


def _dilate(mask: np.ndarray, k: int) -> np.ndarray:
    out = mask.copy()
    for _ in range(k):
        pad = np.pad(out, 1)
        grown = out.copy()
        for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            grown |= pad[1 + dr:1 + dr + out.shape[0], 1 + dc:1 + dc + out.shape[1]]
        out = grown
    return out


def _bfs(free: np.ndarray, start: tuple[int, int]) -> np.ndarray:
    """Grid distance (8-connected steps) from start over `free`; inf where unreachable. Vectorised
    wavefront: one numpy dilation per step."""
    dist = np.full(free.shape, np.inf)
    if not (0 <= start[0] < free.shape[0] and 0 <= start[1] < free.shape[1]) or not free[start]:
        return dist
    front = np.zeros_like(free)
    front[start] = True
    visited = front.copy()
    step = 0
    while front.any():
        dist[front] = step
        pad = np.pad(front, 1)
        grown = np.zeros_like(front)
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr or dc:
                    grown |= pad[1 + dr:1 + dr + front.shape[0], 1 + dc:1 + dc + front.shape[1]]
        front = grown & free & ~visited
        visited |= front
        step += 1
    return dist
