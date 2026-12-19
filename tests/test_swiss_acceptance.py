"""Regression tests for the defects found in manual acceptance on Swiss Dwellings floors (2026-12-19).

1. The docking approach was a fixed point 1 m behind Jaafar; when Jaafar returned a few centimetres
   and degrees off its deployment pose, that point lay in a wall (floor 43378) and Sfaroot stood still
   in silence until the 300 s timeout (R02_UNRECOVERED).
2. Sfaroot explored only within 8 m of its deployment point, so on large floors the rooms only it can
   reach stayed unexplored, and the run ended after the waypoints were reached.
3. Sfaroot rocked back and forth at a tight viewpoint for over 1,000 s (floor 43314): the guard's
   "no progress" counter reset on every small forward step.
"""
import math
from types import SimpleNamespace

import pytest

from robotics import explore
from robotics.explore import Autonomy
from robotics.hardware import Pose
from robotics.navigation import GUARD_LIMIT, Navigator
from robotics.sortie import SortieManager
from mapping.grid import FREE, Grid
from mapping.planner import Footprint
from simulation.config import SortieSetup

import numpy as np


def manager(fits):
    events = []
    sm = SortieManager(setup=SortieSetup(profile="operational_rescue"), send=lambda n, p: "c1", assign=lambda w: "p1",
                       event=lambda c, s, d: events.append(c), changed=lambda: None, scout_fits=fits)
    sm.bay = (0.0, 0.0, 0.0)  # facing +x: "behind" is -x
    return sm, events


def test_the_approach_moves_closer_when_the_body_does_not_fit_farther_back():
    sm, events = manager(lambda x, y, stand: x >= -0.8 - 1e-9)  # nothing fits beyond 0.8 m behind
    assert sm._approach_distance() == 0.8 and "SCOUT_APPROACH_SHORTENED" in events
    sm, events = manager(lambda x, y, stand: True)
    assert sm._approach_distance() == 1.0 and not events
    sm, events = manager(lambda x, y, stand: False)  # nowhere: say so, keep the configured geometry
    assert sm._approach_distance() == 1.0 and "SCOUT_APPROACH_UNCLEAR" in events


