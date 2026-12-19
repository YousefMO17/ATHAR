"""Entry point of one virtual robot process.

Two separate channels reach this process:
- the robot transport: ordinary ATHAR messages, either local queues or this robot's own MQTT client
  (`MqttTransport`, opened here in the robot process with the robot's own credentials);
- the control pipe: simulator-only requests (reset, step, power, overrides). A physical robot will
  never have this channel.

Time only advances on a `step` request, which is what keeps both robots deterministic.
"""
import hashlib
import json
import logging
import multiprocessing as mp
import os
import signal
import time
import traceback
import uuid
from pathlib import Path

import numpy as np

from communication.contracts import MessageBuilder
from communication.faults import FaultInjector, FaultSettings
from communication.mqtt import MqttSettings, MqttTransport
from communication.transport import Transport
from robotics.agent import AgentConfig, RobotAgent
from robotics.hardware import wrap_angle
from robotics.scout import ScoutRole
from robotics.sortie import DockInputs, SortieError, SortieManager
from robotics.sortie_store import SortieStore
from communication.durable import Inbox, Outbox
from communication.sync import ScoutFiles, SyncReceiver
from mapping.grid import UNKNOWN, rasterise
from mapping.planner import Footprint
from mapping.provider import MapCatalog
from robotics.navigation import Navigator
from ai_interfaces import perception as perception_backends
from robotics.perception import Perception
from simulation.camera import Camera, render
from simulation.sensors import RangeSensor
from simulation.world import World

MAPS = MapCatalog()  # the same validated maps as ATHAR Core (mapping/provider.py)
from simulation.config import Overrides, SimConfig
from simulation.hardware import SimulatedHardware

HEARTBEAT_PERIOD_S = 1.0  # wall clock, so a paused simulation still proves the robot is alive
COMMAND_WAIT_S = 2.0

log = logging.getLogger("athar.robot")


