"""Jaafar's sortie manager (ATH-401): one deploy, explore, recover cycle of the docked scout.

Implements ARCHITECTURE section 4.1 for the simulator. Jaafar owns the sortie state; Sfaroot owns its
own robot state (section 4.2) and can always refuse. Jaafar never moves Sfaroot and never sets its
position. It has only what the real mother rover would have:

- dock contacts it drives: `WAKE` (a pulse that closes Sfaroot's power rail) and the bay lock;
- dock contacts it reads: power good (Sfaroot holding its rail, `PWR_HOLD`), boot complete
  (`BOOT_OK`, proposed, hardware TBD) and `HALT_OK`;
- its bay sensor (Sfaroot in place and aligned);
- MQTT messages to and from Sfaroot, through the broker.

MQTT cannot wake a robot whose power rail is open, so waking is always the `WAKE` contact (section 5).
In the simulator ATHAR Core plays the wires between the two processes (simulation/dock.py).

Timeouts are simulation starting points from ARCHITECTURE 4.1, not measured hardware figures. Waiting
for an MQTT acknowledgement or connection uses the wall clock, because those are real network events;
everything else uses simulated time.
"""
import math
import time
import uuid
from dataclasses import dataclass, field

ACK_TIMEOUT_S = 3.0  # wall clock, as for every command (Core uses the same value)
LINK_SILENCE_S = 3.0  # wall clock: Sfaroot sends a heartbeat every second while it is on
STAGE_LIMIT = 40

ACTIONS = ("prepare", "clear_plan", "wake", "deploy", "recall", "shutdown", "acknowledge")
FAULTS = ("SORTIE_ABORTED", "MECH_FAULT", "R02_UNRECOVERED", "SYNC_INCOMPLETE", "POWER_FAULT")
# Jaafar keeps its own position while the scout is out: the bay is the rendezvous point (D-39).
FREE_TO_DRIVE = ("DOCKED_OFF", "SORTIE_ABORTED")


class SortieError(ValueError):
    """An operator request that the sortie cannot accept now; the message says why."""


@dataclass
class DockInputs:
    """Jaafar's own sensors and dock contacts, as read each tick."""

    power_good: bool = False  # Sfaroot holds its power rail (PWR_HOLD)
    boot_ok: bool = False     # Sfaroot's controller finished its self check (BOOT_OK, proposed)
    halt_ok: bool = False     # Sfaroot finished halting (HALT_OK)
    in_bay: bool = True       # bay sensor: Sfaroot in place and aligned


@dataclass
class ScoutView:
    """What Jaafar knows about Sfaroot from its messages on the network."""

    robot_state: str | None = None
    session_id: str | None = None
    heard_at: float | None = None  # wall clock
    online: bool = False


@dataclass
class Pending:
    name: str
    command_id: str
    sent_at: float  # wall clock
    status: str = "sent"


