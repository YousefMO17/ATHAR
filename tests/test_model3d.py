"""ATH-404: Mode A extrusion with labelled heights, the Mode B interface, and a valid GLB."""
import json
import struct

import numpy as np
import pytest

from backend import model3d
from mapping.grid import UNKNOWN, rasterise
from mapping.occupancy import LocalMap
from mapping.provider import MapCatalog
from simulation.sensors import RangeSensor
from simulation.world import World


def parse_glb(data: bytes):
    magic, version, total = struct.unpack("<4sII", data[:12])
    assert (magic, version, total) == (b"glTF", 2, len(data))
    json_len, json_type = struct.unpack("<I4s", data[12:20])
    assert json_type == b"JSON" and json_len % 4 == 0
    gltf = json.loads(data[20:20 + json_len])
    bin_len, bin_type = struct.unpack("<I4s", data[20 + json_len:28 + json_len])
    assert bin_type == b"BIN\x00" and bin_len % 4 == 0 and bin_len == gltf["buffers"][0]["byteLength"]
    binary = data[28 + json_len:]
    assert len(binary) == bin_len
    return gltf, binary


def test_glb_is_structurally_valid_and_every_index_points_at_a_vertex():
    scene = model3d.from_plan(MapCatalog().load("synthetic-apartment-a01"))
    gltf, binary = parse_glb(model3d.to_glb(scene))
    assert gltf["asset"]["version"] == "2.0"
    sizes = {5126: 4, 5125: 4}
    comps = {"VEC3": 3, "SCALAR": 1}
    for mesh in gltf["meshes"]:
        prim = mesh["primitives"][0]
        pos = gltf["accessors"][prim["attributes"]["POSITION"]]
        idx = gltf["accessors"][prim["indices"]]
        view = gltf["bufferViews"][idx["bufferView"]]
        assert view["byteOffset"] % 4 == 0 and view["byteOffset"] + view["byteLength"] <= len(binary)
        assert view["byteLength"] == idx["count"] * sizes[idx["componentType"]] * comps[idx["type"]]
        indices = np.frombuffer(binary, dtype=np.uint32, count=idx["count"], offset=view["byteOffset"])
        assert indices.max() < pos["count"] and idx["count"] % 3 == 0
        pv = gltf["bufferViews"][pos["bufferView"]]
        pts = np.frombuffer(binary, dtype=np.float32, count=pos["count"] * 3, offset=pv["byteOffset"]).reshape(-1, 3)
        assert np.allclose(pts.min(axis=0), pos["min"]) and np.allclose(pts.max(axis=0), pos["max"])
    assert {n["extras"]["height_basis"] for n in gltf["nodes"]} <= {"measured", "estimated", "assumed"}


def test_heights_keep_their_basis_and_a_missing_height_is_an_assumption_said_so():
    synthetic = model3d.from_plan(MapCatalog().load("synthetic-apartment-a01"))
    walls = next(p for p in synthetic["parts"] if p["name"] == "walls")
    assert walls["basis"] == "assumed" and "no height" in walls["note"] and walls["height_m"] == model3d.ASSUMED_WALL_M
    # metres and footprint preserved: the walls stay inside the map's bounds (map y -> -Z)
    env = MapCatalog().load("synthetic-apartment-a01")
    xyz = np.array(walls["positions"]).reshape(-1, 3)
    assert xyz[:, 0].min() >= env.bounds[0] - 1e-6 and xyz[:, 0].max() <= env.bounds[2] + 1e-6
    assert (-xyz[:, 2]).min() >= env.bounds[1] - 1e-6 and (-xyz[:, 2]).max() <= env.bounds[3] + 1e-6
    assert xyz[:, 1].min() == 0.0 and xyz[:, 1].max() == pytest.approx(model3d.ASSUMED_WALL_M)


def test_doors_stay_open_in_3d():
    env = MapCatalog().load("synthetic-apartment-a01")
    scene = model3d.from_plan(env)
    walls = next(p for p in scene["parts"] if p["name"] == "walls")
    xyz = np.array(walls["positions"]).reshape(-1, 3)
    for o in env.openings:
        mx, my = (o.a[0] + o.b[0]) / 2, (o.a[1] + o.b[1]) / 2
        # no wall box contains the middle of a doorway
        boxes = xyz.reshape(-1, 24, 3)
        inside = [(b[:, 0].min() < mx < b[:, 0].max()) and (b[:, 2].min() < -my < b[:, 2].max()) for b in boxes]
        assert not any(inside), o.id


def test_discovered_mode_draws_only_what_was_seen():
    env = MapCatalog().load("synthetic-apartment-a01")
    local = LocalMap(rasterise(env).blank(UNKNOWN), "unknown")
    local.integrate((-4.0, -1.5, 0.0), RangeSensor(World(env), 360, 720, 5.0).scan(-4.0, -1.5, 0.0), 5.0)
    scene = model3d.from_discovered(env, local)
    kinds = {p["kind"]: p for p in scene["parts"]}
    assert set(kinds) == {"seen_floor", "discovered_wall"} and kinds["discovered_wall"]["basis"] == "assumed"
    tops = np.array(kinds["seen_floor"]["positions"]).reshape(-1, 24, 3)[:, :4, :]  # each box's top face
    area = sum((q[:, 0].max() - q[:, 0].min()) * (q[:, 2].max() - q[:, 2].min()) for q in tops)
    assert abs(area - local.coverage_m2()) < 0.5        # the floor drawn is the floor seen
    assert area < 0.5 * 84.9                              # the far rooms were not seen, so not drawn


def test_ear_clipping_handles_a_concave_polygon():
    tris = model3d._ear_clip([(0, 0), (2, 0), (2, 2), (1, 1), (0, 2)])
    assert len(tris) == 3 and abs(sum(abs(model3d._area(list(t))) for t in tris) - 3.0) < 1e-9