def test_a_stall_without_net_progress_ends_with_a_reason_and_progress_resets_it():
    data = np.full((60, 60), FREE, dtype=np.int8)
    nav = Navigator(Grid(data, 0.05, (0.0, 0.0)), Footprint(0.12, 0.05), "known")
    nav._ahead_is_clear = lambda pose: False  # the guard refuses every forward step
    poses = [Pose(1.0 + 0.04 * (k % 2), 1.0, 0.0) for k in range(GUARD_LIMIT + 5)]  # small steps back and forth
    for p in poses:
        nav.steer(p, (2.5, 1.0), 0.5, 1.0)
        if nav.status == "unreachable":
            break
    assert nav.status == "unreachable" and "no progress" in nav.reason
    nav = Navigator(Grid(data, 0.05, (0.0, 0.0)), Footprint(0.12, 0.05), "known")
    nav._ahead_is_clear = lambda pose: False
    for k in range(GUARD_LIMIT + 50):  # real progress (0.4 m) every 200 ticks: never blocked
        nav.steer(Pose(0.5 + 0.4 * (k // 200), 1.0, 0.0), (2.8, 1.0), 0.5, 1.0)
    assert nav.status != "unreachable"


def test_the_scout_explores_the_whole_reachable_floor_not_a_fixed_radius():
    assert explore.SCOUT_EXPLORE_RADIUS_M is None


def autonomy(summary="no reachable frontier left; 3 viewpoints visited, 0 frontiers set aside", stopped=False):
    events = []
    agent = SimpleNamespace(now=10.0, nav=SimpleNamespace(footprint=SimpleNamespace(margin_m=0.05)),
                            explorer=SimpleNamespace(done=True, stopped_early=stopped, summary=summary),
                            publish_event=lambda c, s, d: events.append(c), mission_complete_autonomy=lambda: None)
    a = Autonomy(agent, 0.0, True, 0.12)
    a.state, a.rendezvous = "WAITING_FOR_SCOUT", {"version": 1}
    return a


@pytest.mark.parametrize("scout, jaafar_stopped, expected", [
    ("no reachable frontier left; 34 viewpoints visited, 0 frontiers set aside", False, "COMPLETED"),
    ("stopped early: battery low; 40 m2 seen, frontiers left unexplored", False, "INCOMPLETE"),
    (None, False, "INCOMPLETE"),
    ("no reachable frontier left; 34 viewpoints visited, 0 frontiers set aside", True, "INCOMPLETE"),
])
def test_waypoints_reached_is_not_exploration_finished(scout, jaafar_stopped, expected):
    a = autonomy(stopped=jaafar_stopped)
    sortie = SimpleNamespace(state="DOCKED_OFF", sync={"phase": "complete"}, scout_exploration=scout, pending=None)
    a._meet(sortie)
    assert a.state == expected and "exploration: Jaafar:" in a.reason and "Sfaroot:" in a.reason


def test_a_failed_return_ends_the_run_with_the_reason_instead_of_waiting():
    a = autonomy()
    sortie = SimpleNamespace(state="COOPERATING", pending=None, sync={},
                             reason="return failed: cannot reach the docking approach (1.00, 2.00): no path")
    a._meet(sortie)
    assert a.state == "INCOMPLETE" and "cannot reach the docking approach" in a.reason


def test_jaafar_records_how_the_scouts_exploration_ended():
    sm, _ = manager(lambda x, y, stand: True)
    sm.plan_id = "p1"
    sm.observe("sim.mission", {"mission": {"plan_id": "p1", "state": "RUNNING", "waypoints": [
        {"waypoint_id": "SC1", "status": "reached", "reason": "no reachable frontier left; 5 viewpoints visited",
         "explore": {"radius_m": None}},
        {"waypoint_id": "RV1", "status": "active", "reason": None}]}}, "s1")
    assert sm.scout_exploration.startswith("no reachable frontier left")


# ---- on the exact floors where the defects were seen (Swiss Dwellings; skipped without the data) ----
from tests.test_navigation import follow, needs_maps  # noqa: E402


@needs_maps
def test_floor_43378_the_scout_can_reach_the_chosen_approach_behind_jaafars_actual_pose():
    from mapping.grid import rasterise
    from mapping.provider import MapCatalog
    from mapping.planner import Planner
    from simulation.world import World
    env = MapCatalog().load("swiss-floor-43378")
    world, grid = World(env), rasterise(env)
    jaafar = Navigator(grid, Footprint(0.30, 0.05), "known")
    scout_planner = Planner(jaafar.planner().grid, Footprint(0.12, 0.05))

    def fits(x, y, stand):
        if stand:
            return scout_planner.traversable(x, y)
        _, at = jaafar._local_clearance(x, y, 0.42)
        return at(x, y) >= 0.14
    sm, events = manager(fits)
    sm.bay = (-1.90, 4.65, -1.93)  # where Jaafar actually stopped at the rendezvous in the failing run
    d = sm._approach_distance()
    assert d < 1.0 and "SCOUT_APPROACH_SHORTENED" in events  # the fixed 1 m point is in a wall here
    target = sm._behind(d)
    scout = Navigator(grid, Footprint(0.12, 0.05), "known")
    (x, y), contacts = follow(scout, world, (-1.471, 5.497, 1.3), target, 0.12, steps=3000)
    assert contacts == 0 and math.dist((x, y), target) <= 0.06, scout.view()


@needs_maps
def test_floor_43314_a_tight_viewpoint_ends_with_a_reason_not_an_endless_stall():
    from mapping.grid import rasterise
    from mapping.provider import MapCatalog
    from simulation.world import World
    env = MapCatalog().load("swiss-floor-43314")
    nav = Navigator(rasterise(env), Footprint(0.12, 0.05), "known")
    _, contacts = follow(nav, World(env), (-7.92, 6.11, 1.0), (-7.977, 6.182), 0.12, steps=3000)
    assert contacts == 0 and nav.status == "unreachable" and "no progress" in nav.reason


def test_a_frontier_that_stays_after_a_look_is_tried_from_other_viewpoints_then_set_aside():
    """Defect 2 (2026-12-19): the explorer dropped a frontier as soon as it reached its viewpoint,
    even when the room behind it stayed unseen; whole rooms were left on large floors."""
    from mapping.grid import UNKNOWN
    from mapping.occupancy import LocalMap
    from robotics.explore import VIEW_TRIES, Explorer
    data = np.full((60, 60), FREE, dtype=np.int8)
    nav = Navigator(Grid(data, 0.05, (0.0, 0.0)).blank(UNKNOWN), Footprint(0.12, 0.05), "unknown")
    nav.local.grid.data[:, :30] = FREE   # the left half is seen and free; the right half stays unseen
    nav.local.seen[:, :30] = True
    nav.local.version += 1  # the planner is rebuilt from the edited map
    ex = Explorer(nav, (0.5, 1.5), None, 0.0)
    goals = []
    for k in range(VIEW_TRIES + 2):
        goal = ex.step(Pose(0.5, 1.5, 0.0), float(k))
        if goal is None:
            break
        goals.append(goal)
        ex.step(Pose(goal[0], goal[1], 0.0), float(k) + 0.5)  # arrived; nothing new is seen (no sensor here)
    assert len(goals) >= 2 and len(set(goals)) == len(goals)  # each new look is from another viewpoint
    assert ex.step(Pose(0.5, 1.5, 0.0), 99.0) is None and ex.set_aside >= 1  # then set aside, and said so
    assert "set aside as not observable" in ex.summary


@needs_maps
def test_floor_43378_the_scout_explores_the_rooms_it_used_to_leave():
    """Offline: Sfaroot's own explorer, navigator and range sensor on floor 43378 (KNOWN MAP)."""
    from mapping.grid import rasterise
    from mapping.provider import MapCatalog
    from robotics.explore import Explorer
    from simulation.sensors import RangeSensor
    from simulation.world import World
    env = MapCatalog().load("swiss-floor-43378")
    world, grid = World(env), rasterise(env)
    nav = Navigator(grid, Footprint(0.12, 0.05), "known")
    sensor = RangeSensor(world, 360, 720, 3.5)
    x, y, yaw, t, scan_at = -1.47, 5.54, 1.2, 0.0, 0.0
    ex = Explorer(nav, (x, y), None, 0.0)
    while t < 1500:
        if t >= scan_at:
            nav.local.integrate((x, y, yaw), sensor.scan(x, y, yaw), 3.5)
            scan_at = t + 0.5
        goal = ex.step(Pose(x, y, yaw), t)
        if goal is None:
            break
        v, om, _ = nav.steer(Pose(x, y, yaw), goal, 0.5, 1.0)
        mid = yaw + om * 0.025
        nx, ny = x + v * 0.05 * math.cos(mid), y + v * 0.05 * math.sin(mid)
        if v and not world.fits(nx, ny, 0.12) and world.clearance_at(nx, ny) < world.clearance_at(x, y):
            nx, ny = x, y
        x, y, yaw, t = nx, ny, yaw + om * 0.05, t + 0.05
    assert ex.done and ex.summary.startswith("no reachable frontier left")
    frontier = nav.local.frontier_mask()
    for gx, gy in [(4.16, 4.18), (-5.1, -6.38)]:  # rooms left unseen behind a dropped frontier before the fix
        r, c = grid.cell(gx, gy)
        assert not frontier[r - 30:r + 30, c - 30:c + 30].any(), (gx, gy)


def test_a_failed_meeting_waypoint_after_a_finished_exploration_is_not_an_unfinished_region():
    """Waypoint failure is not exploration failure (2026-12-19): Sfaroot finished its region, then
    could not reach the RV1 meeting waypoint; it is recalled, and the run can still be COMPLETED."""
    a = autonomy()
    a.state = "AT_RENDEZVOUS"
    recalled = []
    sortie = SimpleNamespace(state="COOPERATING", mission_state="FAILED", jaafar_ready=False, pending=None, sync={"phase": "complete"},
                             scout_exploration="no reachable frontier left; 4 viewpoints visited, 0 frontiers set aside",
                             changed=lambda: None)

    def recall(why):  # as SortieManager._recall: the sortie moves on to RENDEZVOUS
        recalled.append(why)
        sortie.state = "RENDEZVOUS"
    sortie._recall = recall
    a._meet(sortie)
    assert recalled and a.state == "WAITING_FOR_SCOUT" and not getattr(a, "scout_failed", None)
    sortie.state = "DOCKED_OFF"
    a._meet(sortie)
    assert a.state == "COMPLETED" and "a later waypoint failed" in a.reason
