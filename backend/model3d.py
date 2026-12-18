"""3D view of an environment (ATH-404): Mode A extrusion, the Mode B interface, glTF/GLB export.

**Mode A: extrusion of 2D geometry.** Walls and obstacles are raised to their heights. Every height
keeps its basis from the map: measured, estimated or assumed. A height the source does not give is
drawn at an assumed value and labelled so. Two sources:

- `plan`: the inserted environment's own geometry. Walls come from the rasterised wall cells
  (doors and openings already carved out), merged into boxes; obstacles are prisms of their
  polygons.
- `discovered`: what the robots mapped (ATH-502): occupied cells at an assumed wall height, seen
  floor as a thin slab. Nothing unseen is drawn.

**Mode B: measured 3D** (depth cameras, 3D LiDAR, ROS 2 meshes). Interface only: `MeasuredGeometry`
says what a source must provide. No source exists yet, and `NO_MEASURED_SOURCE` says so; nothing is
generated in its place.

Coordinates follow glTF: metres, Y up. Map x becomes X, map y becomes -Z, height becomes Y.
The GLB writer follows the glTF 2.0 specification directly; no library is used.
"""
from __future__ import annotations

import dataclasses
import json
import struct
from typing import Protocol

import numpy as np

from mapping.grid import FREE, OCCUPIED, rasterise

ASSUMED_WALL_M = 2.6
ASSUMED_OBSTACLE_M = 0.8
FLOOR_M = 0.02
COLOURS = {"wall": (0.82, 0.84, 0.88), "obstacle": (0.55, 0.42, 0.30), "floor": (0.16, 0.25, 0.38),
           "discovered_wall": (0.88, 0.90, 0.95), "seen_floor": (0.15, 0.30, 0.48)}


class MeasuredGeometry(Protocol):
    """Mode B: what a measured 3D source must provide (not implemented: no such sensor exists yet)."""

    def available(self) -> bool: ...
    def triangles(self) -> tuple[np.ndarray, np.ndarray]: ...   # positions (n, 3) in metres, indices (m, 3)
    def provenance(self) -> dict: ...                            # sensor, time, frame, accuracy if known


NO_MEASURED_SOURCE = ("Mode B (measured 3D from depth cameras or 3D LiDAR) has no source: no such sensor "
                      "is chosen or simulated yet. Only Mode A extrusion is available.")


@dataclasses.dataclass
class Part:
    name: str
    kind: str
    height_m: float
    basis: str          # measured, estimated, assumed
    note: str
    positions: list[float] = dataclasses.field(default_factory=list)
    normals: list[float] = dataclasses.field(default_factory=list)
    indices: list[int] = dataclasses.field(default_factory=list)

    def quad(self, a, b, c, d, n) -> None:
        base = len(self.positions) // 3
        for p in (a, b, c, d):
            self.positions += p
            self.normals += n
        self.indices += [base, base + 1, base + 2, base, base + 2, base + 3]

    def box(self, x0, y0, x1, y1, z0, z1) -> None:
        """An axis-aligned box over map rectangle (x0, y0)-(x1, y1), from height z0 to z1."""
        X0, X1, Z0, Z1 = x0, x1, -y0, -y1  # map y to -Z
        self.quad([X0, z1, Z0], [X1, z1, Z0], [X1, z1, Z1], [X0, z1, Z1], [0, 1, 0])      # top
        self.quad([X0, z0, Z1], [X1, z0, Z1], [X1, z0, Z0], [X0, z0, Z0], [0, -1, 0])     # bottom
        self.quad([X0, z0, Z0], [X1, z0, Z0], [X1, z1, Z0], [X0, z1, Z0], [0, 0, 1])      # map south
        self.quad([X1, z0, Z1], [X0, z0, Z1], [X0, z1, Z1], [X1, z1, Z1], [0, 0, -1])     # map north
        self.quad([X0, z0, Z1], [X0, z0, Z0], [X0, z1, Z0], [X0, z1, Z1], [-1, 0, 0])     # west
        self.quad([X1, z0, Z0], [X1, z0, Z1], [X1, z1, Z1], [X1, z1, Z0], [1, 0, 0])      # east

    def prism(self, polygon, z0, z1) -> None:
        """A vertical prism over a simple polygon (ear clipping for the caps)."""
        pts = [tuple(p) for p in polygon]
        if len(pts) > 3 and pts[0] == pts[-1]:
            pts = pts[:-1]
        if _area(pts) < 0:
            pts = pts[::-1]  # counter-clockwise in map coordinates
        for tri in _ear_clip(pts):
            base = len(self.positions) // 3
            for (x, y) in tri:
                self.positions += [x, z1, -y]
                self.normals += [0, 1, 0]
            self.indices += [base, base + 2, base + 1]  # map y -> -Z flips the winding
        for i in range(len(pts)):
            (ax, ay), (bx, by) = pts[i], pts[(i + 1) % len(pts)]
            nx, ny = by - ay, -(bx - ax)
            length = (nx * nx + ny * ny) ** 0.5 or 1.0
            n = [nx / length, 0, -ny / length]
            self.quad([ax, z0, -ay], [bx, z0, -by], [bx, z1, -by], [ax, z1, -ay], n)


