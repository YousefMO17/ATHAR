"""ATH-502: range sensing, robots' own maps, frontier exploration and LOCAL autonomy."""
import math
import time

import numpy as np
import pytest

from mapping.grid import FREE, OCCUPIED, UNKNOWN, rasterise
from mapping.occupancy import LocalMap, decode
from mapping.provider import MapCatalog
from simulation.sensors import RangeSensor
from simulation.world import World


def scan_from(env_id, pose, rays=720, rng=5.0):
    env = MapCatalog().load(env_id)
    world = World(env)
    return env, world, RangeSensor(world, 360, rays, rng).scan(*pose)


def test_a_scan_never_marks_a_wall_free_and_unknown_stays_unknown():
    env, world, scan = scan_from("synthetic-apartment-a01", (-4.0, -1.5, 0.0))
    local = LocalMap(rasterise(env).blank(UNKNOWN), "unknown")
    assert local.integrate((-4.0, -1.5, 0.0), scan, 5.0)
    free = local.grid.data == FREE
    assert not (free & (world.grid.data == OCCUPIED)).any()
    assert (local.grid.data == UNKNOWN).sum() > 0.5 * local.grid.data.size  # other rooms are not seen through walls
    assert 15 < local.coverage_m2() < 40


def test_known_map_scans_only_mark_what_was_seen():
    env, _, scan = scan_from("synthetic-apartment-a01", (-4.0, -1.5, 0.0))
    known = rasterise(env)
    local = LocalMap(known, "known")
    before = known.data.copy()
    local.integrate((-4.0, -1.5, 0.0), scan, 5.0)
    assert (local.grid.data == before).all() and 0 < local.seen.sum() < local.seen.size


def test_patches_round_trip_and_never_erase_knowledge():
    env, _, scan = scan_from("synthetic-apartment-a01", (-4.0, -1.5, 0.0))
    a = LocalMap(rasterise(env).blank(UNKNOWN), "unknown")
    a.integrate((-4.0, -1.5, 0.0), scan, 5.0)
    patch = a.patch(full=True)
    assert decode(patch).shape == (patch["rows"], patch["cols"])
    b = LocalMap(rasterise(env).blank(UNKNOWN), "unknown")
    assert b.merge(patch)
    assert (b.grid.data == a.grid.data).all()
    _, _, other = scan_from("synthetic-apartment-a01", (3.0, -2.5, 0.0))
    c = LocalMap(rasterise(env).blank(UNKNOWN), "unknown")
    c.integrate((3.0, -2.5, 0.0), other, 5.0)
    b.merge(c.patch(full=True))
    assert (b.grid.data[a.seen] == a.grid.data[a.seen]).all()  # what b had is kept
    assert a.patch() is None  # nothing changed since the full patch


def test_the_sensor_sees_nothing_through_walls():
    env, world, scan = scan_from("synthetic-narrow-passage", (-4.0, 0.0, 0.0))
    for bearing, rng, hit in scan:
        end = (-4.0 + math.cos(bearing) * rng, math.sin(bearing) * rng)
        assert world.clearance_at(*end) >= 0.0
        if hit:
            assert rng < 5.0


# ---- LOCAL autonomy with real robot processes and a real broker ----------------------------
from backend.broker import BrokerManager  # noqa: E402
from tests.test_sortie import rescue, report  # noqa: E402,F401

needs_broker = pytest.mark.skipif(not BrokerManager.locate(), reason="Mosquitto is not installed")


def autonomy(core):
    return (core.snapshot()["exploration"] or {}).get("autonomy") or {}


def run_autonomy(core, sim_limit_s):
    t = 0.0
    while t < sim_limit_s:
        core.advance(1.0)
        t += 1.0
        time.sleep(0.02)
        with core._lock:
            core._receive()
        if autonomy(core).get("state") in ("COMPLETED", "INCOMPLETE", "ABORTED"):
            return autonomy(core)
    raise AssertionError(f"autonomy not finished in {sim_limit_s} s: {autonomy(core)}; sortie {report(core).get('state')}: "
                         f"{report(core).get('reason')}")


def start_when_ready(core, **kw):
    for _ in range(40):
        core.advance(0.5)
        time.sleep(0.05)
        with core._lock:
            core._receive()
        if core.records["R01"].payload("telemetry.pose"):
            return core.start_autonomy(**kw)
    raise AssertionError("Jaafar never reported a pose")


@needs_broker
def test_jaafar_explores_an_unknown_apartment_deploys_the_scout_through_the_gap_and_recovers_it(rescue):
    core = rescue()
    core.insert_map("synthetic-apartment-a01", "unknown")
    command = start_when_ready(core)
    assert command["status"] != "rejected", command
    final = run_autonomy(core, 1500)
    decisions = [d["decision"] for d in final["decisions"]]
    assert "DEPLOY_SCOUT" in decisions and "RECOVER_SCOUT" in decisions, final
    assert final["state"] == "COMPLETED", final
    assert report(core)["state"] == "DOCKED_OFF" and report(core)["rendezvous"]["version"] >= 1
    evaluation = core.snapshot()["exploration"]["evaluation"]
    layers = evaluation["layers"]
    assert layers["combined"]["free_marked_wrongly"] == 0
    assert layers["R02"]["covered_m2"] > 0 and layers["combined"]["covered_m2"] > layers["R01"]["covered_m2"]
    assert not [e for e in core.snapshot()["events"] if "collision" in e["detail"]]


