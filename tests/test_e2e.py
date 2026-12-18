"""The whole application: launcher, backend, two robot processes and the dashboard in Chrome.

Needs a built dashboard and an installed Google Chrome. Set ATHAR_SCREENSHOTS to a folder to keep
pictures of every page.
"""
import csv
import os
import re
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
DIST = ROOT / "dashboard" / "dist" / "index.html"
pytestmark = [pytest.mark.e2e,
              pytest.mark.skipif(not DIST.exists(), reason="the dashboard is not built")]


def launcher(env, *arguments):
    return subprocess.run([sys.executable, ROOT / "scripts" / "athar_launcher.py", *arguments],
                          env=env, capture_output=True, text=True, timeout=90)


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(scope="module")
def running(tmp_path_factory):
    port = free_port()
    data_dir = tmp_path_factory.mktemp("athar")
    # These tests drive both robots directly: Engineering Lab (Operational Rescue has its own tests)
    (data_dir / "settings.json").write_text('{"start_scenario": "stationary"}', encoding="utf-8")
    env = {**os.environ, "ATHAR_PORT": str(port), "ATHAR_BROKER_PORT": str(free_port()),
           "ATHAR_DATA_DIR": str(data_dir)}
    started = launcher(env, "start", "--no-browser")
    assert started.returncode == 0, started.stderr
    yield f"http://127.0.0.1:{port}", env
    stopped = launcher(env, "stop")
    assert stopped.returncode == 0 and "has stopped" in stopped.stdout


@pytest.fixture(scope="module")
def page(running):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        page.set_default_timeout(10_000)
        problems = []
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.on("request", lambda r: None if r.url.startswith((running[0], "data:", "blob:"))
                else problems.append(f"external request {r.url}"))
        page.goto(running[0])
        yield page
        browser.close()
        assert problems == []


def api(page, path):
    return page.evaluate("path => fetch('/api' + path).then(r => r.json())", path)


def post(page, path, body=None):
    return page.evaluate("""([path, body]) => fetch('/api' + path, {method: 'POST',
        headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body ?? {})}).then(r => r.json())""",
                         [path, body])


def robot(page, robot_id):
    return api(page, f"/robots/{robot_id}")


def until(condition, timeout_s=20):
    deadline = time.monotonic() + timeout_s
    while not (value := condition()):
        assert time.monotonic() < deadline, "condition not reached"
        time.sleep(0.1)
    return value


def settled_pose(page, robot_id):
    """The reported pose if it is unchanged 0.4 s later, else None."""
    first = robot(page, robot_id)["pose"]
    time.sleep(0.4)
    return first if robot(page, robot_id)["pose"] == first else None


def open_page(page, name):
    page.get_by_role("navigation").get_by_role("link", name=name, exact=True).click()
    page.get_by_role("heading", name=name, level=1).wait_for()


def shot(page, name):
    if folder := os.environ.get("ATHAR_SCREENSHOTS"):
        page.wait_for_timeout(400)
        page.screenshot(path=Path(folder) / f"{name}.png")


def test_second_start_reuses_the_running_instance(running):
    base, env = running
    again = launcher(env, "start", "--no-browser")
    assert again.returncode == 0 and "already running" in again.stdout


