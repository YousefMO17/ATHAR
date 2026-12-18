"""ATH-501: metric environments, occupancy, footprints, A*, collision and robot-side navigation."""
import math
import time

import pytest

from mapping.grid import OCCUPIED, UNKNOWN, rasterise
from mapping.model import Environment, dimension
from mapping.planner import Footprint, Planner, path_length
from mapping.provider import MapCatalog
from mapping.synthetic import BUILTIN, apartment_a01, narrow_passage, obstructed_building
from mapping.validate import JAAFAR, SFAROOT, validate
from simulation.world import World


def test_every_builtin_map_is_valid_and_round_trips(tmp_path):
    for make in BUILTIN.values():
        env = make()
        assert validate(env)["ok"], env.id
        env.save(tmp_path / f"{env.id}.json")
        again = Environment.load(tmp_path / f"{env.id}.json")
        assert again.to_dict() == env.to_dict()


def test_dimensions_carry_their_basis():
    with pytest.raises(ValueError):
        dimension(None, "measured")
    with pytest.raises(ValueError):
        dimension(2.5, "unknown")
    wall = apartment_a01().walls[0]
    assert wall.thickness["basis"] == "measured" and wall.height == dimension(None, "unknown")


def test_centring_translates_without_scaling():
    env = apartment_a01()
    moved = env.centred()
    assert moved.width == env.width and moved.height == env.height
    assert [round(w.length, 6) for w in moved.walls] == [round(w.length, 6) for w in env.walls]
    assert moved.bounds == (-6.0, -4.0, 6.0, 4.0)


@pytest.mark.parametrize("make,goal", [(apartment_a01, (9.0, 7.0)), (narrow_passage, (10.0, 3.0)),
                                       (obstructed_building, (12.0, 3.5))])
def test_the_narrow_part_is_reachable_by_the_scout_only(make, goal):
    env = make()
    grid = rasterise(env)
    start = (env.start["x"], env.start["y"])
    jaafar = Planner(grid, JAAFAR)
    assert jaafar.plan(start, goal) is None
    path = Planner(grid, SFAROOT, jaafar.clear).plan(start, goal)
    assert path and path_length(path) >= math.dist(start, goal) - 0.05  # ends at the goal cell centre
    assert validate(env)["stats"]["sfaroot_only_m2"] > 5


def test_a_path_never_crosses_a_wall():
    env = apartment_a01()
    grid = rasterise(env)
    world = World(env)
    path = Planner(grid, JAAFAR).plan((2.0, 2.5), (9.0, 1.5))  # through the kitchen door
    for (x0, y0), (x1, y1) in zip(path, path[1:]):
        for i in range(21):
            x, y = x0 + (x1 - x0) * i / 20, y0 + (y1 - y0) * i / 20
            assert world.fits(x, y, JAAFAR.radius_m)


def test_unknown_cells_are_never_planned_through():
    env = apartment_a01()
    grid = rasterise(env).blank(UNKNOWN)
    assert Planner(grid, SFAROOT).plan((2.0, 2.5), (4.0, 2.5)) is None


def test_catalog_lists_validated_maps_with_previews():
    catalog = MapCatalog()
    entries = {e["id"]: e for e in catalog.entries()}
    a01 = entries["synthetic-apartment-a01"]
    assert a01["ready"] and a01["preview_svg"].startswith("<svg") and a01["scale"]["basis"] == "measured"
    assert "person" not in a01["preview_svg"]  # ground truth entities are never drawn
    assert catalog.entries("narrow")[0]["id"] == "synthetic-narrow-passage"
    assert catalog.load("synthetic-apartment-a01").bounds == (-6.0, -4.0, 6.0, 4.0)


def test_planning_is_fast_enough_for_the_control_loop():
    env = obstructed_building()
    grid = rasterise(env)
    started = time.perf_counter()
    Planner(grid, SFAROOT).plan((1.5, 3.5), (12.0, 1.0))
    assert time.perf_counter() - started < 5.0  # generous for CI runners; measured locally well below


# ---- with real robot processes and a real broker ------------------------------------------
from backend.broker import BrokerManager  # noqa: E402
from backend.core import Refused  # noqa: E402
from tests.test_mqtt import mqtt_core, wait  # noqa: E402,F401

needs_broker = pytest.mark.skipif(not BrokerManager.locate(), reason="Mosquitto is not installed")


def drive(core, command, sim_s=60.0):
    t = 0.0
    while t < sim_s:
        core.advance(0.5)
        t += 0.5
        time.sleep(0.02)
        with core._lock:
            core._receive()
        found = core.commands[command["id"]]
        if found["status"] in ("completed", "failed", "rejected", "cancelled"):
            return found
    return core.commands[command["id"]]


@needs_broker
def test_jaafar_drives_around_walls_and_refuses_an_unreachable_room(mqtt_core):
    view = mqtt_core.insert_map("synthetic-apartment-a01")
    assert view["knowledge"] == "known" and view["width_m"] == 12.0
    assert any(e["code"] == "MAP_LOADED" for e in mqtt_core.snapshot()["events"])
    kitchen = drive(mqtt_core, mqtt_core.send_command("R01", "GO_TO", {"x_m": 3.0, "y_m": -2.5}))
    assert kitchen["status"] == "completed", kitchen
    nav = mqtt_core.snapshot()["robots"][0]["nav"]
    assert nav["knowledge"] == "known" and nav["replans"] >= 1
    back_room = drive(mqtt_core, mqtt_core.send_command("R01", "GO_TO", {"x_m": 3.0, "y_m": 2.6}))
    assert back_room["status"] == "failed" and "no path" in back_room["detail"]
    assert not [e for e in mqtt_core.snapshot()["events"] if "collision" in e["detail"]]


@needs_broker
def test_a_map_is_not_inserted_over_a_running_simulation(mqtt_core):
    mqtt_core.run()
    try:
        with pytest.raises(Refused, match="pause"):
            mqtt_core.insert_map("synthetic-open-hall")
    finally:
        mqtt_core.pause()


def test_robot_software_never_imports_the_ground_truth():
    """Robots see the world only through their sensors or the map their mode allows (ATH-501)."""
    import pathlib
    import re
    root = pathlib.Path(__file__).resolve().parents[1]
    for path in (root / "robotics").rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(from|import)\s+simulation\b", source, re.M), path.name
        assert "ground_truth=True" not in source and ".entities" not in source, path.name
