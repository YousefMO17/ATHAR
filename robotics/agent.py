"""Robot agent: command safety checks, motion control, lifecycle and telemetry.

The same class runs for Jaafar and Sfaroot. It knows only a `RobotHardware` and a `Transport`, so
it does not know whether the body is simulated or whether messages travel over IPC or MQTT.
"""
import json
import math
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone

from communication.contracts import MessageBuilder, parse_ts, topic, validate
from communication.transport import Transport
from robotics.hardware import RobotHardware
from robotics.mission import MissionError, WaypointMission
from communication.durable import data_class
from robotics.explore import Autonomy, Explorer
from robotics.edge import EdgeEngine
from robotics.semantic import SemanticMap
from communication.shaping import LinkShaper
from robotics.hardware import wrap_angle
from robotics.motion import ARRIVAL_TOLERANCE_M, go_to
from robotics.scout import SCOUT_COMMANDS
from robotics.sortie import DockInputs, SortieError

SELF_CHECK_AT_S = 0.5
READY_AT_S = 1.0
STATE_PERIOD_S = 5.0
MISSION_PERIOD_S = 1.0
MAP_PERIOD_S = 1.0       # how often a robot shares the changed part of its map (ATH-502)
ALIGNED_YAW_RAD = 0.05
STOPS = ("STOP", "DISABLE_MOTORS")
LAB_TIMEOUT_S = 3.0
COMMAND_TTL_MS = 2000
# What another robot may ask of this one: assignment control only, never direct driving.
PEER_COMMANDS = {"STOP", "MISSION_START", "MISSION_PAUSE", "MISSION_RESUME", "MISSION_CANCEL", *SCOUT_COMMANDS}
# States in which the drive may be enabled; a scout's lock can still hold it (I-4).
MOTION_STATES = ("READY", "DEPLOYING", "EXPLORING", "RETURNING", "DOCKING")
SCOUT_MOVEMENT = {"deploying": "deploying", "returning": "returning", "aligning": "docking", "docking": "docking"}
REMEMBERED_COMMANDS = 500
EPS = 1e-9


@dataclass
class AgentConfig:
    target_speed_mps: float
    max_speed_mps: float
    turn_rate_radps: float
    area_half_width_m: float
    area_half_height_m: float
    pose_period_s: float
    battery_period_s: float
    battery_low_pct: float
    frame: str = "sim_world"
    boot_s: float = SELF_CHECK_AT_S
    self_check_s: float = READY_AT_S - SELF_CHECK_AT_S
    ready_needs_link: bool = False  # a scout is READY only once it is on the broker (ATH-401)


