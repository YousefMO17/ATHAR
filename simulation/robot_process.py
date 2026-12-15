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

from communication.contracts import MessageBuilder
from communication.faults import FaultInjector, FaultSettings
from communication.mqtt import MqttSettings, MqttTransport
from communication.transport import Transport
from robotics.agent import AgentConfig, RobotAgent
from simulation.config import Overrides, SimConfig
from simulation.hardware import SimulatedHardware

HEARTBEAT_PERIOD_S = 1.0  # wall clock, so a paused simulation still proves the robot is alive
COMMAND_WAIT_S = 2.0

log = logging.getLogger("athar.robot")


class RobotWorker:
    def __init__(self, robot_id: str, mission_id: str, transport: Transport):
        self.robot_id = robot_id
        self.transport = transport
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
        elif op == "faults":
            self._require_network(powered=False)
            self.set_faults(FaultSettings(**request["values"]))
        elif op == "assign":
            self._require_network()
            result = self.agent.assign_scout(request["robot"], request["plan_id"], request["waypoints"])
            return {**self.snapshot(), **result}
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
        }

    def _reset(self, config: SimConfig, tick: int) -> None:
        self.set_faults(FaultSettings())  # every experiment starts without injected faults
        while self.transport.receive() is not None:
            pass  # commands of the previous experiment must never run in this one
        self.config, self.tick = config, tick
        self.hw = SimulatedHardware(config, self.robot_id)
        self._digest = hashlib.sha256()
        self.powered = False
        self._new_agent()
        if config.robots[self.robot_id].powered and self.hw.soc > 0:
            self._start(boot=False, reason="experiment start")

    def _new_agent(self) -> None:
        c, setup = self.config, self.config.robots[self.robot_id]
        self.builder.new_session()
        self.agent = RobotAgent(self.robot_id, self.hw, self.transport, self.builder, AgentConfig(
            target_speed_mps=setup.target_speed_mps, max_speed_mps=setup.max_speed_mps,
            turn_rate_radps=setup.turn_rate_radps,
            area_half_width_m=c.area_width_m / 2, area_half_height_m=c.area_height_m / 2,
            pose_period_s=1 / c.pose_rate_hz, battery_period_s=c.battery_period_s,
            battery_low_pct=c.battery.low_pct))

    def _start(self, *, boot: bool, reason: str) -> None:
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

    def _step(self) -> None:
        if self.powered:
            self.agent.control(self.now)
            self.hw.step(self.config.dt_s)
        self.tick += 1
        if self.powered:
            self.agent.report(self.now)
            if self.agent.battery_empty:
                self.agent.publish_event("BATTERY_EMPTY", "critical", "virtual robot switched itself off")
                self._power_off("battery empty")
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
            self.agent.link_changed(self.transport.status().connected)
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


def run(robot_id: str, mission_id: str, transport: Transport | MqttSettings, control) -> None:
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
    worker = RobotWorker(robot_id, mission_id, transport)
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