def _area(pts) -> float:
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                     for i in range(len(pts)))


def _ear_clip(pts):
    idx = list(range(len(pts)))
    out = []
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = pts[i0], pts[i1], pts[i2]
            if (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) <= 0:
                continue  # reflex
            if any(_inside(pts[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            out.append((a, b, c))
            idx.pop(k)
            break
        else:
            break  # degenerate polygon: stop rather than loop
    if len(idx) == 3:
        out.append(tuple(pts[i] for i in idx))
    return out


def _inside(p, a, b, c) -> bool:
    def s(p1, p2, p3):
        return (p1[0] - p3[0]) * (p2[1] - p3[1]) - (p2[0] - p3[0]) * (p1[1] - p3[1])
    d1, d2, d3 = s(p, a, b), s(p, b, c), s(p, c, a)
    return not ((d1 < 0 or d2 < 0 or d3 < 0) and (d1 > 0 or d2 > 0 or d3 > 0))


def rectangles(mask: np.ndarray) -> list[tuple[int, int, int, int]]:
    """Cover the True cells with few rectangles (row runs merged downwards): (r0, c0, r1, c1), inclusive."""
    open_: dict[tuple[int, int], int] = {}
    out = []
    rows, cols = mask.shape
    for r in range(rows + 1):
        runs = set()
        if r < rows:
            row = mask[r]
            c = 0
            while c < cols:
                if row[c]:
                    c1 = c
                    while c1 + 1 < cols and row[c1 + 1]:
                        c1 += 1
                    runs.add((c, c1))
                    c = c1 + 1
                else:
                    c += 1
        for key in list(open_):
            if key not in runs:
                out.append((open_.pop(key), key[0], r - 1, key[1]))
        for key in runs:
            open_.setdefault(key, r)
    return out


def _height(dimensions: list[dict], assumed: float) -> tuple[float, str, str]:
    """The most common height and its basis; a missing one is an assumption, said so."""
    known = [(d["value"], d["basis"]) for d in dimensions if d and d.get("value")]
    if not known:
        return assumed, "assumed", f"the source gives no height; drawn at an assumed {assumed} m"
    value, basis = max(set(known), key=known.count)
    note = f"{basis} height from the source" + ("" if len(set(known)) == 1 else "; heights differ, the most common is used")
    return float(value), basis, note


def _cells_to_part(mask, grid, part: Part, z0: float, z1: float) -> None:
    res, (ox, oy) = grid.resolution, grid.origin
    for r0, c0, r1, c1 in rectangles(mask):
        part.box(ox + c0 * res, oy + r0 * res, ox + (c1 + 1) * res, oy + (r1 + 1) * res, z0, z1)


def from_plan(env) -> dict:
    walls_only = dataclasses.replace(env, outline=None, rooms=[], obstacles=[], entities=[])
    grid = rasterise(walls_only)
    h, basis, note = _height([w.height for w in env.walls], ASSUMED_WALL_M)
    walls = Part("walls", "wall", h, basis, note)
    _cells_to_part(grid.data == OCCUPIED, grid, walls, 0.0, h)
    min_x, min_y, max_x, max_y = env.bounds
    floor = Part("floor", "floor", FLOOR_M, "assumed", "a thin slab marking the map's extent")
    floor.box(min_x, min_y, max_x, max_y, -FLOOR_M, 0.0)
    parts = [floor, walls]
    for o in env.obstacles:
        oh, ob, on = _height([o.height], ASSUMED_OBSTACLE_M)
        p = Part(f"obstacle {o.id} ({o.kind})", "obstacle", oh, ob, on)
        p.prism(o.polygon, 0.0, oh)
        parts.append(p)
    return _scene(env, "plan", parts)


def from_discovered(env, local_map) -> dict:
    """The robots' discovered map: occupied cells at an assumed height, seen free floor as a slab."""
    grid, seen = local_map.grid, local_map.seen
    walls = Part("discovered walls", "discovered_wall", ASSUMED_WALL_M, "assumed",
                 "height not sensed (2D range sensor): drawn at an assumed value")
    _cells_to_part(seen & (grid.data == OCCUPIED), grid, walls, 0.0, ASSUMED_WALL_M)
    floor = Part("seen floor", "seen_floor", FLOOR_M, "assumed", "floor the robots have seen")
    _cells_to_part(seen & (grid.data == FREE), grid, floor, -FLOOR_M, 0.0)
    return _scene(env, "discovered", [floor, walls])


def _scene(env, source: str, parts: list[Part]) -> dict:
    return {"map_id": env.id, "name": env.name, "source": source, "mode": "A",
            "frame": "glTF: metres, Y up; map x -> X, map y -> -Z",
            "label": "Mode A: extruded 2D geometry with labelled heights; not a measured 3D model",
            "parts": [{"name": p.name, "kind": p.kind, "colour": COLOURS[p.kind], "height_m": p.height_m,
                       "basis": p.basis, "note": p.note, "positions": [round(v, 4) for v in p.positions],
                       "normals": p.normals, "indices": p.indices} for p in parts if p.indices]}


def to_glb(scene: dict) -> bytes:
    """glTF 2.0 binary: one mesh and node per part; each node's `extras` carries height and basis."""
    bin_ = bytearray()
    views, accessors, meshes, nodes, materials = [], [], [], [], []

    def add(data: bytes, target: int) -> int:
        while len(bin_) % 4:
            bin_.append(0)
        views.append({"buffer": 0, "byteOffset": len(bin_), "byteLength": len(data), "target": target})
        bin_.extend(data)
        return len(views) - 1

    for i, p in enumerate(scene["parts"]):
        pos = np.array(p["positions"], dtype=np.float32).reshape(-1, 3)
        nor = np.array(p["normals"], dtype=np.float32).reshape(-1, 3)
        idx = np.array(p["indices"], dtype=np.uint32)
        accessors.append({"bufferView": add(pos.tobytes(), 34962), "componentType": 5126, "count": len(pos),
                          "type": "VEC3", "min": pos.min(axis=0).tolist(), "max": pos.max(axis=0).tolist()})
        accessors.append({"bufferView": add(nor.tobytes(), 34962), "componentType": 5126, "count": len(nor), "type": "VEC3"})
        accessors.append({"bufferView": add(idx.tobytes(), 34963), "componentType": 5125, "count": len(idx), "type": "SCALAR"})
        materials.append({"name": p["kind"], "pbrMetallicRoughness": {
            "baseColorFactor": [*p["colour"], 1.0], "metallicFactor": 0.0, "roughnessFactor": 0.9}})
        meshes.append({"name": p["name"], "primitives": [{
            "attributes": {"POSITION": 3 * i, "NORMAL": 3 * i + 1}, "indices": 3 * i + 2, "material": i}]})
        nodes.append({"name": p["name"], "mesh": i,
                      "extras": {"height_m": p["height_m"], "height_basis": p["basis"], "note": p["note"]}})
    gltf = {"asset": {"version": "2.0", "generator": "ATHAR model3d (ATH-404)"},
            "scene": 0, "scenes": [{"name": scene["name"], "nodes": list(range(len(nodes))),
                                    "extras": {"map_id": scene["map_id"], "source": scene["source"],
                                               "mode": scene["mode"], "label": scene["label"]}}],
            "nodes": nodes, "meshes": meshes, "materials": materials, "accessors": accessors,
            "bufferViews": views, "buffers": [{"byteLength": len(bin_)}]}
    while len(bin_) % 4:
        bin_.append(0)
    gltf["buffers"][0]["byteLength"] = len(bin_)
    text = json.dumps(gltf, separators=(",", ":")).encode("utf-8")
    text += b" " * (-len(text) % 4)
    total = 12 + 8 + len(text) + 8 + len(bin_)
    return (struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<I4s", len(text), b"JSON") + text
            + struct.pack("<I4s", len(bin_), b"BIN\x00") + bytes(bin_))
