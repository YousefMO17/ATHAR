"""ATH-501: metric environments, occupancy, footprints, A*, collision and robot-side navigation."""
import math
import time

import numpy as np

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
    for path in [*(root / "robotics").rglob("*.py"), *(root / "ai_interfaces").rglob("*.py")]:
        source = path.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(from|import)\s+simulation\b", source, re.M), path.name
        assert "ground_truth=True" not in source and ".entities" not in source, path.name


# ---- dataset maps (ATH-503); skipped where the datasets have not been prepared ---------------
from mapping.datasets import min_rectangle, parse_polygon  # noqa: E402
from mapping.provider import DatasetCacheProvider  # noqa: E402

prepared = DatasetCacheProvider().ids()
needs_maps = pytest.mark.skipif(not prepared, reason="datasets not prepared (scripts/prepare_maps.py)")


def test_wkt_and_rectangle_helpers():
    poly = parse_polygon("POLYGON ((0 0, 4 0, 4 0.2, 0 0.2, 0 0))")
    assert poly == [(0, 0), (4, 0), (4, 0.2), (0, 0.2)]
    _, axis, long_side, short = min_rectangle(poly)
    assert abs(long_side - 4) < 1e-9 and abs(short - 0.2) < 1e-9 and abs(abs(axis[0]) - 1) < 1e-9
    assert parse_polygon("POINT (1 2)") is None


@needs_maps
def test_prepared_maps_keep_their_metric_geometry():
    catalog = MapCatalog()
    for map_id in prepared:
        env = catalog.load(map_id)
        entry = catalog.entry(map_id)
        assert entry["ready"] and env.scale["basis"] == "measured" and env.scale["meters_per_unit"] == 1.0
        assert all(w.thickness["basis"] == "measured" for w in env.walls if w.thickness["value"])
        raw = DatasetCacheProvider().load(map_id)
        assert abs(raw.width - env.width) < 1e-3 and abs(raw.height - env.height) < 1e-3  # translated (0.1 mm rounding), never scaled
        assert "person" not in entry["preview_svg"]


@needs_maps
@needs_broker
def test_jaafar_navigates_a_dataset_floor(mqtt_core):
    map_id = next(m for m in prepared if m.startswith("swiss-"))
    mqtt_core.insert_map(map_id)
    env = mqtt_core.maps.load(map_id)
    nav = Planner(rasterise(env), JAAFAR)
    start = (env.start["x"], env.start["y"])
    goal = next(p for p in ((start[0] + dx, start[1] + dy) for dx in (2.5, -2.5, 0) for dy in (0, 2.5, -2.5))
                if nav.traversable(*p) and nav.plan(start, p))
    done = drive(mqtt_core, mqtt_core.send_command("R01", "GO_TO", {"x_m": round(goal[0], 2), "y_m": round(goal[1], 2)}), 90)
    assert done["status"] == "completed", (done["detail"], goal, mqtt_core.snapshot()["robots"][0]["pose"], mqtt_core.snapshot()["robots"][0]["nav"], env.start)
    assert not [e for e in mqtt_core.snapshot()["events"] if "collision" in e["detail"]]


def test_a_target_against_a_wall_is_refused_not_driven_into():
    from robotics.navigation import Navigator

    class Pose:
        x_m, y_m, yaw_rad = 2.0, 2.5, 0.0

    nav = Navigator(rasterise(apartment_a01()), JAAFAR, "known")
    linear, angular, _ = nav.steer(Pose(), (5.9, 4.0), 0.5, 1.0)  # 0.1 m from the solid kitchen wall
    assert (linear, angular) == (0.0, 0.0) and nav.status == "unreachable" and "too close" in nav.reason
    nav.steer(Pose(), (4.0, 2.5), 0.5, 1.0)
    assert nav.status == "following" and nav.path[-1] == (4.0, 2.5)


def follow(nav, world, start, goal, radius, steps=4000, dt=0.05):
    """A body like the simulator's: it refuses to move deeper into a wall. Returns (pose, contacts)."""
    import math as m
    from robotics.hardware import Pose
    x, y, yaw = start
    contacts = 0
    for _ in range(steps):
        v, w, remaining = nav.steer(Pose(x, y, yaw), goal, 0.5, 1.0)
        if remaining <= 0.05 or nav.status == "unreachable":
            break
        mid = yaw + w * dt / 2
        nx, ny = x + v * dt * m.cos(mid), y + v * dt * m.sin(mid)
        if v and not world.fits(nx, ny, radius) and world.clearance_at(nx, ny) < world.clearance_at(x, y) + 1e-9:
            contacts += 1
            nx, ny = x, y
        x, y, yaw = nx, ny, yaw + w * dt
    return (x, y), contacts