def test_operator_session(page, tmp_path):
    # Two independently running runtimes.
    for name in ("Jaafar", "Sfaroot"):
        card = page.get_by_role("region", name=name, exact=True)
        card.get_by_text("Process running").wait_for()
        card.get_by_text("Virtual").wait_for()
    assert robot(page, "R01")["process"]["pid"] != robot(page, "R02")["process"]["pid"]

    # Choosing a target on the map sends nothing.
    open_page(page, "Mission Control")
    page.get_by_role("button", name="Run", exact=True).click()
    area = page.get_by_test_id("map-area").bounding_box()
    page.mouse.click(area["x"] + area["width"] * 0.7, area["y"] + area["height"] * 0.3)
    page.get_by_test_id("draft-target").wait_for()
    assert robot(page, "R01")["target"] is None
    page.get_by_role("button", name="Clear").click()

    # Drive Jaafar by holding the button; Sfaroot must not move.
    other = robot(page, "R02")["pose"]
    start = robot(page, "R01")["pose"]["x_m"]
    page.get_by_role("tab", name="Jaafar").click()
    forward = page.get_by_role("button", name="Forward")
    forward.hover()
    page.mouse.down()
    until(lambda: robot(page, "R01")["pose"]["x_m"] > start + 1)  # longer than one lease
    page.mouse.up()
    until(lambda: robot(page, "R01")["movement"] == "stationary")
    stopped = robot(page, "R01")
    assert stopped["linear_mps"] == 0
    # The marker follows the last pose message, which can arrive a moment after the stop report.
    until(lambda: abs(float(page.get_by_test_id("marker-R01").get_attribute("data-x"))
                      - robot(page, "R01")["pose"]["x_m"]) <= 0.02, timeout_s=5)
    assert robot(page, "R02")["pose"] == other

    # Send Sfaroot to a target and watch it approach gradually.
    page.get_by_role("tab", name="Sfaroot").click()
    page.get_by_label("Target X").fill("6")
    page.get_by_label("Target Y").fill("-3.5")
    page.get_by_role("button", name="Go to target").click()
    page.get_by_test_id("target-R02").wait_for()
    distances = []
    while len(distances) < 6:
        distances.append(until(lambda: robot(page, "R02")["remaining_m"]))
        time.sleep(0.4)
    assert distances == sorted(distances, reverse=True) and distances[0] - distances[-1] < 2
    page.set_viewport_size({"width": 1920, "height": 1080})
    shot(page, "mission-control")
    page.set_viewport_size({"width": 1366, "height": 768})
    shot(page, "mission-control-1366")

    # Stop it before it arrives.
    page.get_by_role("region", name="Robot control").get_by_role("button", name="STOP").click()
    until(lambda: robot(page, "R02")["movement"] == "stationary")
    halted = robot(page, "R02")["pose"]
    time.sleep(0.6)
    assert robot(page, "R02")["pose"] == halted and halted["x_m"] < 5
    page.get_by_text("cancelled", exact=True).first.wait_for()

    # Power it off: the process stays, telemetry stops.
    page.get_by_role("button", name="Switch Sfaroot off").click()
    until(lambda: robot(page, "R02")["power"] == "off")
    count = robot(page, "R02")["received"]
    time.sleep(1.5)
    view = robot(page, "R02")
    assert view["received"] == count and view["process"]["status"] == "running"
    assert page.get_by_role("button", name="Forward").is_disabled()
    open_page(page, "Overview")
    page.get_by_text("No data, robot is off").wait_for()


def click_map(page, x_m, y_m):
    """Click the simulated point (x, y). The default view shows the 20 x 12 m area whole."""
    area = page.get_by_test_id("map-area").bounding_box()
    page.mouse.click(area["x"] + (x_m + 10) / 20 * area["width"], area["y"] + (6 - y_m) / 12 * area["height"])


def order_reached(mission):
    reached = sorted((w for w in mission["waypoints"] if w["status"] == "reached"), key=lambda w: w["at_s"])
    return [w["waypoint_id"] for w in reached]


def test_waypoint_missions_from_the_map(page):
    post(page, "/experiment", {"scenario_id": "stationary"})
    open_page(page, "Mission Control")
    page.get_by_role("button", name="Reset view").click()
    page.get_by_role("radio", name="Waypoint mission").click()
    table = page.get_by_test_id("waypoint-table")

    # Five points for Jaafar, clicked on the map, then J5 moved to the front.
    page.get_by_role("tab", name="Jaafar").click()
    jaafar = {"J1": (-2, 4), "J2": (2, 4.5), "J3": (5, 2), "J4": (2, 0.5), "J5": (-1, 3)}
    for x, y in jaafar.values():
        click_map(page, x, y)
    for _ in range(4):
        page.get_by_role("button", name="Move J5 up").click()
    assert table.locator("tbody tr td:nth-child(2)").all_inner_texts() == ["J5", "J1", "J2", "J3", "J4"]
    assert page.get_by_test_id("waypoint-J5").get_attribute("data-label") == "1"
    assert robot(page, "R01")["mission"] is None  # planning sends nothing

    # Three different points for Sfaroot, started first.
    page.get_by_role("tab", name="Sfaroot").click()
    for x, y in ((0, -4), (4, -4.5), (-2, -3)):
        click_map(page, x, y)
    page.get_by_role("button", name="Start mission (3)").click()
    page.get_by_role("tab", name="Jaafar").click()
    page.get_by_role("button", name="Start mission (5)").click()
    page.get_by_test_id("mission-status").wait_for()
    page.get_by_role("button", name="2x", exact=True).click()
    page.get_by_role("button", name="Run", exact=True).click()

    # Pausing Jaafar does not touch Sfaroot.
    until(lambda: robot(page, "R01")["mission"]["progress"]["reached"] >= 1)
    page.get_by_role("button", name="Pause mission").last.click()
    until(lambda: robot(page, "R01")["mission"]["state"] == "PAUSED")
    # The PAUSED report can arrive just before the pose of the tick in which Jaafar stopped (separate
    # MQTT messages): take the pose once it has settled, then it must not change.
    held = until(lambda: settled_pose(page, "R01"), timeout_s=5)
    sfaroot = robot(page, "R02")["distance_m"]
    time.sleep(1)
    assert robot(page, "R01")["pose"] == held
    assert robot(page, "R02")["mission"]["state"] == "RUNNING" and robot(page, "R02")["distance_m"] > sfaroot
    page.get_by_role("button", name="Resume mission").click()
    until(lambda: robot(page, "R01")["mission"]["progress"]["reached"] >= 2)
    page.get_by_role("tab", name="Sfaroot").click()
    page.get_by_role("tab", name="Jaafar").click()
    page.set_viewport_size({"width": 1920, "height": 1080})
    shot(page, "waypoint-mission")
    page.set_viewport_size({"width": 1366, "height": 768})

    done = lambda r: robot(page, r)["mission"]["state"] == "COMPLETED"
    until(lambda: done("R01") and done("R02"), timeout_s=60)
    assert order_reached(robot(page, "R01")["mission"]) == ["J5", "J1", "J2", "J3", "J4"]
    assert order_reached(robot(page, "R02")["mission"]) == ["S1", "S2", "S3"]
    final = robot(page, "R01")["pose"]
    assert abs(final["x_m"] - jaafar["J4"][0]) < 0.06 and abs(final["y_m"] - jaafar["J4"][1]) < 0.06
    for waypoint_id in jaafar:  # the page shows the last mission report a moment after the API has it
        until(lambda: page.get_by_test_id(f"waypoint-{waypoint_id}").get_attribute("data-status") == "reached", timeout_s=5)
    page.get_by_test_id("finished-mission").get_by_text("5 of 5 reached").wait_for()
    shot(page, "waypoint-mission-complete")
    page.get_by_role("button", name="Clear completed mission").click()
    until(lambda: robot(page, "R01")["mission"] is None)
    page.get_by_role("button", name="1x", exact=True).click()