@needs_broker
def test_narrow_passage_only_the_scout_reaches_and_jaafar_never_drives_into_it(rescue):
    core = rescue()
    core.insert_map("synthetic-narrow-passage", "unknown")
    start_when_ready(core)
    final = run_autonomy(core, 1500)
    layers = core.snapshot()["exploration"]["evaluation"]["layers"]
    assert final["state"] == "COMPLETED", final
    assert layers["R02"]["covered_m2"] > 10 and layers["combined"]["covered_m2"] > layers["R01"]["covered_m2"] + 10
    assert layers["combined"]["free_marked_wrongly"] == 0
    assert not [e for e in core.snapshot()["events"] if "collision" in e["detail"].lower()]


@needs_broker
def test_jaafar_only_known_map_run_completes_without_a_sortie(rescue):
    core = rescue()
    core.insert_map("synthetic-narrow-passage", "known")
    start_when_ready(core, deploy_scout=False)
    final = run_autonomy(core, 1200)
    # Jaafar cannot reach the far side and no scout was allowed: the result says so, never COMPLETED
    assert final["state"] == "INCOMPLETE" and "only Sfaroot could reach" in final["reason"], final
    assert report(core)["state"] == "DOCKED_OFF" and not report(core)["sortie_id"]


@needs_broker
def test_cancelling_the_exploring_mission_aborts_autonomy_and_recalls_the_scout(rescue):
    core = rescue()
    core.insert_map("synthetic-narrow-passage", "unknown")
    command = start_when_ready(core)
    t = 0
    while report(core).get("state") != "COOPERATING":
        core.advance(1.0); time.sleep(0.02); t += 1
        with core._lock:
            core._receive()
        assert t < 600, report(core)
    plan_id = command["params"]["plan_id"]
    core.send_command("R01", "MISSION_CANCEL", {"plan_id": plan_id})
    final = run_autonomy(core, 60)
    assert final["state"] == "ABORTED"
    for _ in range(400):
        core.advance(1.0); time.sleep(0.02)
        with core._lock:
            core._receive()
        if report(core).get("state") == "DOCKED_OFF":
            break
    assert report(core)["state"] == "DOCKED_OFF", report(core)


def test_low_battery_ends_exploration_as_incomplete_never_completed():
    from robotics.explore import Autonomy, Explorer

    class Stub:  # only what exploration_finished reads
        sortie, now = None, 10.0
        events: list = []

        def publish_event(self, code, severity, detail):
            self.events.append(code)

    agent = Stub()
    env = MapCatalog().load("synthetic-apartment-a01")
    from mapping.planner import Footprint
    from robotics.navigation import Navigator
    agent.nav = Navigator(rasterise(env).blank(UNKNOWN), Footprint(0.30, 0.05), "unknown")
    agent.explorer = Explorer(agent.nav, (0.0, 0.0), None, 0.0)
    agent.explorer.done, agent.explorer.stopped_early = True, True
    auto = Autonomy(agent, 0.0, deploy_scout=False, scout_radius_m=0.12)
    auto._scout_checked_version = None
    auto.scout_only_regions = lambda: []
    assert auto.exploration_finished("stopped early: battery low") is None
    assert auto.state == "INCOMPLETE" and "battery" in auto.reason


def test_a_failed_scout_mission_is_recovered_and_the_run_is_incomplete_not_stuck():
    """Regression (2026-12-19): when Sfaroot's mission ended FAILED while Jaafar waited at the
    rendezvous, nobody recalled it and the autonomous run never ended."""
    from types import SimpleNamespace
    from robotics.explore import Autonomy

    class Sortie:
        state, mission_state, jaafar_ready, sync = "COOPERATING", "FAILED", False, {}
        recalled = None

        def _recall(self, why):
            self.recalled, self.state = why, "RENDEZVOUS"

        def changed(self):
            pass

    events, done = [], []
    agent = SimpleNamespace(now=100.0, explorer=None, nav=SimpleNamespace(footprint=SimpleNamespace(margin_m=0.05)),
                            publish_event=lambda code, sev, detail: events.append(code),
                            mission_complete_autonomy=lambda: done.append(True))
    auto = Autonomy(agent, 0.0, True, 0.12)
    auto.state, auto.rendezvous = "AT_RENDEZVOUS", {"version": 1}
    sortie = Sortie()
    auto._meet(sortie)
    assert sortie.recalled and auto.state == "WAITING_FOR_SCOUT" and "AUTONOMY_RECOVER_SCOUT" in events
    sortie.state = "DOCKED_OFF"
    auto._meet(sortie)
    assert auto.state == "INCOMPLETE" and "not finished" in auto.reason and done

    sortie, auto.state = Sortie(), "AT_RENDEZVOUS"
    sortie.mission_state = "PAUSED"  # paused by link loss: nothing recalls by itself (D-30)
    auto._meet(sortie)
    assert sortie.recalled is None and auto.state == "AT_RENDEZVOUS"