def test_the_scout_enters_a_narrow_passage_from_off_centre_without_stalling():
    """Regression (ATH-603 e2e): at the mouth of the 0.45 m passage, 11 cm off its centre line, the
    local guard stopped Sfaroot again and again. It must re-centre on its path and go through."""
    from robotics.navigation import Navigator
    from simulation.world import World
    env = MapCatalog().load("synthetic-narrow-passage")
    nav = Navigator(rasterise(env), Footprint(0.12, 0.05), "known")
    (x, y), contacts = follow(nav, World(env), (1.24266, -0.11375, 3.12433), (-2.521, -0.136), 0.12)
    assert contacts == 0 and math.dist((x, y), (-2.521, -0.136)) <= 0.06, (x, y, nav.view())


def test_jaafar_does_not_cut_a_doorway_corner():
    """Through a doorway of Apartment A-01 on the known map, with no contact."""
    from robotics.navigation import Navigator
    from simulation.world import World
    env = MapCatalog().load("synthetic-apartment-a01")
    nav = Navigator(rasterise(env), JAAFAR, "known")
    (x, y), contacts = follow(nav, World(env), (-1.934, -0.276, 2.515), (-3.35, 1.5), 0.30)
    assert contacts == 0 and math.dist((x, y), (-3.35, 1.5)) <= 0.06, (x, y, nav.view())


def test_the_guard_checks_every_cell_ahead_not_only_the_end():
    """A wall the robot would brush a few centimetres ahead must stop it; turning away is allowed."""
    from mapping.grid import FREE, OCCUPIED, Grid
    from robotics.hardware import Pose
    from robotics.navigation import Navigator
    data = np.full((40, 40), FREE, dtype=np.int8)
    data[20, 20] = OCCUPIED  # cell centre (1.025, 1.025)
    nav = Navigator(Grid(data, 0.05, (0.0, 0.0)), Footprint(0.30, 0.05), "known")
    assert nav._ahead_is_clear(Pose(1.025, 0.69, 1.5708)) is False   # towards the wall, 0.335 m away
    assert nav._ahead_is_clear(Pose(1.025, 0.69, -1.5708)) is True   # away from it


def test_the_guard_never_allows_a_step_the_simulated_body_refuses():
    """Regression (ATH-406 check, 2026-12-19): near a door jamb the guard measured straight-line
    distance while the simulator's contact rule uses the chamfer clearance, so the guard allowed a
    step the body refused (Jaafar's collision at 98 s in about half the apartment runs). On the
    true map, every step the guard allows must be one the simulated body allows."""
    import random
    from robotics.hardware import Pose
    from robotics.navigation import Navigator
    from simulation.world import World
    env = MapCatalog().load("synthetic-apartment-a01")
    world, nav = World(env), Navigator(rasterise(env), JAAFAR, "known")
    rng = random.Random(1)
    checked = refused = 0
    while checked < 40000:
        x = rng.uniform(env.bounds[0], env.bounds[2])
        y = rng.uniform(env.bounds[1], env.bounds[3])
        here = world.clearance_at(x, y)
        if not (JAAFAR.radius_m <= here <= JAAFAR.radius_m + 0.1):
            continue  # only poses the body can be in, close to a wall
        yaw = rng.uniform(-math.pi, math.pi)
        checked += 1
        if not nav._ahead_is_clear(Pose(x, y, yaw)):
            continue
        for s in (0.0125, 0.025, 0.05):  # one tick at 0.25, 0.5 and 1 m/s
            nx, ny = x + s * math.cos(yaw), y + s * math.sin(yaw)
            if not world.fits(nx, ny, JAAFAR.radius_m) and world.clearance_at(nx, ny) < here + 1e-9:
                refused += 1
                break
    assert refused == 0, f"{refused} of {checked} allowed steps refused by the simulated body"


def test_after_a_guard_stop_off_centre_in_a_gap_the_robot_steps_to_more_room_and_goes_through():
    """Regression (2026-12-19): Sfaroot stopped 14 cm off the centre of the 0.45 m opening, and
    re-centring on its own planning cell put it back in the same place: 400 guard stops, then the
    target was given up and the autonomous run never finished."""
    from robotics.navigation import Navigator
    from simulation.world import World
    env = MapCatalog().load("synthetic-apartment-a01")
    nav = Navigator(rasterise(env), Footprint(0.12, 0.05), "known")
    (x, y), contacts = follow(nav, World(env), (0.12746, 2.5888, -3.08438), (-1.0, 2.72), 0.12, steps=3000)
    assert contacts == 0 and nav.status == "arrived" and nav.guard_stops < 5, (x, y, nav.view())