def test_scenario_recording_and_export(page, tmp_path):
    open_page(page, "Simulation Lab")
    before = api(page, "/state")["experiment"]["id"]
    page.get_by_role("button", name=re.compile("^Both robots moving")).click()
    page.get_by_role("button", name="Start new experiment").click()
    state = until(lambda: (s := api(page, "/state"))["experiment"]["id"] != before and s)
    assert state["simulation"]["time_s"] == 0 and state["robots"][1]["power"] == "on"

    open_page(page, "Recordings")
    page.get_by_role("button", name="Start recording").click()
    until(lambda: api(page, "/state")["recording"])
    open_page(page, "Simulation Lab")
    page.get_by_role("button", name="5x", exact=True).click()
    page.get_by_role("button", name="Run", exact=True).click()
    until(lambda: api(page, "/state")["simulation"]["time_s"] > 22)
    page.get_by_role("button", name="Pause").click()
    assert all(r["distance_m"] > 5 for r in api(page, "/state")["robots"])
    page.get_by_role("button", name="1x", exact=True).click()
    page.get_by_label("Battery reads").first.fill("15")
    page.get_by_role("button", name="Apply fault").first.click()
    page.get_by_text("Fault active").wait_for()
    shot(page, "simulation-lab")
    page.get_by_role("button", name="Restore sensors").first.click()

    open_page(page, "Overview")
    shot(page, "overview-1366")
    page.set_viewport_size({"width": 1920, "height": 1080})
    shot(page, "overview")
    page.set_viewport_size({"width": 1366, "height": 768})
    open_page(page, "Telemetry")
    assert page.locator(".chart canvas").count() == 6
    page.get_by_text("go_to").first.wait_for()
    chart = page.locator(".chart canvas").first.bounding_box()
    page.mouse.move(chart["x"] + chart["width"] * 0.6, chart["y"] + 60)
    shot(page, "telemetry")

    open_page(page, "Recordings")
    page.get_by_role("button", name="Stop recording").click()
    page.get_by_text("complete, stopped by operator").wait_for()
    with page.expect_download() as download:
        page.get_by_role("link", name="Both robots CSV").first.click()
    file = tmp_path / download.value.suggested_filename
    download.value.save_as(file)
    rows = list(csv.DictReader(file.open(encoding="utf-8")))
    assert {r["robot_id"] for r in rows} == {"R01", "R02"} and len(rows) > 200
    assert {r["source"] for r in rows} == {"simulated"}
    shot(page, "recordings")


def test_message_inspector_shows_real_traffic(page):
    open_page(page, "Message Inspector")
    page.get_by_label("Type").select_option("sim.command")
    page.get_by_role("button", name="Open").first.click()
    body = page.locator("pre").inner_text()
    assert '"type": "sim.command"' in body and '"source": "simulated"' in body
    assert page.get_by_text("mqtt").count() > 0
    shot(page, "message-inspector")