@dataclass
class SortieManager:
    """The sortie state machine. `send(name, params)` publishes a command to Sfaroot and returns its
    command ID, or raises SortieError; `assign(waypoints)` sends a waypoint mission through the normal
    Jaafar assignment and returns its plan ID; `event(code, severity, detail)` publishes an event;
    `changed()` publishes the reports."""

    setup: object  # simulation.config.SortieSetup, duck-typed so robotics does not import simulation
    send: object
    assign: object
    event: object
    changed: object
    profile: str = "operational_rescue"
    state: str = "DOCKED_OFF"
    previous: str | None = None
    stage: str = "docked_off"
    reason: str = "sortie closed; Sfaroot docked and powered off"
    attempt: int = 0
    sortie_id: str | None = None
    lock: bool = True
    inputs: DockInputs = field(default_factory=DockInputs)
    scout: ScoutView = field(default_factory=ScoutView)
    prepared: list = field(default_factory=list)
    auto_deploy: bool = False
    plan_id: str | None = None
    plan_version: int = 0
    mission_state: str | None = None
    bay: tuple[float, float, float] = (0.0, 0.0, 0.0)
    exit: tuple[float, float] | None = None
    stages: list = field(default_factory=list)
    now: float = 0.0
    since: float = 0.0          # simulated time the current state began
    stage_since: float = 0.0
    wall_since: float = 0.0     # wall clock the current stage began
    wake_until: float | None = None
    session_at_wake: str | None = None
    pending: Pending | None = None
    jaafar_moving: bool = False
    inside: object = None       # inside(x, y) -> bool: the operating area
    scout_fits: object = None   # scout_fits(x, y, stand) -> bool: Sfaroot can stand there / its body fits (Jaafar's map)
    sync: dict | None = None    # final sync progress, set by Jaafar's sync receiver (ATH-303)
    # LOCAL autonomy (ATH-502): why Sfaroot was deployed and where both robots meet (versioned)
    decision: str | None = None
    rendezvous: dict | None = None
    free_while_cooperating: bool = True   # Jaafar may drive while the scout works (D-39 superseded, owner 2026-12-18)
    wait_for_jaafar: bool = False         # recover only once Jaafar has stopped at the rendezvous
    jaafar_ready: bool = False
    scout_exploration: str | None = None  # how Sfaroot's own exploration ended, from its mission report
    _wake_latched: bool = False

    # ---- what other parts read ---------------------------------------------
    def io(self) -> dict:
        """Dock contacts Jaafar drives."""
        # The simulator exchanges dock contacts between step batches. A pulse that began and ended
        # inside one batch (a wake Jaafar decides itself, mid-batch) is latched until one exchange
        # has carried it, as an edge-triggered wake input would catch it.
        wake = (self.wake_until is not None and self.now < self.wake_until) or self._wake_latched
        self._wake_latched = False
        return {"wake": wake, "lock": self.lock, "cut": self.cut_power}

    @property
    def holds_position(self) -> bool:
        # Owner ruling (2026-12-18, D-39 not accepted): Jaafar is stationary for deployment and from the
        # recall to the end of docking, not for the whole sortie. While Sfaroot explores it is free.
        if self.free_while_cooperating and self.state == "COOPERATING":
            return False
        return self.state not in FREE_TO_DRIVE

    @property
    def link(self) -> str:
        if not self.inputs.power_good:
            return "off"
        if self.scout.online and self.scout.heard_at and time.monotonic() - self.scout.heard_at < LINK_SILENCE_S:
            return "connected"
        return "lost" if self.scout.session_id and self.scout.session_id != self.session_at_wake else "waiting"

    def report(self) -> dict:
        return {
            "sim_time_s": round(self.now, 6), "profile": self.profile, "sortie_id": self.sortie_id,
            "state": self.state, "stage": self.stage, "reason": self.reason[:300], "attempt": self.attempt,
            "scout": {"power_good": self.inputs.power_good, "halt_ok": self.inputs.halt_ok,
                      "link": self.link, "robot_state": self.scout.robot_state,
                      "session_id": self.scout.session_id},
            "lock": "engaged" if self.lock else "released", "in_bay": self.inputs.in_bay,
            "bay": {"x_m": round(self.bay[0], 4), "y_m": round(self.bay[1], 4), "yaw_rad": round(self.bay[2], 5)},
            "exit": {"x_m": round(self.exit[0], 4), "y_m": round(self.exit[1], 4)} if self.exit else None,
            "prepared": self.prepared, "plan_id": self.plan_id, "auto_deploy": self.auto_deploy,
            "stages": self.stages[-STAGE_LIMIT:], "blocked": self.blocked(), "sync": self.sync,
            "rendezvous": self.rendezvous, "decision": self.decision,
        }

    def contract_state(self) -> dict:
        """The accepted v1 `state.sortie` payload."""
        return {"state": self.state, "previous": self.previous, "reason": self.reason[:300] or "-",
                "attempt": max(1, self.attempt), "plan_version": self.plan_version}

    # ---- operator requests (through ATHAR Core, executed by Jaafar) -----------
    def blocked(self) -> dict:
        """For each operator action, why it cannot be done now, or None if it can."""
        s, faults = self.state, self.state in FAULTS
        scout_ready = self.scout.robot_state == "READY" and self.link == "connected"
        why = {
            "prepare": None if s in ("DOCKED_OFF", "WAKING", "PREPARING") else
                       "a mission can be prepared only before deployment; assign one through Jaafar instead",
            "clear_plan": None if self.prepared else "no mission is prepared",
            "wake": None if s == "DOCKED_OFF" else
                    ("a wake-up is already in progress" if s == "WAKING" else f"Sfaroot is already awake ({s})"),
            "deploy": None,
            "recall": ("Jaafar must be stationary: Sfaroot returns to Jaafar's bay where it stands (interlock I-2)"
                       if self.jaafar_moving and not self.inputs.in_bay else None)
                      if (s == "COOPERATING" or s in ("MECH_FAULT", "R02_UNRECOVERED")) and not self.inputs.in_bay
                      else "Sfaroot is not out of the bay",
            "shutdown": None if s in ("SYNC_INCOMPLETE", "POWER_FAULT", "SORTIE_ABORTED") and self.inputs.in_bay
                        and self.link == "connected" else
                        "only after a failed save or halt, with Sfaroot in the bay and connected",
            "acknowledge": None if faults else "there is no fault to acknowledge",
        }
        if s != "PREPARING":
            why["deploy"] = "wake Sfaroot first" if s in ("DOCKED_OFF", "WAKING") else f"not possible in {s}"
        elif not scout_ready:
            why["deploy"] = "Sfaroot has not reported READY over MQTT yet"
        elif self.jaafar_moving:
            why["deploy"] = "Jaafar must be stationary (interlock I-2)"
        elif not self.inputs.in_bay or not self.lock:
            why["deploy"] = "the bay does not confirm Sfaroot locked in place"
        elif self.inside and not self.inside(*self._behind(self.setup.deploy_distance_m)):
            why["deploy"] = "the rear hatch exit point is outside the operating area; move Jaafar first"
        if faults and self.inputs.power_good and not self.inputs.in_bay:
            why["acknowledge"] = "Sfaroot is powered and outside the bay; recall it first"
        if self.pending and why["recall"] is None:
            why["recall"] = f"waiting for Sfaroot to answer {self.pending.name}"
        return why

    def request(self, action: str, params: dict | None = None) -> None:
        params = params or {}
        if action not in ACTIONS:
            raise SortieError(f"unknown sortie action {action}")
        if reason := self.blocked()[action]:
            raise SortieError(reason)
        if action == "prepare":
            self.prepared = list(params.get("waypoints") or [])
            if not self.prepared:
                raise SortieError("a prepared mission needs at least one waypoint")
            self.auto_deploy = bool(params.get("auto_deploy", False))
            self.event("SCOUT_MISSION_PREPARED", "info",
                       f"{len(self.prepared)} waypoints kept on Jaafar until Sfaroot is deployed")
        elif action == "clear_plan":
            self.prepared, self.auto_deploy = [], False
        elif action == "wake":
            self._wake(params.get("trigger") or "operator request")
        elif action == "deploy":
            self._deploy()
        elif action == "recall":
            self._recall("operator recall")
        elif action == "shutdown":
            self._shutdown("retry after a failed save or halt")
        elif action == "acknowledge":
            self._acknowledge()
        self.changed()

    # ---- inputs ---------------------------------------------------------------
    def observe(self, kind: str, payload: dict, session_id: str) -> None:
        """A valid message from Sfaroot heard on the network."""
        now_wall = time.monotonic()
        if kind == "sim.presence":
            if not payload["online"]:
                self.scout.online = False
            return
        self.scout.session_id, self.scout.heard_at, self.scout.online = session_id, now_wall, True
        if kind == "state.robot":
            self.scout.robot_state = payload["state"]
        elif kind == "heartbeat":
            self.scout.robot_state = payload.get("lifecycle_state", self.scout.robot_state)
        elif kind in ("command.ack", "sim.command.ack") and self.pending \
                and payload["command_id"] == self.pending.command_id:
            self._acked(payload)
        elif kind == "sim.mission" and payload["mission"] and payload["mission"]["plan_id"] == self.plan_id:
            for w in payload["mission"]["waypoints"]:
                if w.get("explore") is not None and w.get("status") == "reached" and w.get("reason"):
                    self.scout_exploration = w["reason"]  # Sfaroot's own account, not a waypoint arrival
            self._mission(payload["mission"]["state"])

    def tick(self, now: float, inputs: DockInputs, bay: tuple[float, float, float], moving: bool) -> None:
        """Called by Jaafar's control loop every simulated tick."""
        self.now, self.inputs, self.bay, self.jaafar_moving = now, inputs, bay, moving
        before = (self.state, self.stage)
        if self.wake_until is not None and now >= self.wake_until:
            self.wake_until = None  # the pulse is over
        if self.cut_power and not inputs.power_good:
            self.cut_power = False  # the operator's power cut has taken effect
        getattr(self, f"_in_{self.state.lower()}", lambda: None)()
        if self.pending and self.pending.status == "sent" and time.monotonic() - self.pending.sent_at > ACK_TIMEOUT_S:
            self._unanswered()
        if (self.state, self.stage) != before:
            self.changed()

    # ---- states -----------------------------------------------------------------
    def _in_waking(self) -> None:
        i = self.inputs
        if self.stage == "wake_pulse" and i.power_good:
            self._stage("booting", "power good: Sfaroot holds its power rail (PWR_HOLD)")
            self.event("SCOUT_BOOT_STARTED", "info", "Sfaroot's controller is starting")
        if self.stage == "booting" and i.boot_ok:
            self._stage("connecting", "boot complete (BOOT_OK); waiting for Sfaroot on the broker")
            self.event("SCOUT_BOOT_COMPLETED", "info", "Sfaroot finished its self check")
        if self.stage == "connecting" and self.link == "connected" and self.scout.session_id != self.session_at_wake:
            self.event("SCOUT_MQTT_CONNECTED", "info", f"Sfaroot connected with session {self.scout.session_id[:8]}")
            if self.scout.robot_state == "READY":
                self.event("SCOUT_READY", "info", "Sfaroot reports READY; motors stay locked in the bay")
                self._enter("PREPARING", "ready", "Sfaroot is ready in the bay")
                if self.auto_deploy:
                    self._try_auto_deploy()
                return
        if self.stage == "connecting" and time.monotonic() - self.wall_since > self.setup.connect_timeout_s:
            self._fail("SORTIE_ABORTED", f"Sfaroot booted but did not connect to the broker within "
                                         f"{self.setup.connect_timeout_s:g} s; it stays locked in the bay")
        elif self.stage in ("wake_pulse", "booting") and self.now - self.stage_since > self.setup.wake_timeout_s:
            if self.stage == "wake_pulse" and self.attempt <= self.setup.wake_retries:
                self.event("WAKE_RETRY", "warning", f"no power good after the wake pulse; retry {self.attempt}")
                self._pulse()
            else:
                what = "no power good after the wake pulse" if self.stage == "wake_pulse" else "Sfaroot did not finish booting"
                self._fail("SORTIE_ABORTED", f"{what} (attempt {self.attempt}); Sfaroot stays locked in the bay")

    def _in_preparing(self) -> None:
        if self.auto_deploy:
            self._try_auto_deploy()
        elif self.now - self.since > self.setup.prepare_timeout_s:
            self.event("SCOUT_NOT_DEPLOYED", "warning", f"not deployed within {self.setup.prepare_timeout_s:g} s")
            self._shutdown(f"not deployed within {self.setup.prepare_timeout_s:g} s")

    def _in_deploying(self) -> None:
        if self.now - self.since > self.setup.deploy_timeout_s:
            self._fail("MECH_FAULT", f"Sfaroot did not clear the bay within {self.setup.deploy_timeout_s:g} s")

    def _in_rendezvous(self) -> None:
        if self.scout.robot_state == "DOCKING":
            self._enter("RECOVERING", "docking", "Sfaroot is entering the bay")
        elif self.now - self.since > self.setup.recover_timeout_s * 2.5:  # 300 s at the default
            self._fail("R02_UNRECOVERED", "Sfaroot did not reach the docking approach in time")

    def _in_recovering(self) -> None:
        done = self.pending is None or self.pending.status == "completed"
        if done and self.inputs.in_bay:
            self.lock, self.pending = True, None
            self._enter("SECURED", "docked", "bay sensor confirms Sfaroot in place; lock engaged")
            self.event("SCOUT_DOCKED", "info", "docking confirmed by Jaafar's bay sensor; lock engaged")
        elif self.now - self.since > self.setup.recover_timeout_s:
            self._fail("MECH_FAULT", "docking not confirmed by the bay sensor; Sfaroot stays stopped, "
                                     "not shut down")

    def _in_secured(self) -> None:
        if self.scout.robot_state == "SECURED":
            self._shutdown("sortie complete")
        elif self.now - self.since > self.setup.secure_timeout_s:
            self._fail("MECH_FAULT", "Sfaroot did not confirm its motors disabled under the lock")

    def _in_syncing(self) -> None:
        if self.now - self.since > self.setup.sync_timeout_s:
            s = self.sync or {}
            progress = (f"{s['required_verified']} of {s['required_total']} files verified"
                        if s.get("manifest_id") else "no manifest received")
            self._fail("SYNC_INCOMPLETE", f"sync not finished in {self.setup.sync_timeout_s:g} s ({progress}); "
                                          "data stays on Sfaroot")

    def _in_powering_down(self) -> None:
        if self.inputs.halt_ok and self.stage != "shutting_down":
            self._stage("shutting_down", "HALT_OK raised: Sfaroot is releasing its power rail")
        if not self.inputs.power_good and (self.inputs.halt_ok or self._halt_seen):
            self.event("SCOUT_SHUTDOWN_COMPLETED", "info", "HALT_OK received and Sfaroot released its power rail")
            self._close("sortie closed; Sfaroot docked and powered off")
        elif self.now - self.since > self.setup.halt_timeout_s:
            self._fail("POWER_FAULT", "no HALT_OK from Sfaroot; power is not cut blindly (I-7)")
        self._halt_seen = self._halt_seen or self.inputs.halt_ok

    _halt_seen = False

    # ---- transitions --------------------------------------------------------------
    def _wake(self, trigger: str) -> None:
        self.sortie_id = str(uuid.uuid4())
        self.sync = None
        self.attempt, self.plan_id, self.plan_version, self.mission_state = 0, None, 0, None
        self.scout_exploration = None
        self.stages = []
        self.session_at_wake = self.scout.session_id
        self.scout.robot_state = None
        self._enter("WAKING", "wake_pulse", f"wake requested: {trigger}")
        self._pulse()

    def _pulse(self) -> None:
        self.attempt += 1
        self.wake_until = self.now + self.setup.wake_pulse_s
        self._wake_latched = True
        self.stage_since = self.now
        self.event("WAKE_SIGNAL_SENT", "info",
                   f"simulated WAKE pulse of {self.setup.wake_pulse_s:g} s on the dock contact (attempt {self.attempt})")

    def _try_auto_deploy(self) -> None:
        if self.blocked()["deploy"] is None:
            self._deploy()

    def _deploy(self) -> None:
        self.exit = self._behind(self.setup.deploy_distance_m)
        rendezvous = {"x_m": self.bay[0], "y_m": self.bay[1], "yaw_rad": self.bay[2]}
        self.lock = False
        self._enter("DEPLOYING", "deploying", "lock released; Sfaroot leaves through the rear hatch")
        self._command("SCOUT_DEPLOY", {"sortie_id": self.sortie_id, "rendezvous": rendezvous,
                                       "exit": {"x_m": self.exit[0], "y_m": self.exit[1]}})

    def _recall(self, why: str) -> None:
        approach = self._behind(self._approach_distance())
        bay = {"x_m": self.bay[0], "y_m": self.bay[1], "yaw_rad": self.bay[2]}
        self._enter("RENDEZVOUS", "return_requested", f"{why}; return to Jaafar's bay")
        self.event("SCOUT_RECALLED", "info", f"{why}: Sfaroot returns to Jaafar's current bay")
        self._command("SCOUT_RETURN", {"sortie_id": self.sortie_id, "bay": bay,
                                       "approach": {"x_m": approach[0], "y_m": approach[1]}})

    def _not_recoverable(self) -> str | None:
        """Why Sfaroot is not in a safely recoverable state for an orderly shutdown, or None (D-42):
        it must be in the bay, confirmed by the bay sensor, with the lock engaged."""
        if not self.inputs.in_bay:
            return "the bay sensor does not confirm Sfaroot in place"
        if not self.lock:
            return "the bay lock is not engaged"
        return None

    def _shutdown(self, why: str) -> None:
        if unsafe := self._not_recoverable():
            # Never shut down a scout that is not safely recoverable; keep the event and the reason.
            self.event("SCOUT_SHUTDOWN_REFUSED", "warning", f"{why}: not shut down, {unsafe}")
            if self.state not in FAULTS:
                self._fail("MECH_FAULT", f"{why}; Sfaroot is not in a safely recoverable state ({unsafe}), "
                                         f"so it was not shut down")
            return
        self.sync = {"manifest_id": None, "phase": "waiting", "required_total": 0, "required_verified": 0,
                     "failed": 0, "mismatches": 0}
        self._enter("SYNCING", "saving", f"{why}: Sfaroot saves its sortie data, Jaafar verifies it, then Sfaroot halts")
        self._command("SCOUT_SHUTDOWN", {"sortie_id": self.sortie_id, "reason": why})

    def _acknowledge(self) -> None:
        if self.inputs.power_good:
            # Explicit operator override (I-7): Sfaroot is in the bay but did not halt.
            self.event("SCOUT_POWER_CUT", "warning", "operator acknowledged the fault; power cut without HALT_OK")
            self.cut_power = True
        self.event("SORTIE_FAULT_ACKNOWLEDGED", "warning", f"{self.state} acknowledged by the operator")
        self._close(f"sortie closed after {self.state}, acknowledged by the operator")

    cut_power = False

    def _command(self, name: str, params: dict) -> None:
        try:
            command_id = self.send(name, params)
        except SortieError as error:
            why = f"{name} could not be sent: {error}"
            if name == "SCOUT_DEPLOY":
                self.lock = self.inputs.in_bay
                self._fail("SORTIE_ABORTED", why)
            elif name == "SCOUT_RETURN":  # e.g. a recall while the link is down: nothing changes
                self._enter("COOPERATING" if self.previous == "COOPERATING" else self.previous or "COOPERATING",
                            "exploring", why)
                self.event("SCOUT_RECALL_FAILED", "warning", why)
            else:
                self._fail("SYNC_INCOMPLETE", why + "; data stays on Sfaroot")
            return
        self.pending = Pending(name, command_id, time.monotonic())

    def _acked(self, ack: dict) -> None:
        pending, status = self.pending, ack["status"]
        detail = ack.get("detail") or ack.get("reason") or ""
        pending.status = status
        if status in ("accepted", "executing"):
            if pending.name == "SCOUT_RETURN" and self.stage == "return_requested":
                self._stage("returning", "Sfaroot accepted the recall and is returning")
            return
        self.pending = None if status != "completed" or pending.name != "SCOUT_RETURN" else pending
        if pending.name == "SCOUT_DEPLOY":
            if status == "completed" and not self.inputs.in_bay:
                self._enter("COOPERATING", "exploring", "Sfaroot is clear of the bay")
                self.event("SCOUT_DEPLOYED", "info", "Sfaroot left the bay and is free to explore")
                if self.prepared:
                    self._send_plan()
            elif status == "completed":
                self._fail("MECH_FAULT", "Sfaroot reports out, but the bay sensor still sees it")
            elif status == "rejected":
                self.lock = self.inputs.in_bay
                self._fail("SORTIE_ABORTED", f"Sfaroot refused deployment: {detail}")
            else:
                self._fail("MECH_FAULT", f"deployment interrupted ({status}: {detail}); Sfaroot may be part way out")
        elif pending.name == "SCOUT_RETURN":
            if status in ("rejected", "cancelled", "failed"):
                self.pending = None
                back = "COOPERATING" if self.state in ("RENDEZVOUS", "RECOVERING") else self.state
                self._enter(back, "exploring" if back == "COOPERATING" else self.stage,
                            f"return {status}: {detail}; Sfaroot holds where it is")
                self.event("SCOUT_RETURN_FAILED", "warning", f"Sfaroot's return {status}: {detail}")
        elif pending.name == "SCOUT_SHUTDOWN":
            if status == "completed":
                self._halt_seen = False
                self._enter("POWERING_DOWN", "shutting_down", "data verified on Jaafar; Sfaroot is halting")
                self.event("SCOUT_DATA_SAVED", "info", detail or "Sfaroot saved its sortie record")
            else:
                self._fail("SYNC_INCOMPLETE", f"Sfaroot did not save its data ({detail}); it stays powered "
                                              "in the bay and keeps its data")

    def _unanswered(self) -> None:
        pending, self.pending = self.pending, None
        why = f"no answer from Sfaroot to {pending.name} within {ACK_TIMEOUT_S:g} s"
        if pending.name == "SCOUT_RETURN":
            self._enter("COOPERATING", "exploring", f"recall not acknowledged: {why}")
            self.event("SCOUT_RECALL_FAILED", "warning", f"{why}; recall again when the link is back")
        elif pending.name == "SCOUT_DEPLOY":
            self.lock = self.inputs.in_bay
            self._fail("SORTIE_ABORTED", why)
        else:
            self._fail("SYNC_INCOMPLETE", f"{why}; the shutdown was interrupted, data stays on Sfaroot")

    def _mission(self, state: str) -> None:
        if state == self.mission_state:
            return
        self.mission_state = state
        if state == "COMPLETED" and self.state == "COOPERATING" and self.wait_for_jaafar and not self.jaafar_ready:
            self.event("SCOUT_AT_RENDEZVOUS", "info", "Sfaroot finished its region and waits at the rendezvous for Jaafar")
            self.changed()
        elif state == "COMPLETED" and self.state == "COOPERATING" and self.setup.return_when_done:
            if self.jaafar_moving:
                self._recall_due = "mission completed"
                self.event("SCOUT_RECALL_WAITING", "info", "Sfaroot finished; the return starts once Jaafar is stationary")
            else:
                self._recall("mission completed")
            self.changed()

    _recall_due: str | None = None

    def _in_cooperating(self) -> None:
        if self._recall_due and not self.jaafar_moving:
            why, self._recall_due = self._recall_due, None
            self._recall(why)

    def _send_plan(self) -> None:
        try:
            self.plan_id = self.assign(self.prepared)
        except SortieError as error:
            self.event("SCOUT_MISSION_NOT_SENT", "warning", str(error))
            return
        self.plan_version += 1
        self.event("SCOUT_MISSION_SENT", "info", f"prepared mission of {len(self.prepared)} waypoints sent to Sfaroot")
        self.prepared, self.auto_deploy = [], False

    def _fail(self, state: str, reason: str) -> None:
        self.pending = None
        self._enter(state, "fault", reason)
        self.event(f"SORTIE_{state}" if not state.startswith("SORTIE") else state, "critical"
                   if state in ("MECH_FAULT", "POWER_FAULT") else "warning", reason)

    def _close(self, reason: str) -> None:
        self.lock, self.pending, self.exit = True, None, None
        self.wait_for_jaafar = self.jaafar_ready = False
        self.free_while_cooperating, self._recall_due = True, None
        self._enter("DOCKED_OFF", "docked_off", reason)
        self.sortie_id = None

    def _enter(self, state: str, stage: str, reason: str) -> None:
        if state != self.state:
            self.previous, self.state, self.since = self.state, state, self.now
        self.reason = reason
        self._stage(stage, reason)

    def _stage(self, stage: str, detail: str) -> None:
        self.stage, self.stage_since, self.wall_since = stage, self.now, time.monotonic()
        self.stages.append({"stage": stage, "sim_time_s": round(self.now, 3), "detail": detail[:200]})
        del self.stages[:-STAGE_LIMIT]

    APPROACH_MIN_M = 0.5   # Jaafar's footprint (0.30 m) + Sfaroot's (0.12 m) + a little room
    APPROACH_STEP_M = 0.05

    def _approach_distance(self) -> float:
        """How far behind the bay Sfaroot lines up for docking. The configured distance if its body
        fits there and on the straight leg to the hatch, on Jaafar's own map; else the farthest
        shorter distance that does. Jaafar is never exactly where it deployed Sfaroot, and in a
        narrow place a few centimetres move the fixed point into a wall (defect 2026-12-19)."""
        default = self.setup.approach_distance_m
        if not self.scout_fits:
            return default
        def leg_clear(d: float) -> bool:
            steps = int(round((d - self.APPROACH_MIN_M) / self.APPROACH_STEP_M))
            return (self.scout_fits(*self._behind(d), True)   # where it lines up: as its planner sees it
                    and all(self.scout_fits(*self._behind(d - k * self.APPROACH_STEP_M), False)  # the leg in
                            for k in range(steps + 1)))
        for k in range(int(round((default - self.APPROACH_MIN_M) / self.APPROACH_STEP_M)) + 1):
            d = round(default - k * self.APPROACH_STEP_M, 3)  # no accumulated rounding error
            if leg_clear(d):
                if d < default - 1e-9:
                    self.event("SCOUT_APPROACH_SHORTENED", "info",
                               f"docking approach {d:.2f} m behind the bay instead of {default:.2f} m: Sfaroot's body "
                               f"does not fit farther back on Jaafar's map")
                return d
        self.event("SCOUT_APPROACH_UNCLEAR", "warning",
                   "no docking approach behind the bay where Sfaroot's body fits on Jaafar's map; using the configured one")
        return default

    def _behind(self, distance: float) -> tuple[float, float]:
        """A point straight behind Jaafar's bay, on its rear hatch axis."""
        x, y, yaw = self.bay
        return x - distance * math.cos(yaw), y - distance * math.sin(yaw)