class RobotWorker:
    def __init__(self, robot_id: str, mission_id: str, transport: Transport, data_dir: Path | None = None):
        self.robot_id = robot_id
        self.transport = transport
        self.sensor = None      # simulated range sensor when an environment is inserted (ATH-502)
        self.camera = None      # simulated camera (ATH-601)
        self.link_profile = "OFF"  # simulated link capacity for this robot's sending (ATH-603)
        self._render_rng = np.random.default_rng(robot_id == "R01" and 31 or 32)
        self._camera_at = None
        self._sensed_at = None
        self.data_dir = data_dir
        self.online = True       # this robot's MQTT client is open (D-41: closed while powered off)
        self._linked = False     # the client has connected since the robot was switched on
        self.halt_latched = False
        self.mqtt_refused = False  # simulated: the broker refuses this robot (SortieFaults.mqtt_refused)
        # Durable data on this robot's own disk; it outlives experiments and process restarts (ATH-301).
        folder = data_dir / "robots" / robot_id if data_dir else None
        # Sfaroot's events wait for Jaafar's confirmation, Jaafar's for the ground station's (ATH-303).
        self.outbox = Outbox(folder / "outbox.sqlite" if folder else None)
        self.inbox = Inbox(folder / "inbox.sqlite" if folder else None) if robot_id == "R01" else None
        self.builder = MessageBuilder(robot_id, mission_id, source="simulated")
        self.powered = False
        self.tick = 0
        self.config: SimConfig | None = None
        self.hw: SimulatedHardware | None = None
        self.agent: RobotAgent | None = None
        self._digest = hashlib.sha256()
        self._powered_since = 0.0
        self._next_heartbeat = 0.0
        self.late_commands = 0

    # ---- control requests --------------------------------------------------
    def handle(self, request: dict) -> dict:
        op = request["op"]
        if op == "reset":
            self._reset(SimConfig.model_validate(request["config"]), request.get("tick", 0))
        elif op == "step":
            self._apply_world(request.get("world"))
            self._wait_for_commands(request["commands_sent"])
            for _ in range(request["ticks"]):
                self._step()
        elif op == "power":
            self._power_on() if request["on"] else self._power_off("switched off by operator")
        elif op == "override":
            self.hw.overrides = Overrides.model_validate(request["values"])
            if self.powered:
                self.agent.publish_battery()
                self.agent.publish_motion()
        elif op == "lab":
            self._require_network()
            result = self.agent.send_lab(request["request_id"], request["to"], request["kind"],
                                         request.get("text", ""))
            return {**self.snapshot(), **result}
        elif op == "link_profile":
            if request["profile"] not in ("OFF", "HIGH", "MEDIUM", "LOW", "AUTO"):
                raise ValueError(f"unknown link profile {request['profile']}")
            self.link_profile = request["profile"]
            if self.agent:
                self.agent.set_link(self.link_profile)
        elif op == "faults":
            self._require_network(powered=False)
            self.set_faults(FaultSettings(**request["values"]))
        elif op == "assign":
            self._require_network()
            result = self.agent.assign_scout(request["robot"], request["plan_id"], request["waypoints"])
            return {**self.snapshot(), **result}
        elif op == "sortie_faults":
            self._sortie_faults(request["faults"])
        elif op == "sortie":
            self._require_network()
            if not self.agent.sortie:
                raise ValueError("the scout sortie exists only in the Operational Rescue profile")
            try:
                self.agent.sortie.request(request["action"], request.get("params") or {})
            except SortieError as error:
                raise ValueError(str(error)) from error
        elif op != "status":
            raise ValueError(f"unknown control request {op!r}")
        return self.snapshot()

    def set_faults(self, settings: FaultSettings) -> None:
        faults = getattr(self.transport, "faults", None)
        if faults is None:
            return
        faults.configure(settings)
        self.transport.set_link(not settings.link_down)

    def _require_network(self, powered: bool = True) -> None:
        if self.transport.name != "mqtt":
            raise ValueError("this needs the MQTT transport")
        if powered and not self.powered:
            raise ValueError(f"{self.robot_id} is powered off")

    def snapshot(self) -> dict:
        return {
            "pid": os.getpid(), "tick": self.tick, "powered": self.powered,
            "session_id": self.builder.session_id, "fingerprint": self._digest.hexdigest()[:16],
            "transport": self.transport.status().as_dict(), "late_commands": self.late_commands,
            "faults": self.transport.faults.as_dict() if getattr(self.transport, "faults", None) else None,
            "peers": sorted(self.agent.peers) if self.agent else [],
            "assignment": self.agent.assignment if self.agent else None,
            "overrides": self.hw.overrides.model_dump(exclude_none=True) if self.hw else {},
            # simulation only, for ATHAR Core's dock physics; a physical robot has no such channel
            "body": [self.hw.x, self.hw.y, self.hw.yaw] if self.hw else None,
            "io": self._io(),
            "sortie": self.agent.sortie.report() if self.agent and self.agent.sortie else None,
            "nav": self.agent.nav.view() if self.agent and self.agent.nav else None,
            "perception": self.agent.perception.view() if self.agent and self.agent.perception else None,
            "semantic": self.agent.semantic.view() if self.agent else None,
        }

    def _io(self) -> dict:
        """Dock contacts this robot drives (ATH-401)."""
        a = self.agent
        if a and a.sortie:
            return a.sortie.io()
        if a and a.scout and self.powered:
            return a.scout.io()
        return {"pwr_hold": False, "boot_ok": False, "halt_ok": self.halt_latched}

    def _sortie_faults(self, faults: dict) -> None:
        """Simulated sortie failures that belong to this robot (SortieFaults)."""
        self.mqtt_refused = faults.get("mqtt_refused", False)
        if self.agent and self.agent.scout:
            self.agent.boot_hangs = faults.get("boot_hangs", False)
            self.agent.scout.store.fail_next = faults.get("storage_fails", False)
            self.agent.scout.halt_blocked = faults.get("halt_missing", False)
            self.agent.scout.files.corrupt_next = faults.get("sync_corrupt", False)
            self.agent.scout.files.stalled = faults.get("sync_stalls", False)

    def _apply_world(self, world: dict | None) -> None:
        """What the simulated dock contacts and the carrying bay do to this robot (simulation/dock.py)."""
        if not world or not self.agent:
            return
        if self.agent.sortie:
            self.agent.dock_inputs = DockInputs(**world["inputs"])
            return
        self._sortie_faults(world.get("faults", {}))
        if world.get("wake") and not self.powered and self.hw.soc > 0:
            self._power_on()
        if world.get("cut") and self.powered:
            self.agent.publish_event("POWER_CUT", "warning", "power removed by the operator's override")
            self._power_off("power cut by the operator (override)")
        if self.agent.scout:
            if self.powered:
                self.agent.scout.set_lock(world.get("lock", False))
        carry = world.get("carry")
        self.hw.carried = bool(carry)
        if carry:  # carried in the bay: the body goes where Jaafar goes
            self.hw.x, self.hw.y, self.hw.yaw = carry[0], carry[1], wrap_angle(carry[2])

    def _reset(self, config: SimConfig, tick: int) -> None:
        self.set_faults(FaultSettings())  # every experiment starts without injected faults
        while self.transport.receive() is not None:
            pass  # commands of the previous experiment must never run in this one
        self.config, self.tick = config, tick
        env = MAPS.load(config.environment.map_id) if config.environment.map_id else None
        self.hw = SimulatedHardware(config, self.robot_id, World(env) if env else None)
        self._digest = hashlib.sha256()
        self.powered, self.halt_latched = False, False
        self._new_agent()
        if config.robots[self.robot_id].powered and self.hw.soc > 0:
            self._start(boot=False, reason="experiment start")
        else:
            self._set_online(False)

    def _new_agent(self) -> None:
        c, setup = self.config, self.config.robots[self.robot_id]
        self.builder.new_session()
        self.builder.sortie_id = None
        timing = {"boot_s": c.sortie.boot_s, "self_check_s": c.sortie.self_check_s,
                  "ready_needs_link": self.transport.name == "mqtt"} if c.rescue and self.robot_id == "R02" else {}
        agent = self.agent = RobotAgent(self.robot_id, self.hw, self.transport, self.builder, AgentConfig(
            target_speed_mps=setup.target_speed_mps, max_speed_mps=setup.max_speed_mps,
            turn_rate_radps=setup.turn_rate_radps,
            area_half_width_m=c.area_width_m / 2, area_half_height_m=c.area_height_m / 2,
            pose_period_s=1 / c.pose_rate_hz, battery_period_s=c.battery_period_s,
            battery_low_pct=c.battery.low_pct, **timing))
        agent.outbox, agent.inbox = self.outbox, self.inbox
        agent.set_link(self.link_profile)
        env = MAPS.load(c.environment.map_id) if c.environment.map_id else None
        if env:
            # The robot's own map: the imported floor plan in KNOWN MAP; nothing in UNKNOWN ENVIRONMENT.
            # Entities (people, hazards) are ground truth and are never rasterised into it.
            own = rasterise(env)
            if c.environment.knowledge == "unknown":
                own = own.blank(UNKNOWN)
            agent.nav = Navigator(own, Footprint(c.radius(self.robot_id), c.environment.safety_margin_m),
                                  c.environment.knowledge)
            agent.map_id, agent.scout_radius_m = env.id, c.radius("R02")
            e = c.environment
            self.sensor = RangeSensor(self.hw.world, 360.0, e.sensor_rays.get(self.robot_id, 720),
                                      e.sensor_range_m.get(self.robot_id, 4.0))
            self._sensed_at = None
            self.camera = Camera(self.hw.world, env.entities, e.camera_fov_deg, 91, e.camera_range_m,
                                 seed=c.seed * 10 + (1 if self.robot_id == "R01" else 2))
            self._camera_at = None
            agent.camera_range_m = e.camera_range_m
            backend = perception_backends.load(perception_backends.MODELS_DIR)
            agent.perception = Perception(backend, self.robot_id) if backend else None
        else:
            self.sensor = self.camera = None
        if not c.rescue:
            return
        if self.robot_id == "R02":
            folder = self.data_dir / "robots" / "R02" / "sorties" if self.data_dir else None
            agent.scout = ScoutRole(agent, c.sortie, SortieStore(folder), ScoutFiles(folder))
        else:
            def assign(waypoints: list[dict]) -> str:
                plan_id = str(uuid.uuid4())
                result = agent.assign_scout("R02", plan_id, waypoints)
                if not result["sent"]:
                    raise SortieError(result["detail"])
                return plan_id
            agent.sortie = SortieManager(
                setup=c.sortie, send=lambda name, params: agent.peer_command("R02", name, params),
                assign=assign, event=agent.publish_event, changed=agent.publish_sortie, inside=agent._inside,
                scout_fits=agent.scout_fits)
            # Jaafar's verified copy of Sfaroot's sortie files (ATH-303)
            agent.sync_receiver = SyncReceiver(self.data_dir / "robots" / "R01" / "scout_data" if self.data_dir else None)

    def _set_online(self, on: bool) -> None:
        """Open or close this robot's own MQTT client. A robot that is off has no connection (D-41)."""
        if self.transport.name != "mqtt" or on == self.online:
            return
        if on and (self.mqtt_refused or getattr(self.transport, "held_down", False)):
            return
        self.online = on
        if on:
            self.transport.resume()
        else:
            self.transport.stop()

    def _start(self, *, boot: bool, reason: str) -> None:
        self._linked = False
        self.halt_latched = False
        self._set_online(True)
        self.powered = True
        self._powered_since = time.monotonic()
        self._next_heartbeat = self._powered_since
        self.agent.start(self.now, boot=boot, reason=reason)

    def _power_on(self) -> None:
        if self.powered:
            return
        if self.hw.read_battery().soc_pct <= 0:
            raise ValueError("battery is empty; restart the experiment or override the charge")
        self._new_agent()
        self._start(boot=True, reason="power on")

    def _power_off(self, why: str) -> None:
        if not self.powered:
            return
        self.agent.halt("stopped", why)
        self.powered = False
        self._set_online(False)

    # ---- simulation --------------------------------------------------------
    @property
    def now(self) -> float:
        return self.tick * self.config.dt_s

    def _wait_for_commands(self, commands_sent: int) -> None:
        """Process every command Core sent before this step, so step order is reproducible."""
        deadline = time.monotonic() + COMMAND_WAIT_S
        while self._from_core() < commands_sent:
            item = self.transport.receive(0.05)
            if item and self.powered:
                self.agent.handle(item[1])
            if time.monotonic() > deadline:
                if self.transport.name == "mqtt":
                    # A network may lose a message; the robot carries on and the step stays honest.
                    self.late_commands += 1
                    return
                raise TimeoutError("commands sent before this step never arrived")

    def _from_core(self) -> int:
        """Messages received from Core. Over MQTT the robot also hears its peer, so count by sender."""
        status = self.transport.status()
        return status.received_by_sender.get("GS", 0) if self.transport.name == "mqtt" else status.received

    def _sense(self) -> None:
        """The simulated range sensor: the simulator casts rays against the ground truth and gives
        the robot only the ranges. A carried scout sees nothing from inside the bay."""
        if not self.sensor or self.hw.carried:
            return
        if self._sensed_at is not None and self.now - self._sensed_at < self.config.environment.sensor_period_s - 1e-9:
            return
        self._sensed_at = self.now
        self.agent.sense(self.sensor.scan(self.hw.x, self.hw.y, self.hw.yaw), self.sensor.max_range_m)
        if self.camera and self.agent.perception and (
                self._camera_at is None or self.now - self._camera_at >= self.config.environment.camera_period_s - 1e-9):
            self._camera_at = self.now
            self.agent.perceive(self.camera.frame(self.hw.x, self.hw.y, self.hw.yaw))
        if self.camera and (spec := self.agent.media_request(self.now)):
            e = self.config.environment
            image = render(self.hw.world, self.camera.entities, self.hw.x, self.hw.y, self.hw.yaw, tuple(spec["size"]),
                           e.camera_fov_deg, e.camera_range_m * 1.5, self._render_rng)
            self.agent.send_frame(image, spec)

    def _step(self) -> None:
        if self.powered:
            self._sense()
            self.agent.control(self.now)
            self.hw.step(self.config.dt_s)
        self.tick += 1
        if self.powered:
            self.agent.report(self.now)
            if self.agent.battery_empty:
                self.agent.publish_event("BATTERY_EMPTY", "critical", "virtual robot switched itself off")
                self._power_off("battery empty")
            elif self.agent.scout and self.agent.scout.halted:
                # HALT_OK raised and the record saved: the scout releases its own power rail (PWR_HOLD)
                self.halt_latched = True
                self._power_off("halted after the sortie")
        h, a = self.hw, self.agent
        self._digest.update(
            f"{self.tick}|{h.x:.6f}|{h.y:.6f}|{h.yaw:.6f}|{h.soc:.6f}|{h.distance:.6f}"
            f"|{self.powered}|{a.state}|{a.movement}\n".encode())

    def idle(self) -> None:
        """Runs between control requests, also while the simulation is paused."""
        if not self.powered:
            while self.transport.receive() is not None:
                pass  # a robot that is off hears nothing
            return
        if self.transport.name == "mqtt":
            connected = self.transport.status().connected
            self._linked = self._linked or connected
            if self._linked:  # a scout still booting has not lost a link it never had
                self.agent.link_changed(connected)
            self.agent.flush_durable()
            self.agent.check_lab_timeouts()
        self.agent.process_commands()
        now = time.monotonic()
        if now >= self._next_heartbeat:
            self._next_heartbeat = now + HEARTBEAT_PERIOD_S
            self.agent.publish_heartbeat(now - self._powered_since)