def lab_send(page, source, to, kind):
    before = len(api(page, "/network")["lab"])
    page.get_by_label("Sender").select_option(source)
    page.get_by_label("Receiver").select_option(to)
    page.get_by_label("Request type").select_option(kind)
    page.get_by_role("button", name="Send", exact=True).click()
    until(lambda: len(api(page, "/network")["lab"]) > before)
    entry = until(lambda: next((e for e in [api(page, "/network")["lab"][-1]] if e["outcome"] != "pending"), None))
    return entry


def click_world(page, map_box, area, x_m, y_m):
    """Click a world point on the map whose operating area is drawn in `map_box`."""
    page.mouse.click(map_box["x"] + (x_m + area["width_m"] / 2) / area["width_m"] * map_box["width"],
                     map_box["y"] + (area["height_m"] / 2 - y_m) / area["height_m"] * map_box["height"])


def test_communication_lab_and_broker_over_real_mqtt(page):
    """Owner acceptance: robot-to-robot requests in both directions through ATHAR's own Mosquitto,
    a map-made mission sent by Jaafar to Sfaroot, and the result reaching Jaafar and GS."""
    network = api(page, "/network")
    assert network["active"] == "mqtt" and network["broker"]["state"] == "running", network["broker"]
    open_page(page, "Communication Lab")
    for source, to, kind in [("R01", "R02", "ping"), ("R01", "R02", "battery"), ("R02", "R01", "ping"),
                             ("R02", "R01", "battery"), ("R02", "R01", "notify"), ("GS", "R01", "position")]:
        entry = lab_send(page, source, to, kind)
        assert entry["outcome"] == "answered" and entry["rtt_ms"] > 0, entry
        if (source, to, kind) == ("R01", "R02", "ping"):
            page.get_by_test_id("lab-trace").get_by_text("Sender received the answer").wait_for()
            shot(page, "comm-r01-to-r02-ping")
        if (source, to, kind) == ("R02", "R01", "battery"):
            shot(page, "comm-r02-to-r01")

    # Map-based assignment is the default: three clicks near Sfaroot, reorder, assign through Jaafar.
    post(page, "/simulation/run")
    area = api(page, "/state")["simulation"]["area"]
    scout = robot(page, "R02")["pose"]
    assert page.get_by_role("radio", name="Map-based").get_attribute("aria-checked") == "true"
    assignment_map = page.locator(".assign-map")
    assignment_map.scroll_into_view_if_needed()
    page.locator(".assign-map").get_by_role("button", name="Reset view").click()
    targets = [(scout["x_m"] + 1.0, scout["y_m"]), (scout["x_m"] + 1.0, scout["y_m"] + 1.0), (scout["x_m"], scout["y_m"] + 1.0)]
    targets = [(max(-area["width_m"] / 2 + 0.5, min(area["width_m"] / 2 - 0.5, x)),
                max(-area["height_m"] / 2 + 0.5, min(area["height_m"] / 2 - 0.5, y))) for x, y in targets]
    rows = page.get_by_test_id("assign-draft").locator("tbody tr")
    for i, (x, y) in enumerate(targets):
        # The page keeps updating with live data: measure the map where it is now, then click.
        # Click the map element itself at a relative position: Playwright scrolls it into view and
        # refuses if anything covers it (raw page coordinates missed when the page grew above the
        # map). Click again only if no row was added.
        svg = page.locator(".assign-map [data-testid=map] > svg")  # the element that handles the click
        for _ in range(3):
            svg.scroll_into_view_if_needed()
            frame, box = svg.bounding_box(), page.locator(".assign-map [data-testid=map-area]").bounding_box()
            svg.click(position={"x": box["x"] - frame["x"] + (x + area["width_m"] / 2) / area["width_m"] * box["width"],
                                "y": box["y"] - frame["y"] + (area["height_m"] / 2 - y) / area["height_m"] * box["height"]})
            deadline = time.monotonic() + 3
            while rows.count() == i and time.monotonic() < deadline:
                time.sleep(0.1)
            if rows.count() != i:
                break
        assert rows.count() == i + 1, rows.count()
    page.get_by_role("button", name="Move S3 earlier").click()
    order = [rows.nth(i).locator("td").nth(1).inner_text() for i in range(3)]
    assert order == ["S1", "S3", "S2"]
    for i, waypoint_id in enumerate(order):  # numbered on the map in the chosen order
        assert page.locator(f".assign-map [data-testid=waypoint-{waypoint_id}]").get_attribute("data-label") == str(i + 1)
    shot(page, "map-assignment-draft")
    page.get_by_role("button", name="Assign 3 waypoints through Jaafar").click()
    record = lambda: api(page, "/network")["history"][0]
    until(lambda: record()["coordinator"] == "R01" and record()["status"] in ("running", "completed"))
    peer = [m for m in api(page, "/messages?limit=2000") if m["direction"] == "peer" and m["type"] == "sim.command"]
    assert peer and peer[-1]["source"] == "R01" and peer[-1]["destination"] == "R02"  # Jaafar sent it, not GS
    page.get_by_test_id("assignment-status").scroll_into_view_if_needed()
    shot(page, "sfaroot-executing-assignment")
    until(lambda: record()["status"] == "completed", timeout_s=90)
    until(lambda: (record()["coordinator_informed"] or {}).get("code") == "SCOUT_COMPLETED")
    mission = robot(page, "R02")["mission"]
    reached = sorted((w for w in mission["waypoints"] if w["status"] == "reached"), key=lambda w: w["at_s"])
    assert [w["waypoint_id"] for w in reached] == order
    page.get_by_test_id("assignment-state").get_by_text("Completed", exact=True).wait_for()
    shot(page, "assignment-completed")
    page.get_by_test_id("mission-history").scroll_into_view_if_needed()
    page.get_by_test_id("link-health").scroll_into_view_if_needed()
    shot(page, "communication-diagnostics")
    post(page, "/simulation/pause")

    open_page(page, "MQTT Broker")
    for identity in ("GS", "R01", "R02"):
        page.get_by_test_id(f"client-{identity}").get_by_text("Connected").wait_for()
    shot(page, "mqtt-broker")