class RobotAgent:
    def __init__(self, robot_id: str, hardware: RobotHardware, transport: Transport,
                 builder: MessageBuilder, config: AgentConfig):
        self.robot_id = robot_id
        self.hw = hardware
        self.transport = transport
        self.builder = builder
        self.config = config
        self.speed = config.target_speed_mps
        self.now = 0.0
        self.state = "BOOTING"
        self.target: tuple[float, float] | None = None
        self.active: dict | None = None  # the MOVE or GO_TO being executed
        self.mission: WaypointMission | None = None  # never driven at the same time as `active`
        self._mission_seen: tuple[str, str] | None = None
        self._booted_at: float | None = None
        self._last_seq: dict[str, int] = {}  # per command stream: GS and R01 count separately
        self.peers: dict[str, dict] = {}  # what this robot has heard from others on the network
        self.link_lost = False
        self._lab: dict[str, dict] = {}  # requests this robot sent and still waits for
        self._answered: OrderedDict[str, None] = OrderedDict()
        self.assignment: dict | None = None  # scout assignment sent by this robot (R01)
        self._acks: OrderedDict[str, tuple[str, dict]] = OrderedDict()
        self._low_battery = False
        self._due = {"pose": 0.0, "battery": 0.0, "state": 0.0, "mission": 0.0, "sortie": 0.0, "buffer": 0.0,
                     "map": 0.0, "edge": 0.0}
        self.outbox = None  # Outbox: this robot's durable messages until the receiver confirms (ATH-301)
        self.inbox = None   # Inbox: durable messages this robot stored for a peer (ATH-301)
        self._to_confirm: list[str] = []
        self.confirmer = {"R02": "R01", "R01": "GS"}.get(robot_id)  # who may clear this robot's outbox
        self.nav = None  # Navigator on this robot's own map (ATH-501); None: free space, straight lines
        self.map_id: str | None = None
        self.explorer: Explorer | None = None  # the explore waypoint being worked (ATH-502)
        self._explore_wp: tuple[str, str] | None = None
        self.autonomy: Autonomy | None = None  # Jaafar's LOCAL autonomy
        self.perception = None  # robotics.perception.Perception when a backend is available (ATH-601)
        self.semantic = SemanticMap(robot_id)  # tracked observations sent as sim.semantic (ATH-602)
        self.camera_range_m = 4.0   # this robot's own camera (set by the robot process)
        self._look: dict | None = None    # active verification of a candidate track (ATH-402)
        self._looked: dict[str, int] = {}
        self.shaper: LinkShaper | None = None  # simulated link capacity in front of MQTT (ATH-603)
        self.edge = EdgeEngine()               # this robot's media decisions (ATH-603)
        self.media = False                     # camera frames only while a link profile is selected
        self._snapshot_for: str | None = None
        self._frame_seq = 0
        self.frames_sent = {"count": 0, "bytes": 0}
        self.scout_radius_m = 0.12
        self._full_map = True
        self._peer_map_session: str | None = None
        self.sync_receiver = None  # SyncReceiver: Jaafar's verified copy of Sfaroot's files (ATH-303)
        self._sync_sent: dict | None = None
        self.self_checked = False
        self.scout = None   # ScoutRole: Sfaroot in Operational Rescue (ATH-401)
        self.sortie = None  # SortieManager: Jaafar in Operational Rescue (ATH-401)
        self.dock_inputs = DockInputs()
        self._sortie_published: str | None = None

    # ---- lifecycle ---------------------------------------------------------
    @property
    def movement(self) -> str:
        if self.scout and self.scout.phase:
            return SCOUT_MOVEMENT[self.scout.phase]
        if self.active:
            return "go_to" if self.active["name"] == "GO_TO" else "manual"
        return "mission" if self.mission and self.mission.running else "stationary"

    @property
    def goal(self) -> tuple[float, float] | None:
        """The point being driven to: a Go To target or the active waypoint of a running mission."""
        if self.target:
            return self.target
        if self.scout and self.scout.target:
            return self.scout.target
        if self.mission and self.mission.running and (waypoint := self.mission.active):
            return waypoint.x_m, waypoint.y_m
        return None

    @property
    def motors_allowed(self) -> bool:
        return self.state in MOTION_STATES and not (self.scout and self.scout.lock)

    @property
    def free_state(self) -> str:
        """The state in which this robot takes missions and driving commands."""
        return "EXPLORING" if self.scout else "READY"

    @property
    def battery_empty(self) -> bool:
        return self.hw.read_battery().soc_pct <= 0

    def start(self, now: float, *, boot: bool, reason: str) -> None:
        """Begin a communication session. `boot=False` starts directly in READY."""
        self.now = now
        self._last_seq = {}
        self._due = dict.fromkeys(self._due, now)
        self.self_checked = not boot
        if boot:
            self._booted_at = now
            self._set_state("BOOTING", reason)
        else:
            self._set_state("READY", reason)
        self.report(now)

    def halt(self, reason: str, detail: str) -> None:
        """Leave the robot motionless; used before power is removed."""
        self._cancel_active(reason, detail)
        if self.mission and not self.mission.final:
            self.mission.cancel(self.now, detail)
            self._mission_changed()
        self.hw.set_motors_enabled(False)

    def _set_state(self, state: str, reason: str) -> None:
        previous, self.state = self.state, state
        self.hw.set_motors_enabled(self.motors_allowed)
        self._publish_state(None if previous == state else previous, reason)

    def _advance_boot(self) -> None:
        if self._booted_at is None:
            return
        if self.boot_hangs:
            return  # simulated: the controller never finishes booting (SortieFaults.boot_hangs)
        elapsed = self.now - self._booted_at + EPS
        c = self.config
        if self.state == "BOOTING" and elapsed >= c.boot_s:
            self._set_state("SELF_CHECK", "boot complete")
        if self.state == "SELF_CHECK" and elapsed >= c.boot_s + c.self_check_s:
            self.self_checked = True
            if c.ready_needs_link and not self.transport.status().connected:
                return  # waiting for the broker
            self._booted_at = None
            self._set_state("READY", "self check passed" + (", connected to the broker" if c.ready_needs_link else ""))

    boot_hangs = False

    # ---- control loop ------------------------------------------------------
    def control(self, now: float) -> None:
        """Choose the velocity for the next tick."""
        self.now = now
        self._advance_boot()
        if self.sortie:
            pose = self.hw.read_pose()
            moving = self.movement != "stationary" or self.hw.read_velocity() != (0.0, 0.0)
            if self.autonomy and self.sortie.holds_position and self.movement == "mission":
                # the exploring mission holds Jaafar still while the sortie needs the bay (see
                # _drive_explore): the interlock then goes by Jaafar's measured motion
                moving = self.hw.read_velocity() != (0.0, 0.0)
            self.sortie.tick(now, self.dock_inputs, (pose.x_m, pose.y_m, pose.yaw_rad), moving)
        if self.mission:
            self.mission.track(self.hw.read_distance())
        if self.scout:
            self.scout.sample(now)
            self.scout.sync_tick()
        if self.sync_receiver:
            self._sync_tick()
        if self.autonomy:
            self.autonomy.tick()
        if self.scout and self.scout.drive(now):
            return
        if not self.active:
            self._drive_mission()
            return
        params = self.active["params"]
        if self.active["name"] == "GO_TO":
            linear, angular, remaining = self._steer(self.target, self.speed)
            if self.nav and self.nav.status == "unreachable":
                self.publish_event("PATH_NOT_FOUND", "warning", f"{self.robot_id} to {self.target}: {self.nav.reason}")
                self._finish_active("failed", "execution_error", self.nav.reason)
            elif remaining <= ARRIVAL_TOLERANCE_M:
                self._finish_active("completed", None, f"arrived, {remaining:.3f} m from target")
            else:
                self.hw.set_velocity(linear, angular)
        elif now + EPS >= self.active["lease_until"]:
            self._finish_active("completed", None, "lease ended")
        else:
            linear = {"forward": self.speed, "backward": -self.speed}.get(params["direction"], 0.0)
            turn = self.config.turn_rate_radps
            angular = {"left": turn, "right": -turn}.get(params["direction"], 0.0)
            self.hw.set_velocity(linear, angular)

    def _drive_mission(self) -> None:
        mission = self.mission
        waypoint = mission.active if mission and mission.running else None
        if not waypoint:
            self.hw.stop()
            return
        if waypoint.explore is not None:
            self._drive_explore(waypoint)
            return
        linear, angular, remaining = self._steer((waypoint.x_m, waypoint.y_m), waypoint.speed_mps or self.speed)
        if self.nav and self.nav.status == "unreachable":
            self.hw.stop()
            self.publish_event("PATH_NOT_FOUND", "warning", f"waypoint {waypoint.waypoint_id}: {self.nav.reason}")
            self.mission.fail(self.now, f"waypoint {waypoint.waypoint_id}: {self.nav.reason}")
            self._mission_changed()
        elif remaining <= ARRIVAL_TOLERANCE_M:
            self.hw.stop()
            mission.reached(self.now)
            self._mission_changed()
        else:
            self.hw.set_velocity(linear, angular)

    # ---- exploration (ATH-502) ---------------------------------------------------------
    def sense(self, scan: list, max_range_m: float) -> None:
        """A range scan from this robot's sensor, at its current pose."""
        if not self.nav:
            return
        pose = self.hw.read_pose()
        self.nav.local.integrate((pose.x_m, pose.y_m, pose.yaw_rad), scan, max_range_m)

    def perceive(self, blobs: list[dict]) -> list[dict]:
        """One camera frame: classify and place each blob with this robot's pose."""
        if not self.perception:
            return []
        detections = self.perception.process(self.hw.read_pose(), blobs, self.now)
        # the raw alternative: every frame's blobs as they would be serialised (measured, not estimated)
        self.semantic.raw_bytes += len(json.dumps(blobs, separators=(",", ":")))
        self.semantic.add(detections)
        for track in self.semantic.changed():
            if self.media and self.edge.mode == "LOW" and track.status == "observed" \
                    and track.cls in ("person", "hazard") and track.n < 5:
                self._snapshot_for = track.id  # one small picture of what was found
            message = self.builder.build("sim.semantic", {"sim_time_s": round(self.now, 6), **track.payload(self.robot_id)})
            self.semantic.semantic_bytes += len(json.dumps(message, separators=(",", ":")))
            self.semantic.messages += 1
            self._send(message)
        return detections

    def _drive_explore(self, waypoint) -> None:
        mission, now = self.mission, self.now
        if not self.nav:
            mission.reached(now, "no map: exploration needs an inserted environment")
            self._mission_changed()
            return
        if self.sortie and self.sortie.holds_position:
            self.hw.stop()  # Jaafar's bay is Sfaroot's rendezvous while it leaves or docks
            return
        key = (mission.plan_id, waypoint.waypoint_id)
        if self._explore_wp != key:
            self._explore_wp, self.explorer = key, None
        if self.explorer is None:
            linear, angular, remaining = self._steer((waypoint.x_m, waypoint.y_m), waypoint.speed_mps or self.speed)
            if remaining <= ARRIVAL_TOLERANCE_M or self.nav.status == "unreachable":
                self.hw.stop()
                self.nav.cancel()
                self.explorer = Explorer(self.nav, (waypoint.x_m, waypoint.y_m), waypoint.explore.get("radius_m"), now)
                self.publish_event("EXPLORATION_STARTED", "info",
                                   f"exploring {'the whole map' if waypoint.explore.get('radius_m') is None else 'within %.1f m' % waypoint.explore['radius_m']} "
                                   f"of ({waypoint.x_m:.2f}, {waypoint.y_m:.2f}) with {self.robot_id}'s own map")
            else:
                self.hw.set_velocity(linear, angular)
            return
        explorer, autonomy = self.explorer, self.autonomy
        if self._low_battery and not explorer.done:
            explorer.done, explorer.stopped_early = True, True
            explorer.summary = f"stopped early: battery low; {self.nav.local.coverage_m2(own=True)} m2 seen, frontiers left unexplored"
        if autonomy and autonomy.state in ("RETURNING", "AT_RENDEZVOUS", "WAITING_FOR_SCOUT"):
            self._to_rendezvous()
            return
        if autonomy and autonomy.state in ("COMPLETED", "INCOMPLETE"):
            self.mission_complete_autonomy()
            return
        if self._verify_candidates(now):
            return  # turned to look at a possible person or hazard again
        goal = explorer.step(self.hw.read_pose(), now)
        if goal is None:
            self.hw.stop()
            if autonomy and autonomy.exploration_finished(explorer.summary) in ("rendezvous", "turning"):
                return
            reason = autonomy.reason if autonomy else explorer.summary
            self.publish_event("EXPLORATION_FINISHED", "info", f"{self.robot_id}: {reason}; "
                               f"{self.nav.local.coverage_m2()} m2 of floor seen")
            if not autonomy or autonomy.state in ("COMPLETED", "INCOMPLETE"):
                mission.reached(now, reason[:300])
                self._mission_changed()
            return
        linear, angular, _ = self._steer(goal, waypoint.speed_mps or self.speed)
        self.hw.set_velocity(linear, angular)

    LOOK_ATTEMPTS = 2
    LOOK_HOLD_S = 2.5   # about two camera frames once facing it

    def _verify_candidates(self, now: float) -> bool:
        """Active perception: a possible person or hazard seen fewer than 3 times is worth a second
        look. Stop exploring, face it, watch a few frames, then carry on. True while looking."""
        if not self.perception or not self.nav:
            return False
        pose = self.hw.read_pose()
        if self._look is None:
            for track in self.semantic.tracks:
                if track.cls not in ("person", "hazard") or track.status != "candidate" \
                        or self._looked.get(track.id, 0) >= self.LOOK_ATTEMPTS:
                    continue
                if math.dist((pose.x_m, pose.y_m), (track.x, track.y)) > self.camera_range_m \
                        or not self._line_of_sight(pose, (track.x, track.y)):
                    continue
                self._looked[track.id] = self._looked.get(track.id, 0) + 1
                self._look = {"track": track.id, "at": (track.x, track.y), "until": None}
                self.publish_event("LOOK_AGAIN", "info", f"{self.robot_id} turns to look again at {track.id} "
                                   f"({track.payload(self.robot_id)['label']}, seen {track.n} time(s))")
                break
            if self._look is None:
                return False
        look = self._look
        track = next((t for t in self.semantic.tracks if t.id == look["track"]), None)
        if track is None or track.status == "observed" or (look["until"] is not None and now >= look["until"]):
            self._look = None
            return False
        error = wrap_angle(math.atan2(look["at"][1] - pose.y_m, look["at"][0] - pose.x_m) - pose.yaw_rad)
        if abs(error) > 0.08:
            turn = self.config.turn_rate_radps
            self.hw.set_velocity(0.0, max(-turn, min(turn, 2.5 * error)))
        else:
            self.hw.stop()
            if look["until"] is None:
                look["until"] = now + self.LOOK_HOLD_S
        return True

    def _line_of_sight(self, pose, point) -> bool:
        """No wall of this robot's own map between it and the point."""
        from mapping.grid import OCCUPIED
        g = self.nav.grid
        n = max(2, int(math.dist((pose.x_m, pose.y_m), point) / (g.resolution * 0.5)))
        for k in range(1, n):
            x = pose.x_m + (point[0] - pose.x_m) * k / n
            y = pose.y_m + (point[1] - pose.y_m) * k / n
            r, c = g.cell(x, y)
            if g.inside(r, c) and g.data[r, c] == OCCUPIED and math.dist((x, y), point) > 0.35:
                return False
        return True

    def _to_rendezvous(self) -> None:
        autonomy = self.autonomy
        if autonomy.state != "RETURNING":
            self.hw.stop()
            return
        r = autonomy.rendezvous
        linear, angular, remaining = self._steer((r["x_m"], r["y_m"]), self.speed)
        if self.nav.status == "unreachable":
            self.hw.stop()
            # Sfaroot's recall always targets Jaafar's current bay, so the new version needs no new route
            autonomy.cannot_reach_rendezvous(self.nav.reason)
        elif remaining <= ARRIVAL_TOLERANCE_M:
            error = wrap_angle(r["yaw_rad"] - self.hw.read_pose().yaw_rad)
            if abs(error) <= ALIGNED_YAW_RAD:
                self.hw.stop()
                self.nav.cancel()
                autonomy.arrived_at_rendezvous()
            else:  # face the way Jaafar faced when it deployed: the hatch side was clear then
                turn = self.config.turn_rate_radps
                self.hw.set_velocity(0.0, max(-turn, min(turn, 2.5 * error)))
        else:
            self.hw.set_velocity(linear, angular)

    def mission_complete_autonomy(self) -> None:
        mission = self.mission
        if mission and mission.running and mission.active and mission.active.explore is not None:
            self.hw.stop()
            mission.reached(self.now, (self.autonomy.reason if self.autonomy else "")[:300])
            self._mission_changed()

    def publish_map(self) -> None:
        if not self.nav or not self.map_id:
            return
        patch = self.nav.local.patch(full=self._full_map)
        self._full_map = False
        if patch:
            self._send(self.builder.build("sim.map.update", {
                "sim_time_s": round(self.now, 6), "map_id": self.map_id, "knowledge": self.nav.knowledge, **patch}),
                droppable=True)

    def publish_autonomy(self) -> None:
        if self.autonomy:
            self._send(self.builder.build("sim.autonomy", self.autonomy.report()), droppable=True)

    def scout_fits(self, x: float, y: float, stand: bool) -> bool:
        """On this robot's own map: `stand`: Sfaroot's planner (its footprint with the planning margin,
        on the coarse planning grid) accepts (x, y) as a place to stand, exactly as Sfaroot's own
        navigator will check it; else its body fits there with 2 cm to spare (the straight docking
        leg). No map: unknown, so the configured geometry is used."""
        if not self.nav:
            return True
        _, at = self.nav._local_clearance(x, y, self.scout_radius_m + 0.3)
        if stand:
            key = self.nav.version
            if getattr(self, "_scout_planner_key", None) != key:
                from mapping.planner import Footprint, Planner
                self._scout_planner = Planner(self.nav.planner().grid, Footprint(self.scout_radius_m, self.nav.footprint.margin_m))
                self._scout_planner_key = key
            # where Sfaroot stops to line up: its planner accepts it AND there is real room on the fine
            # map (planning margin + 3 cm), so the local guard does not stop it at a wall corner nearby
            return (self._scout_planner.traversable(x, y)
                    and at(x, y) >= self.scout_radius_m + self.nav.footprint.margin_m + 0.03)
        return at(x, y) >= self.scout_radius_m + 0.02

    def _steer(self, goal: tuple[float, float], speed: float, tight_goal: bool = False) -> tuple[float, float, float]:
        """Planned path on the robot's own map when it has one; a straight line in free space otherwise."""
        pose = self.hw.read_pose()
        if self.nav:
            return self.nav.steer(pose, goal, speed, self.config.turn_rate_radps, tight_goal)
        return go_to(pose, goal, speed, self.config.turn_rate_radps)

    def report(self, now: float) -> None:
        """Publish whatever is due after the body has moved."""
        self.now = now
        if blocked := self.hw.blocked():
            if self.scout and self.scout.phase:
                self.publish_event("MOTION_BLOCKED", "warning", blocked)
                self.scout.blocked(blocked)
            elif self.active:
                self.publish_event("MOTION_BLOCKED", "warning", blocked)
                self._finish_active("failed", "execution_error", blocked)
            elif self.mission and self.mission.running:
                self.publish_event("MOTION_BLOCKED", "warning", blocked)
                self.mission.fail(now, blocked)
                self._mission_changed()
        self._check_battery()
        if now + EPS >= self._due["state"]:
            self._publish_state(None, "periodic")
        if self._is_due("battery", self.config.battery_period_s):
            self.publish_battery()
        if self._is_due("pose", self.config.pose_period_s):
            self.publish_motion()
        if self.mission and self._is_due("mission", MISSION_PERIOD_S):
            self.publish_mission(droppable=True)
        if self.sortie and self._is_due("sortie", MISSION_PERIOD_S):
            self.publish_sortie(droppable=True)
            self.publish_autonomy()
        if self.nav and self.map_id and self._is_due("map", MAP_PERIOD_S) and self.state != "OFFLINE":
            self.publish_map()
        if self.media and self._is_due("edge", 1.0):
            self.edge.update(now, self.shaper.view() if self.shaper else None)
            if int(now) % 2 == 0:
                self.publish_edge()
        self.drain()
        if (self.outbox or self.inbox) and self._is_due("buffer", MISSION_PERIOD_S):
            self._send(self.builder.build("sim.buffer", {
                "sim_time_s": round(self.now, 6), "outbox": self.outbox.stats() if self.outbox else None,
                "inbox": self.inbox.stats() if self.inbox else None}), droppable=True)

    def _is_due(self, key: str, period: float) -> bool:
        if self.now + EPS < self._due[key]:
            return False
        self._due[key] += period
        return True

    def _check_battery(self) -> None:
        soc = self.hw.read_battery().soc_pct
        if soc <= self.config.battery_low_pct and not self._low_battery:
            self._low_battery = True
            self.publish_event("BATTERY_LOW", "warning", f"reported charge {soc:.1f} %")
        elif soc > self.config.battery_low_pct + 2:
            self._low_battery = False

    # ---- commands ----------------------------------------------------------
    def process_commands(self) -> None:
        while (item := self.transport.receive()) is not None:
            self.handle(item[1])

    def handle(self, raw: bytes) -> None:
        """Apply the checks of docs/INTERFACES.md section 3, in order, then execute."""
        try:
            message = json.loads(raw)
        except ValueError:
            self.publish_event("INVALID_MESSAGE", "warning", "command is not valid JSON")
            return
        errors = validate(message)
        payload = message.get("payload") if isinstance(message, dict) else None
        command_id = payload.get("command_id") if isinstance(payload, dict) else None
        if errors:
            if isinstance(command_id, str) and message.get("type") in ("command", "sim.command"):
                probe = {"command_id": command_id, "status": "rejected", "reason": "invalid"}
                ack = self.builder.build(message["type"] + ".ack", probe)
                if not validate(ack):
                    self._send(ack)
                    return
            self.publish_event("INVALID_MESSAGE", "warning", errors[0][:200])
            return
        if message["type"] not in ("command", "sim.command"):
            self._observe(message)
            return
        kind, name = message["type"], payload["name"]
        if command_id in self._acks:
            self._send(self.builder.build(*self._acks[command_id]))
            return
        is_stop = name in STOPS
        reason, detail = self._refusal(message, is_stop)
        if not reason and name.startswith("MISSION_"):
            # Applied before the ACK, so "accepted" always means the mission really changed.
            try:
                self._apply_mission(name, payload["params"])
            except MissionError as error:
                reason, detail = "unsafe_state", str(error)
        if reason:
            self._ack(kind, command_id, "rejected", reason, detail)
            return
        stream = message["stream_id"]
        self._last_seq[stream] = max(self._last_seq.get(stream, -1), message["seq"])
        self._ack(kind, command_id, "accepted")
        if name.startswith("MISSION_"):
            self._ack(kind, command_id, "completed")
            self._mission_changed()
        else:
            self._execute(kind, command_id, name, payload["params"])
        self.publish_motion()

    def _refusal(self, message: dict, is_stop: bool) -> tuple[str | None, str]:
        payload = message["payload"]
        name, params = payload["name"], payload["params"]
        if payload["target"] != self.robot_id:
            return "invalid", f"addressed to {payload['target']}"
        if message["sender_id"] not in ("GS", "R01") or message["sender_id"] == self.robot_id:
            return "unauthorized", f"{message['sender_id']} may not command {self.robot_id}"
        if message["sender_id"] != "GS" and name not in PEER_COMMANDS:
            return "unauthorized", f"{message['sender_id']} may assign missions, not send {name}"
        if is_stop:
            return None, ""
        if message["session_id"] != self.builder.session_id:
            return "wrong_session", "session is not the current one"
        last = self._last_seq.get(message["stream_id"], -1)
        if message["seq"] <= last:
            return "out_of_order", f"seq {message['seq']} after {last}"
        if message["time_basis"] != "synced":
            return "clock_unsynced", "sender clock is not synchronised"
        age_ms = (datetime.now(timezone.utc) - parse_ts(message["ts"])).total_seconds() * 1000
        if age_ms > message["ttl_ms"]:
            return "expired", f"age {age_ms:.0f} ms, limit {message['ttl_ms']} ms"
        if message["type"] == "command":
            return "unsafe_state", f"{name} is not implemented yet"
        if name in SCOUT_COMMANDS:
            if not self.scout:
                return "unsafe_state", f"{self.robot_id} is not a docked scout in this profile"
            return self.scout.refusal(message["sender_id"], name)
        if self.scout and name == "MISSION_START" and message["sender_id"] != "R01":
            return "unauthorized", "in Operational Rescue, Sfaroot's missions come through Jaafar"
        if self.sortie and self.sortie.holds_position and name in ("MOVE", "GO_TO", "MISSION_START", "MISSION_RESUME"):
            return "unsafe_state", (f"Jaafar holds its position while the sortie is {self.sortie.state}: "
                                    "its bay is Sfaroot's rendezvous point")
        if not finite(params):
            return "invalid", "parameters must be finite numbers"
        if name == "SET_SPEED" and params["speed_mps"] > self.config.max_speed_mps:
            return "invalid", f"above the {self.config.max_speed_mps} m/s limit"
        if name == "GO_TO" and not self._inside(params["x_m"], params["y_m"]):
            return "invalid", "target is outside the operating area"
        for point in params.get("waypoints", params.get("pending", [])):
            if not self._inside(point["x_m"], point["y_m"]):
                return "invalid", f"waypoint {point['waypoint_id']} is outside the operating area"
            if (point.get("speed_mps") or 0) > self.config.max_speed_mps:
                return "invalid", f"waypoint {point['waypoint_id']} is above the {self.config.max_speed_mps} m/s limit"
        if name in ("MOVE", "GO_TO") and self.mission and self.mission.running:
            return "unsafe_state", "a waypoint mission is running; pause it before driving manually"
        if name == "RENEW_LEASE" and (not self.active or self.active["name"] != "MOVE"
                                      or self.active["command_id"] != params["move_command_id"]):
            return "unsafe_state", "that movement is no longer active"
        if name in ("MOVE", "GO_TO", "MISSION_START", "MISSION_RESUME") and self.state != self.free_state:
            return "unsafe_state", f"robot is {self.state}" + (", not out of the bay" if self.scout else "")
        return None, ""

    def _inside(self, x_m: float, y_m: float) -> bool:
        return abs(x_m) <= self.config.area_half_width_m and abs(y_m) <= self.config.area_half_height_m

    def _apply_mission(self, name: str, params: dict) -> None:
        """Change the waypoint mission or raise MissionError and change nothing."""
        now, mission = self.now, self.mission
        if name == "MISSION_START":
            busy = mission is not None and not mission.final
            if not params["replace"]:
                if busy:
                    raise MissionError(f"mission {mission.plan_id[:8]} is {mission.state}; "
                                       "replace it deliberately")
                if self.active:
                    raise MissionError(f"a {self.movement} movement is active; replace it deliberately")
            if mission and mission.plan_id == params["plan_id"]:
                raise MissionError("this mission ID was already used")
            new = WaypointMission.start(params["plan_id"], params["waypoints"], now,
                                        self.hw.read_distance())
            if busy:
                mission.cancel(now, "replaced by a new mission")
                self._mission_changed()
            self._cancel_active("superseded", "replaced by a waypoint mission")
            self.mission = new
            whole = len(new.waypoints) == 1 and new.waypoints[0].explore is not None \
                and new.waypoints[0].explore.get("radius_m") is None
            self.autonomy = Autonomy(self, now, deploy_scout=self.sortie is not None
                                     and new.waypoints[0].explore.get("deploy_scout", True),
                                     scout_radius_m=self.scout_radius_m) \
                if whole and self.nav and self.robot_id == "R01" else None
            return
        if not mission or mission.plan_id != params["plan_id"]:
            raise MissionError("no such mission on this robot")
        if name == "MISSION_PAUSE":
            mission.pause(now, "paused by operator")
        elif name == "MISSION_RESUME":
            if self.active:
                raise MissionError(f"a {self.movement} movement is active; stop it first")
            mission.resume(now)
        elif name == "MISSION_CANCEL":
            mission.cancel(now, "cancelled by operator")
        elif name == "MISSION_SKIP":
            mission.skip(params["waypoint_id"], now)
        elif name == "MISSION_UPDATE":
            mission.replace_pending(params["pending"], now)
        elif name == "MISSION_CLEAR":
            if not mission.final:
                raise MissionError(f"mission is {mission.state}; cancel it first")
            self.mission = None
        self.hw.stop()

    def _mission_changed(self) -> None:
        """Publish the mission and announce a new final state once."""
        mission = self.mission
        if mission and mission.final and self._mission_seen != (mission.plan_id, mission.state):
            severity = "info" if mission.state == "COMPLETED" else "warning"
            progress = mission.progress()
            self.publish_event(f"MISSION_{mission.state}", severity,
                               f"{progress['reached']} of {progress['total']} waypoints reached"
                               + (f"; {mission.reason}" if mission.reason else ""))
        if mission:
            self._mission_seen = (mission.plan_id, mission.state)
        self.publish_mission()

    def _execute(self, kind: str, command_id: str, name: str, params: dict) -> None:
        if name in SCOUT_COMMANDS:
            self.scout.execute(kind, command_id, name, params)
            return
        if name in STOPS:
            if self.scout:
                self.scout.cancel(f"cancelled by {name}")
            self._cancel_active("stopped", f"cancelled by {name}")
            self.hw.stop()
            if self.mission and self.mission.running:
                self.mission.pause(self.now, f"paused by {name}")
                self._mission_changed()
            if name == "DISABLE_MOTORS":
                self._booted_at = None
                self._set_state("SAFE_STOP", "motors disabled by command")
        elif name == "SET_SPEED":
            self.speed = float(params["speed_mps"])
        elif name == "RENEW_LEASE":
            self.active["lease_until"] = self.now + params["lease_s"]
        else:
            self._cancel_active("superseded", f"replaced by {name}")
            self.active = {"kind": kind, "command_id": command_id, "name": name, "params": params,
                           "lease_until": self.now + params.get("lease_s", 0)}
            if name == "GO_TO":
                self.target = (float(params["x_m"]), float(params["y_m"]))
            self._ack(kind, command_id, "executing")
            return
        self._ack(kind, command_id, "completed")

    def _cancel_active(self, reason: str, detail: str) -> None:
        self._finish_active("cancelled", reason, detail)

    def _finish_active(self, status: str, reason: str | None, detail: str) -> None:
        if not self.active:
            return
        done, self.active, self.target = self.active, None, None
        self.hw.stop()
        self._ack(done["kind"], done["command_id"], status, reason, detail)
        self.publish_motion()

    # ---- the network: peers, Communication Lab, assignments (ATH-201) -------------
    def link_changed(self, connected: bool) -> None:
        """The robot's own connection to the broker. Losing it stops motion that needs an operator.

        Manual movement and Go To are cancelled and a running mission is paused; nothing resumes
        by itself when the link returns (D-29, proposed).
        """
        if connected == (not self.link_lost):
            return
        self.link_lost = not connected
        if self.link_lost:
            if self.scout:
                self.scout.cancel("link to the broker lost")
            self._cancel_active("stopped", "link to the broker lost")
            paused = bool(self.mission and self.mission.running)
            if paused:
                self.mission.pause(self.now, "paused: link to the broker lost")
            self.hw.stop()
            if self.outbox is not None:  # kept and delivered after reconnection (ATH-301)
                self.publish_event("LINK_LOST", "warning", f"lost the broker at {self.now:.2f} s"
                                   + ("; mission paused" if paused else ""))
        else:
            self._publish_state(None, "link restored")
            self.publish_mission()
            self.publish_event("LINK_RESTORED", "info", "connected to the broker again")

    def recalled(self, why: str) -> None:
        """A scout told to return: whatever it was doing ends here, visibly."""
        self._cancel_active("superseded", why)
        if self.mission and not self.mission.final:
            self.mission.cancel(self.now, why)
            self._mission_changed()

    def _observe(self, message: dict) -> None:
        """A valid message from another identity that is not a command for this robot."""
        sender, payload, kind = message["sender_id"], message["payload"], message["type"]
        if sender == self.robot_id:
            return
        if self.inbox is not None and sender == "R02" and data_class(message):
            self.inbox.store(message)  # committed to disk before it is confirmed; duplicates confirmed again
            if message["msg_id"] not in self._to_confirm:
                self._to_confirm.append(message["msg_id"])
        if kind == "sim.store.ack":
            if self.outbox is not None and sender == self.confirmer and payload["receiver"] == sender:
                self.outbox.confirm(payload["msg_ids"])
            return
        if message["replayed"]:
            return  # buffered history: stored above, never treated as live state
        if kind == "sim.map.update":
            if self.nav and sender in ("R01", "R02") and payload["map_id"] == self.map_id:
                if message["session_id"] != self._peer_map_session:
                    self._peer_map_session, self._full_map = message["session_id"], True  # a new peer gets all of it
                self.nav.local.merge(payload)
            return
        if kind in ("sync.status", "sim.sync.request") and sender == "R01" and self.scout:
            self.scout.on_sync(kind, payload)
            return
        if kind in ("sync.manifest", "sim.sync.chunk") and sender == "R02":
            if self.sync_receiver is not None:
                self._receive_sync(kind, payload)
            return
        if self.sortie and sender == "R02":
            self.sortie.observe(kind, payload, message["session_id"])
        if kind != "sim.presence":  # presence may be an old retained will
            self.peers[sender] = {"session_id": message["session_id"], "seen": time.monotonic()}
        elif not payload["online"]:
            self.peers.pop(sender, None)
        if kind == "sim.lab.request" and payload["to"] == self.robot_id:
            self._answer_lab(message)
        elif kind == "sim.lab.response" and payload["to"] == self.robot_id:
            self._lab_answered(payload)
        elif self.assignment and sender == self.assignment["robot"]:
            self._follow_assignment(kind, payload)

    # ---- final sync, Jaafar's side (ATH-303) --------------------------------------
    def _receive_sync(self, kind: str, payload: dict) -> None:
        r = self.sync_receiver
        if kind == "sync.manifest":
            if not (self.sortie and self.sortie.state == "SYNCING"):
                return  # a manifest is taken only while the sortie is synchronising
            if payload["manifest_id"] != r.manifest_id:
                self._sync_sent = None
                self.publish_event("SCOUT_SYNC_STARTED", "info",
                                   f"manifest of {len(payload['files'])} files from Sfaroot")
            self._request(r.start(payload["manifest_id"], payload["files"]))
            self._sync_status(force=True)  # also answers a repeated manifest
        elif payload["manifest_id"] == r.manifest_id:
            r.chunk(payload["manifest_id"], payload)
            self._sync_status()

    def _request(self, file_ids: list[str]) -> None:
        for i in range(0, len(file_ids), 50):
            self._send(self.builder.build("sim.sync.request", {"manifest_id": self.sync_receiver.manifest_id,
                                                               "file_ids": file_ids[i:i + 50]}))

    def _sync_tick(self) -> None:
        r = self.sync_receiver
        if r.manifest_id and self._sync_sent and self._sync_sent["phase"] == "transferring":
            self._request(r.due())  # silent or mismatched files are asked for again
            self._sync_status()

    def _sync_status(self, force: bool = False) -> None:
        r = self.sync_receiver
        status = r.status()
        if status == self._sync_sent and not force:
            return
        if status["phase"] in ("complete", "incomplete") and (self._sync_sent or {}).get("phase") != status["phase"]:
            self.publish_event("SCOUT_SYNC_COMPLETE" if status["phase"] == "complete" else "SCOUT_SYNC_INCOMPLETE",
                               "info" if status["phase"] == "complete" else "critical",
                               f"{status['required_verified']} of {status['required_total']} files verified on Jaafar"
                               + (f", {r.mismatches()} checksum or size mismatches resent" if r.mismatches() else ""))
        self._sync_sent = status
        self._send(self.builder.build("sync.status", status))
        if self.sortie:
            self.sortie.sync = {"manifest_id": status["manifest_id"], "phase": status["phase"],
                                "required_total": status["required_total"],
                                "required_verified": status["required_verified"],
                                "failed": len(status["failed_file_ids"]), "mismatches": r.mismatches()}
            self.sortie.changed()

    def _answer_lab(self, request: dict) -> None:
        payload = request["payload"]
        if payload["request_id"] in self._answered:
            return  # an MQTT duplicate; answered once already
        self._answered[payload["request_id"]] = None
        while len(self._answered) > REMEMBERED_COMMANDS:
            self._answered.popitem(last=False)
        pose, battery = self.hw.read_pose(), self.hw.read_battery()
        data = {
            "ping": {},
            "status": {"state": self.state, "movement": self.movement, "link_lost": self.link_lost,
                       "mission": self.mission.state if self.mission else None},
            "position": {"x_m": round(pose.x_m, 4), "y_m": round(pose.y_m, 4),
                         "yaw_rad": round(pose.yaw_rad, 5), "frame": self.config.frame},
            "battery": {"soc_pct": round(battery.soc_pct, 3), "voltage_v": round(battery.voltage_v, 3)},
            "notify": {"received": payload.get("text", "")[:200]},
        }[payload["kind"]]
        self._send(self.builder.build("sim.lab.response", {
            "request_id": payload["request_id"], "to": request["sender_id"], "kind": payload["kind"],
            "ok": True, "reason": None, "data": data}))
        if payload["kind"] == "notify":
            self.publish_event("PEER_NOTIFICATION", "info", f"from {request['sender_id']}: {payload.get('text', '')[:160]}")

    def send_lab(self, request_id: str, to: str, kind: str, text: str = "") -> dict:
        """Communication Lab: send one request from this robot's own client and time the answer."""
        payload = {"request_id": request_id, "to": to, "kind": kind}
        if text:
            payload["text"] = text[:200]
        message = self.builder.build("sim.lab.request", payload)
        sent = self.transport.publish(topic(self.builder.mission_id, to, "sim.lab.request"),
                                      json.dumps(message, separators=(",", ":")).encode())
        if not sent:
            self._lab_result(payload, "not_sent", None, "not connected to the broker")
            return {"sent": False}
        self._lab[request_id] = {"to": to, "kind": kind, "since": time.perf_counter()}
        return {"sent": True}

    def _lab_answered(self, response: dict) -> None:
        pending = self._lab.pop(response["request_id"], None)
        if pending:
            rtt = (time.perf_counter() - pending["since"]) * 1000
            self._lab_result({**pending, "request_id": response["request_id"]},
                             "answered" if response["ok"] else "refused", round(rtt, 3), response["reason"] or "")

    def check_lab_timeouts(self) -> None:
        now = time.perf_counter()
        for request_id, pending in list(self._lab.items()):
            if now - pending["since"] > LAB_TIMEOUT_S:
                del self._lab[request_id]
                self._lab_result({**pending, "request_id": request_id}, "timeout", None,
                                 f"no answer within {LAB_TIMEOUT_S:.0f} s")

    def _lab_result(self, request: dict, outcome: str, rtt_ms: float | None, detail: str) -> None:
        result = {"request_id": request["request_id"], "to": request["to"], "kind": request["kind"],
                  "outcome": outcome, "rtt_ms": rtt_ms}
        if detail:
            result["detail"] = detail[:200]
        self._send(self.builder.build("sim.lab.result", result))

    def assign_scout(self, robot: str, plan_id: str, waypoints: list[dict]) -> dict:
        """Jaafar sends a waypoint mission to another robot over the network.

        The other robot decides: it checks the command like any other and may refuse, for example
        because it is busy. Jaafar never touches its position.
        """
        try:
            command_id = self.peer_command(robot, "MISSION_START",
                                           {"plan_id": plan_id, "waypoints": waypoints, "replace": False})
        except SortieError as error:
            return {"sent": False, "detail": str(error)}
        self.assignment = {"robot": robot, "plan_id": plan_id, "command_id": command_id, "state": "sent"}
        self.publish_event("SCOUT_ASSIGNED", "info", f"{robot}: {len(waypoints)} waypoints, mission {plan_id[:8]}")
        return {"sent": True, "command_id": command_id}

    def peer_command(self, robot: str, name: str, params: dict) -> str:
        """Publish a command to another robot from this robot's own client. Returns its command ID."""
        peer = self.peers.get(robot)
        if not peer:
            raise SortieError(f"{robot} has not been heard on the network")
        command_id = str(uuid.uuid4())
        message = self.builder.build("sim.command", {
            "command_id": command_id, "target": robot, "name": name, "params": params},
            stream=f"command.{robot}", session_id=peer["session_id"], ttl_ms=COMMAND_TTL_MS)
        if errors := validate(message):
            raise SortieError(errors[0][:200])
        if not self.transport.publish(topic(self.builder.mission_id, robot, "command"),
                                      json.dumps(message, separators=(",", ":")).encode(),
                                      expiry_s=COMMAND_TTL_MS / 1000):
            raise SortieError("not connected to the broker")
        return command_id

    def _follow_assignment(self, kind: str, payload: dict) -> None:
        a = self.assignment
        if kind == "sim.command.ack" and payload["command_id"] == a["command_id"]:
            if payload["status"] == "rejected":
                a["state"] = "refused"
                busy = "busy" if payload["reason"] == "unsafe_state" else payload["reason"]
                self.publish_event("SCOUT_REFUSED", "warning", f"{a['robot']} refused ({busy}): {payload.get('detail', '')}")
                self.assignment = None
            elif payload["status"] == "completed" and a["state"] == "sent":
                a["state"] = "accepted"
                self.publish_event("SCOUT_ACCEPTED", "info", f"{a['robot']} started mission {a['plan_id'][:8]}")
        elif kind == "sim.mission" and payload["mission"] and payload["mission"]["plan_id"] == a["plan_id"]:
            state = payload["mission"]["state"]
            if state in ("COMPLETED", "CANCELLED", "FAILED"):
                progress = payload["mission"]["progress"]
                self.publish_event(f"SCOUT_{state}", "info" if state == "COMPLETED" else "warning",
                                   f"{a['robot']}: {progress['reached']} of {progress['total']} waypoints reached")
                self.assignment = None

    # ---- publishing --------------------------------------------------------
    def _send(self, message: dict, droppable: bool = False) -> None:
        route = topic(self.builder.mission_id, self.robot_id, message["type"])
        durable = self.outbox is not None and data_class(message) is not None
        if durable and not self.outbox.put(message, route):
            return  # refused by the class limit; counted in the outbox statistics
        data = json.dumps(message, separators=(",", ":")).encode()
        if self.shaper is not None:  # the simulated link decides when it goes (ATH-603)
            self.shaper.offer(message["type"], route, data, self.now)
            if durable:
                self.outbox.sent(message["msg_id"])  # an attempt; it stays until the receiver confirms it
            self.drain()
            return
        sent = self.transport.publish(route, data, droppable=droppable)
        if durable and sent:
            self.outbox.sent(message["msg_id"])  # stays until the receiver's application confirms it

    REPLAY_PER_TICK = 5  # rate limit for sending buffered history (CR-11)

    # ---- adaptive communication (ATH-603) ----------------------------------------------------
    def set_link(self, profile: str) -> None:
        """OFF: unshaped, no camera media (earlier behaviour). Otherwise a simulated capacity profile."""
        if profile == "OFF":
            if self.shaper:
                self.drain()
            self.shaper, self.media = None, False
            return
        if self.shaper is None:
            self.shaper = LinkShaper(profile)
        else:
            self.shaper.set_profile(profile)
        if not self.media:
            self._due["edge"] = self.now
        self.media = True

    def drain(self) -> None:
        if self.shaper is None:
            return
        if not self.transport.status().connected:
            self.shaper.link_lost()
            return
        self.shaper.drain(self.now, lambda route, data: self.transport.publish(route, data))

    def media_request(self, now: float) -> dict | None:
        """What camera image this robot wants now: a live frame for its media mode, or a snapshot of
        a new person or hazard track in LOW mode. None: no image."""
        if not self.media:
            return None
        if self._snapshot_for:
            from robotics.edge import SETTINGS
            return {**SETTINGS["LOW"], "reason": "snapshot", "track_id": self._snapshot_for}
        spec = self.edge.frame_due(now)
        return {**spec, "reason": "live", "track_id": None} if spec else None

    def send_frame(self, image, spec: dict) -> None:
        import base64
        import io
        from PIL import Image
        picture = Image.fromarray(image)
        if picture.size != tuple(spec["size"]):
            picture = picture.resize(tuple(spec["size"]))
        buffer = io.BytesIO()
        picture.save(buffer, format="JPEG", quality=spec["quality"])
        jpeg = buffer.getvalue()
        self._frame_seq += 1
        if spec["reason"] == "snapshot":
            self._snapshot_for = None
        self.frames_sent["count"] += 1
        self.frames_sent["bytes"] += len(jpeg)
        self._send(self.builder.build("sim.frame", {
            "sim_time_s": round(self.now, 6), "frame": self._frame_seq, "captured_at_s": round(self.now, 6),
            "reason": spec["reason"], "track_id": spec["track_id"], "mode": self.edge.mode,
            "width": spec["size"][0], "height": spec["size"][1], "quality": spec["quality"],
            "encoding": "jpeg-base64", "bytes": len(jpeg), "data": base64.b64encode(jpeg).decode("ascii")}),
            droppable=True)

    def publish_edge(self) -> None:
        self._send(self.builder.build("sim.edge", {
            "sim_time_s": round(self.now, 6), **self.edge.view(), "media": self.media,
            "shaper": self.shaper.view() if self.shaper else None, "frames_sent": dict(self.frames_sent),
            "semantic_bytes": self.semantic.semantic_bytes}), droppable=True)

    def flush_durable(self) -> None:
        """Send buffered history that is due, and confirm what this robot has stored. Called each tick."""
        if not self.transport.status().connected:
            return
        if self.outbox:
            for msg_id, route, message in self.outbox.due(self.REPLAY_PER_TICK):
                data = json.dumps(message, separators=(",", ":")).encode()
                if self.shaper is not None:
                    self.shaper.offer(message["type"], route, data, self.now)
                    self.outbox.sent(msg_id)
                elif self.transport.publish(route, data):
                    self.outbox.sent(msg_id)
        if self._to_confirm:
            ids, self._to_confirm = self._to_confirm[:100], self._to_confirm[100:]
            self._send(self.builder.build("sim.store.ack", {"receiver": self.robot_id, "msg_ids": ids}))

    def _ack(self, kind: str, command_id: str, status: str, reason: str | None = None,
             detail: str = "") -> None:
        payload = {"command_id": command_id, "status": status, "reason": reason}
        if detail:
            payload["detail"] = detail
        self._acks[command_id] = (kind + ".ack", payload)
        self._acks.move_to_end(command_id)
        while len(self._acks) > REMEMBERED_COMMANDS:
            self._acks.popitem(last=False)
        self._send(self.builder.build(kind + ".ack", payload))

    def publish_event(self, code: str, severity: str, detail: str) -> None:
        message = self.builder.build("event", {
            "event_id": str(uuid.uuid4()), "code": code, "severity": severity, "detail": detail})
        if self.scout:
            self.scout.log_event(message)  # into the sortie's own event file, synced at docking
        self._send(message)

    def _publish_state(self, previous: str | None, reason: str) -> None:
        self._due["state"] = self.now + STATE_PERIOD_S
        self._send(self.builder.build("state.robot", {
            "state": self.state, "previous": previous, "reason": reason, "link_lost": self.link_lost,
            "motors_enabled": self.motors_allowed, "faults": []}))

    def publish_heartbeat(self, uptime_s: float) -> None:
        self._send(self.builder.build("heartbeat", {
            "uptime_s": round(uptime_s, 3), "lifecycle_state": self.state,
            "healthy": self.state not in ("FAULT", "SAFE_STOP")}), droppable=True)

    def publish_battery(self) -> None:
        b = self.hw.read_battery()
        self._send(self.builder.build("telemetry.battery", {
            "soc_pct": round(b.soc_pct, 4), "voltage_v": round(b.voltage_v, 3),
            "current_a": b.current_a, "charging": b.charging}), droppable=True)

    def publish_sortie(self, droppable: bool = False) -> None:
        """Jaafar's sortie: the accepted v1 `state.sortie` on every change, and the simulator detail."""
        s = self.sortie
        self.builder.sortie_id = s.sortie_id
        if s.state != self._sortie_published:
            self._sortie_published = s.state
            self._send(self.builder.build("state.sortie", s.contract_state()))
        if self.hw.source == "simulated":
            self._send(self.builder.build("sim.sortie", s.report()), droppable=droppable)

    def publish_mission(self, droppable: bool = False) -> None:
        """Changes are sent reliably; the once-a-second repeat may be dropped under load."""
        if self.hw.source != "simulated":
            return  # sim.mission is a simulator extension (O-15); never sent by a physical robot
        if self.mission:
            self.mission.track(self.hw.read_distance())
        self._send(self.builder.build("sim.mission", {
            "sim_time_s": round(self.now, 6),
            "mission": self.mission.as_dict() if self.mission else None}), droppable=droppable)

    def publish_motion(self) -> None:
        """Pose (v1 contract) preceded by the simulator status that v1 cannot carry."""
        pose = self.hw.read_pose()
        linear, angular = self.hw.read_velocity()
        goal, remaining = self.goal, None
        if goal:
            remaining = round(math.hypot(goal[0] - pose.x_m, goal[1] - pose.y_m), 4)
        if self.hw.source == "simulated":
            self._send(self.builder.build("sim.status", {
                "sim_time_s": round(self.now, 6),
                "movement": self.movement,
                "target_speed_mps": self.speed,
                "distance_m": round(self.hw.read_distance(), 4),
                "target": {"x_m": goal[0], "y_m": goal[1]} if goal else None,
                "remaining_m": remaining,
                "active_command_id": self.active["command_id"] if self.active else None,
                "overrides": self.hw.overrides.model_dump(exclude_none=True),
            }), droppable=True)
        self._send(self.builder.build("telemetry.pose", {
            "pose": {"x_m": round(pose.x_m, 5), "y_m": round(pose.y_m, 5),
                     "yaw_rad": round(pose.yaw_rad, 6)},
            "linear_mps": round(linear, 5), "angular_radps": round(angular, 5),
            # The simulator knows the true pose, so confidence is 1 by definition.
            "localization_confidence": 1.0, "map_version": None,
        }, frame=self.config.frame), droppable=True)


def finite(value) -> bool:
    """True if every number inside `value`, however deeply nested, is finite."""
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, dict):
        return all(finite(v) for v in value.values())
    if isinstance(value, list):
        return all(finite(v) for v in value)
    return True