def presence(builder: MessageBuilder, settings: MqttSettings, online: bool) -> bytes:
    return json.dumps(builder.build("sim.presence", {
        "online": online, "client_id": settings.client_id,
        "reason": "connected" if online else "offline (clean stop or broker last will)"}),
        separators=(",", ":")).encode()


def run(robot_id: str, mission_id: str, transport: Transport | MqttSettings, control,
        data_dir: str | None = None) -> None:
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # Core decides when this process ends
    logging.basicConfig(level=logging.INFO, format=f"%(asctime)s {robot_id} %(levelname)s %(message)s")
    parent = mp.parent_process()
    if isinstance(transport, MqttSettings):  # this robot's own MQTT client, opened in its process
        builder = MessageBuilder(robot_id, mission_id, source="simulated")
        transport.online, transport.offline = presence(builder, transport, True), presence(builder, transport, False)
        transport = MqttTransport(transport, faults=FaultInjector(seed=sum(map(ord, robot_id))))
    transport.start()
    if transport.name == "mqtt" and not transport.wait_connected(5):
        log.warning("not connected to the broker yet: %s", transport.status().detail)
    worker = RobotWorker(robot_id, mission_id, transport, Path(data_dir) if data_dir else None)
    log.info("runtime started, pid %d", os.getpid())
    while parent is None or parent.is_alive():
        try:
            if control.poll(0.01):
                request = control.recv()
                if request["op"] == "shutdown":
                    control.send({"ok": True})
                    break
                try:
                    reply = {"ok": True, **worker.handle(request)}
                except Exception as error:  # reported to Core, which decides what to do
                    log.error("control request failed\n%s", traceback.format_exc())
                    reply = {"ok": False, "error": f"{type(error).__name__}: {error}"}
                control.send(reply)
        except (EOFError, BrokenPipeError, ConnectionResetError):
            break
        if worker.agent:
            worker.idle()
    transport.close()
    log.info("runtime stopped")