def test_shared_map_controls(page):
    """Follow mode, layers, fit and fullscreen on Mission Control; clicks stay accurate after zooming."""
    open_page(page, "Mission Control")
    area = api(page, "/state")["simulation"]["area"]
    the_map = page.get_by_test_id("map")
    the_map.get_by_role("radio", name="Follow Sfaroot").click()
    assert the_map.get_attribute("data-follow") == "R02"
    the_map.get_by_role("radio", name="Free").click()
    the_map.get_by_role("button", name="Layers").click()
    page.get_by_role("group", name="Map layers").get_by_label("Travelled paths").uncheck()
    assert page.get_by_test_id("trail-R01").count() == 0
    assert page.get_by_role("group", name="Map layers").get_by_label("Occupancy grid (SLAM)").is_disabled()
    page.get_by_role("group", name="Map layers").get_by_label("Travelled paths").check()
    the_map.get_by_role("button", name="Layers").click()
    the_map.get_by_role("button", name="Zoom in").click()
    the_map.get_by_role("button", name="Zoom in").click()
    the_map.get_by_role("button", name="Fit all").click()
    assert page.get_by_test_id("scale-bar").get_attribute("data-metres")
    # After zooming, a click still lands on the world point under the cursor.
    page.get_by_role("radio", name="Single Go To").click()
    the_map.get_by_role("button", name="Zoom in").click()  # zoomed and fitted: not the home view
    box = page.get_by_test_id("map-area").bounding_box()  # the operating area as drawn now
    visible = page.get_by_test_id("map").bounding_box()
    sx, sy = visible["x"] + visible["width"] * 0.55, visible["y"] + visible["height"] * 0.6
    expected = (-area["width_m"] / 2 + (sx - box["x"]) / box["width"] * area["width_m"],
                area["height_m"] / 2 - (sy - box["y"]) / box["height"] * area["height_m"])
    page.mouse.click(sx, sy)
    draft = page.get_by_test_id("draft-target").locator("text").text_content()
    x, y = (float(v) for v in draft.split(","))
    assert abs(x - expected[0]) < 0.05 and abs(y - expected[1]) < 0.05, (x, y, expected)
    shot(page, "mission-control-map")
    the_map.get_by_role("button", name="Fullscreen map").click()
    until(lambda: page.evaluate("() => document.fullscreenElement !== null"))
    the_map.get_by_role("button", name="Leave fullscreen").click()
    until(lambda: page.evaluate("() => document.fullscreenElement === null"))


def test_network_monitoring_and_fault_testing(page):
    """Probes through the real broker, then an injected delay and a cut link on one robot client."""
    open_page(page, "Network Monitoring")
    page.get_by_role("button", name="Start probing").click()
    links = lambda: {l["link"]: l for l in api(page, "/network")["monitor"]["links"]}
    until(lambda: all(l["answered"] >= 3 for l in links().values()))
    open_page(page, "Network Fault Testing")
    form = page.get_by_test_id("faults-R02")
    form.get_by_label("Added delay").fill("150")
    form.get_by_role("button", name="Apply").click()
    until(lambda: (api(page, "/network")["monitor"]["faults"]["R02"] or {}).get("delay_ms") == 150)
    start = links()["GS→R02"]["probes"]
    until(lambda: links()["GS→R02"]["probes"] >= start + 3)
    assert links()["GS→R02"]["last_ms"] >= 300  # 150 ms in, 150 ms out, inside R02's client
    form.get_by_role("button", name="Cut link").click()
    form.get_by_role("button", name="Confirm: R02 leaves the broker").click()
    until(lambda: {c["identity"]: c["presence"] for c in api(page, "/network")["clients"]}["R02"] is False)
    shot(page, "network-fault-testing")
    form.get_by_role("button", name="Restore link").click()
    until(lambda: {c["identity"]: c["connected"] for c in api(page, "/network")["clients"]}["R02"] is True)
    form.get_by_role("button", name="Clear faults").click()
    until(lambda: not (api(page, "/network")["monitor"]["faults"]["R02"] or {}).get("active", True))
    open_page(page, "Network Monitoring")
    page.wait_for_timeout(1500)
    shot(page, "network-monitoring")
    page.get_by_role("button", name="Stop probing").click()


def test_physical_modes_cannot_be_started(page):
    open_page(page, "Modes and Settings")
    for mode in ("hybrid", "hardware"):
        card = page.get_by_test_id(f"mode-{mode}")
        card.get_by_text("Not implemented").wait_for()
        assert card.get_by_role("button").is_disabled()
    status = page.evaluate("""() => fetch('/api/modes', {method: 'PUT',
        headers: {'Content-Type': 'application/json'}, body: '{"mode": "hardware"}'}).then(r => r.status)""")
    assert status == 409
    shot(page, "operating-modes")


def test_a_crashed_robot_is_visible_and_can_be_restarted(page):
    open_page(page, "System Diagnostics")
    page.get_by_text("Every required component is running.").wait_for()
    shot(page, "system-diagnostics")
    os.kill(robot(page, "R02")["process"]["pid"], 9 if sys.platform != "win32" else 15)
    page.get_by_text("Needs attention: Sfaroot process failed.").wait_for()
    page.get_by_text("RUNTIME_FAILED").first.wait_for()
    assert robot(page, "R01")["process"]["status"] == "running"
    shot(page, "system-diagnostics-failure")
    page.get_by_role("button", name="Restart Sfaroot").click()
    page.get_by_role("button", name="Confirm restart of Sfaroot").click()
    page.get_by_text("Every required component is running.").wait_for()


def test_layout_has_no_horizontal_overflow(page):
    for width, height in ((1366, 768), (1920, 1080)):
        page.set_viewport_size({"width": width, "height": height})
        for link in page.get_by_role("navigation").get_by_role("link").all()[1:14]:
            link.click()
            page.wait_for_timeout(150)
            # A scrollbar appearing while the page first draws can stick out for a frame; what the
            # operator sees once the page has settled (within a second) must not overflow.
            for _ in range(10):
                if page.evaluate("""() => { const m = document.querySelector('main');
                        return m.scrollWidth - m.clientWidth; }""") == 0:
                    break
                page.wait_for_timeout(100)
            wide = page.evaluate("""() => { const m = document.querySelector('main');
                const t = document.querySelector('.topbar');
                return [m.scrollWidth - m.clientWidth, t.scrollWidth - t.clientWidth]; }""")
            if wide != [0, 0]:  # name what sticks out, so a failure on another OS can be fixed
                culprits = page.evaluate("""() => { const m = document.querySelector('main');
                    const edge = m.getBoundingClientRect().left + m.clientWidth;
                    // past main's content box (its right padding counts as overflow too), or text
                    // spilling out of its own box, which no element rectangle shows
                    const inner = edge - parseFloat(getComputedStyle(m).paddingRight);
                    const out = [...document.querySelectorAll('main *, .topbar *')]
                        .filter(e => e.getBoundingClientRect().right > inner + 1
                                     || (e.clientWidth > 0 && e.scrollWidth > e.clientWidth + 1
                                         && getComputedStyle(e).overflowX === 'visible'));
                    return out.filter(e => !out.includes(e.parentElement)).slice(0, 6).map(e =>
                        `${e.tagName}.${e.className.baseVal ?? e.className} +${Math.round(e.getBoundingClientRect().right - edge)}px`
                        + ` "${(e.textContent || '').slice(0, 40)}"`); }""")
                assert wide == [0, 0], (link.inner_text(), width, wide, culprits)
        open_page(page, "Mission Control")
        page.wait_for_timeout(200)
        area = page.get_by_test_id("map-area").bounding_box()
        assert area["y"] > 60 and area["y"] + area["height"] < height, "the whole area must be visible"


def sortie_reaches(page, state, timeout_s=30):
    """Wait for Jaafar's reported sortie state; on failure say where it stopped and why."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        view = api(page, "/state")
        report = (view.get("sortie") or {}).get("report") or {}
        if report.get("state") == state:
            page.get_by_test_id("sortie-state").get_by_text(state).wait_for()
            return
        time.sleep(0.2)
    events = [f"{e['code']}: {e['detail'][:90]}" for e in view["events"][-8:]]
    raise AssertionError(f"sortie {report.get('state')} ({report.get('reason')}), not {state}; "
                         f"sim {view['simulation']['state']} at {view['simulation']['speed']}x; {events}")


def test_scout_sortie_from_the_dashboard(page):
    """ATH-401: switch to Operational Rescue, see the docked scout, wake and deploy it through Jaafar."""
    open_page(page, "Scout Operations")
    page.get_by_role("button", name="Switch to Operational Rescue").click()
    page.get_by_role("button", name="Confirm: start a new experiment with Sfaroot docked").click()
    page.get_by_test_id("sortie-state").get_by_text("DOCKED_OFF").wait_for()
    page.get_by_test_id("marker-R02-docked").wait_for()
    assert page.get_by_test_id("scout-link").inner_text() == "off"
    assert page.get_by_test_id("sortie-deploy").is_disabled()
    page.get_by_text("wake Sfaroot first").first.wait_for()
    shot(page, "scout-docked")
    post(page, "/simulation/run")
    page.get_by_test_id("sortie-wake").click()
    sortie_reaches(page, "PREPARING")
    page.get_by_test_id("sortie-deploy").click()
    sortie_reaches(page, "COOPERATING")
    assert page.get_by_test_id("marker-R02-docked").count() == 0  # out of the bay: drawn from its own pose
    shot(page, "scout-deployed")
    page.get_by_role("button", name="STOP ALL").click()
    until(lambda: robot(page, "R02")["state"] == "EXPLORING" and robot(page, "R02")["linear_mps"] == 0)
    page.get_by_test_id("sortie-recall").click()
    sortie_reaches(page, "DOCKED_OFF", 120)
    page.get_by_test_id("marker-R02-docked").wait_for()
    post(page, "/simulation/pause")
    post(page, "/experiment", {"scenario_id": "stationary"})


def test_local_autonomy_in_an_unknown_environment(page):
    """ATH-502: UNKNOWN ENVIRONMENT, Jaafar explores, deploys Sfaroot through the narrow passage,
    recovers it, and the Exploration page shows the measured per-robot and combined maps."""
    post(page, "/simulation/pause")
    post(page, "/experiment", {"scenario_id": "rescue_docked"})
    # Core refuses a map while the robots still report an open mission from the reset; retry until accepted
    until(lambda: post(page, "/maps/synthetic-narrow-passage/insert", {"knowledge": "unknown"}).get("map_id")
          == "synthetic-narrow-passage", 30)
    open_page(page, "Exploration")
    page.get_by_test_id("start-autonomy").wait_for()
    assert page.get_by_test_id("floorplan").count() == 0  # UNKNOWN: ground truth stays hidden
    page.evaluate("fetch('/api/simulation-speed', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: '{\"speed\": 5}'})")
    post(page, "/simulation/run")
    until(lambda: robot(page, "R01").get("pose") is not None)
    page.get_by_test_id("start-autonomy").click()
    until(lambda: (api(page, "/state").get("exploration") or {}).get("autonomy"), 60)  # slower CI machines
    page.get_by_test_id("autonomy-state").wait_for()
    page.get_by_test_id("discovered-map").wait_for()
    page.get_by_test_id("decisions").get_by_text("DEPLOY_SCOUT").wait_for(timeout=60_000)
    shot(page, "exploration-deployed")
    deadline = time.monotonic() + 300  # the engine may run below 5x on a slow machine
    while (auto := api(page, "/state")["exploration"]["autonomy"])["state"] not in ("COMPLETED", "INCOMPLETE", "ABORTED"):
        if time.monotonic() >= deadline:
            s = api(page, "/state")
            scout = next(r for r in s["robots"] if r["id"] == "R02")
            raise AssertionError({"sim_time_s": s["simulation"]["time_s"], "autonomy": auto["state"],
                                  "sortie": (s["sortie"] or {}).get("report", {}).get("reason"),
                                  "scout_state": scout.get("state"), "scout_nav": {k: (scout.get("nav") or {}).get(k) for k in
                                  ("status", "reason", "goal", "replans", "guard_stops")},
                                  "scout_pose": scout.get("pose"), "scout_mission": (scout.get("mission") or {}).get("active_waypoint_id"),
                                  "events": [e["detail"][:120] for e in s["events"][:8]]})
        time.sleep(0.5)
    assert auto["state"] == "COMPLETED", auto
    page.get_by_test_id("autonomy-state").get_by_text("COMPLETED").wait_for()
    rows = page.get_by_test_id("evaluation").locator("tbody tr")
    assert rows.count() == 3
    view = api(page, "/state")["exploration"]
    layers = view["evaluation"]["layers"]
    assert layers["combined"]["covered_m2"] > layers["R01"]["covered_m2"]
    assert layers["combined"]["free_marked_wrongly"] == 0
    page.get_by_test_id("reveal-truth").check()
    page.get_by_test_id("floorplan").wait_for()
    shot(page, "exploration-completed")
    open_page(page, "Overview")  # ATH-402: the operation summary reflects the run
    page.get_by_test_id("operation-summary").get_by_text("COMPLETED").wait_for()
    post(page, "/simulation/pause")
    page.evaluate("fetch('/api/simulation-speed', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: '{\"speed\": 1}'})")
    post(page, "/experiment", {"scenario_id": "stationary"})


def test_exploration_history_and_export(page):
    """ATH-402: the autonomy run of the previous test is in the persistent history and exports."""
    open_page(page, "History")
    table = page.get_by_test_id("history-explorations")
    table.get_by_text("COMPLETED").first.wait_for()
    assert page.get_by_test_id("export-explorations-csv").get_attribute("href") == "/api/history/explorations.csv"
    text = page.evaluate("fetch('/api/history/explorations.csv').then(r => r.text())")
    assert text.splitlines()[0].startswith("exploration_id,") and "COMPLETED" in text
    shot(page, "history")


def test_bandwidth_high_to_low_from_the_dashboard(page):
    """ATH-603: the operator lowers the simulated link; Jaafar's own edge engine steps its media down,
    and commands and semantic messages keep flowing first."""
    post(page, "/simulation/pause")
    post(page, "/experiment", {"scenario_id": "rescue_docked"})
    until(lambda: post(page, "/maps/synthetic-apartment-a01/insert", {"knowledge": "known"}).get("map_id")
          == "synthetic-apartment-a01", 30)
    open_page(page, "Adaptive Comms")
    page.evaluate("fetch('/api/simulation-speed', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: '{\"speed\": 2}'})")
    post(page, "/simulation/run")
    page.get_by_test_id("profile-HIGH").click()
    page.get_by_test_id("frame-R01").wait_for(timeout=30_000)
    assert page.get_by_test_id("edge-R01").get_by_text("HIGH").count() >= 1
    shot(page, "adaptive-high")
    page.get_by_test_id("profile-LOW").click()
    edge = lambda: api(page, "/state")["comms"]["robots"]["R01"]["edge"] or {}
    until(lambda: edge().get("mode") == "LOW", 120)
    page.get_by_test_id("edge-R01").get_by_text("LOW", exact=True).wait_for()
    classes = edge()["shaper"]["classes"]
    assert classes["P0"]["max_wait_s"] <= 0.1 and classes["P1"]["max_wait_s"] <= 1.0
    shot(page, "adaptive-low")
    page.get_by_test_id("profile-OFF").click()
    post(page, "/simulation/pause")
    page.evaluate("fetch('/api/simulation-speed', {method: 'PUT', headers: {'Content-Type': 'application/json'}, body: '{\"speed\": 1}'})")
    post(page, "/experiment", {"scenario_id": "stationary"})


def test_3d_view_and_glb_export(page):
    """ATH-404: Mode A extrusion in the browser, heights labelled, GLB export."""
    post(page, "/simulation/pause")
    until(lambda: post(page, "/maps/synthetic-apartment-a01/insert", {"knowledge": "known"}).get("map_id")
          == "synthetic-apartment-a01", 30)
    open_page(page, "3D View")
    page.get_by_test_id("viewer3d").wait_for()
    page.get_by_test_id("heights").get_by_text("assumed").first.wait_for()
    magic = page.evaluate("fetch('/api/3d/plan.glb').then(r => r.arrayBuffer()).then(b => new TextDecoder().decode(b.slice(0, 4)))")
    assert magic == "glTF"
    assert page.evaluate("fetch('/api/3d/measured.json').then(r => r.status)") == 503
    shot(page, "view3d")
    post(page, "/experiment", {"scenario_id": "stationary"})


def test_shut_down_button_stops_every_process(running, page):
    """Last on purpose: afterwards the fixture starts nothing, so start again for its own stop."""
    base, env = running
    page.set_viewport_size({"width": 1366, "height": 768})
    open_page(page, "System Diagnostics")
    page.get_by_role("button", name="Shut down ATHAR").click()
    page.get_by_role("button", name="Confirm: stop everything").click()
    page.get_by_text("Connection to ATHAR Core was lost").wait_for(timeout=15_000)
    until(lambda: "not running" in launcher(env, "stop").stdout)
    assert launcher(env, "start", "--no-browser").returncode == 0
    page.get_by_text("Connection to ATHAR Core was lost").wait_for(state="hidden")
