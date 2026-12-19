"""Sfaroot's scout role (ATH-401): its own side of a sortie, ARCHITECTURE section 4.2.

`OFF` → `BOOTING` → `SELF_CHECK` → `READY` → `DEPLOYING` → `EXPLORING` → `RETURNING` → `DOCKING` →
`SECURED` → `SYNCING` → `HALTING` → `OFF`

Sfaroot decides for itself: it accepts the three sortie commands only from Jaafar, only in the right
state, and it never declares itself docked; Jaafar's bay sensor does that. While the lock is engaged
its motors stay disabled (interlock I-4). It reports `HALT_OK` only after its sortie record is saved
and Jaafar has verified every required file of the sync (ATH-303, communication/sync.py), then
releases its own power rail. Its files are never deleted.

The motions are simulator motions in free space: straight out of the rear hatch, a straight-line
return to the docking approach, a turn, and straight in. They are not obstacle-aware routes.
"""
import json
import math
import time
import uuid

from robotics.hardware import wrap_angle
from robotics.motion import ARRIVAL_TOLERANCE_M, go_to

SCOUT_COMMANDS = ("SCOUT_DEPLOY", "SCOUT_RETURN", "SCOUT_SHUTDOWN")
ALIGNED_RAD = math.radians(2)
IN_BAY_M = ARRIVAL_TOLERANCE_M  # where the scout stops; the bay sensor tolerance is wider
TRACK_PERIOD_S = 1.0  # simulated seconds between track samples
MANIFEST_RESEND_S = 3.0  # wall clock: no sync.status for this long, send the manifest again


class ScoutRole:
    def __init__(self, agent, setup, store, files=None):
        self.agent, self.setup, self.store, self.files = agent, setup, store, files
        self.sync: dict | None = None  # the manifest being synchronised with Jaafar
        self._sampled_at: float | None = None
        self._manifested: str | None = None  # the sortie whose files are closed
        self.lock = True  # dock contact: Jaafar's lock holds the scout
        self.phase: str | None = None  # deploying, returning, aligning, docking
        self.command: tuple[str, str, str] | None = None  # (kind, command_id, name) being executed
        self.rendezvous: tuple[float, float, float] | None = None
        self.exit: tuple[float, float] | None = None
        self.approach: tuple[float, float] | None = None
        self.bay: tuple[float, float, float] | None = None
        self.halt_ok = False
        self.halted = False  # the rail is released; the process powers the robot off
        self.halt_blocked = False  # simulated: HALT_OK never raised (SortieFaults.halt_missing)
        self.deployed_at: float | None = None

    # ---- dock contacts --------------------------------------------------------
    def io(self) -> dict:
        a = self.agent
        return {"pwr_hold": True, "boot_ok": a.self_checked, "halt_ok": self.halt_ok}

    def set_lock(self, engaged: bool) -> None:
        if engaged == self.lock:
            return
        self.lock = engaged
        a = self.agent
        a.hw.set_motors_enabled(a.motors_allowed)
        if engaged and a.state == "DOCKING":
            a._set_state("SECURED", "lock engaged; motors disabled (I-4)")

    # ---- commands ---------------------------------------------------------------
    def refusal(self, sender: str, name: str) -> tuple[str | None, str]:
        state = self.agent.state
        if sender != "R01":
            return "unauthorized", f"only Jaafar may send {name}"
        if self.phase or (self.command and name != "SCOUT_SHUTDOWN"):
            return "unsafe_state", f"{self.command[2] if self.command else 'a scout motion'} is in progress"
        if name == "SCOUT_DEPLOY" and state != "READY":
            return "unsafe_state", f"deployment needs READY in the bay, Sfaroot is {state}"
        if name == "SCOUT_RETURN" and state not in ("EXPLORING", "DEPLOYING", "RETURNING", "DOCKING"):
            return "unsafe_state", f"Sfaroot is {state}, not out of the bay"
        if name == "SCOUT_SHUTDOWN":
            if state not in ("SECURED", "READY", "SYNCING"):
                return "unsafe_state", f"shutdown needs Sfaroot secured in the bay, it is {state}"
            if self.agent.hw.read_velocity() != (0.0, 0.0):
                return "unsafe_state", "Sfaroot is moving"
        return None, ""

    def execute(self, kind: str, command_id: str, name: str, params: dict) -> None:
        a = self.agent
        self.command = (kind, command_id, name)
        a._ack(kind, command_id, "accepted")
        if name == "SCOUT_DEPLOY":
            r = params["rendezvous"]
            self.rendezvous = (r["x_m"], r["y_m"], r["yaw_rad"])
            self.exit = (params["exit"]["x_m"], params["exit"]["y_m"])
            a.builder.sortie_id = params["sortie_id"]
            self.phase = "deploying"
            a._set_state("DEPLOYING", "leaving the bay through the rear hatch")
            a._ack(kind, command_id, "executing")
        elif name == "SCOUT_RETURN":
            b = params["bay"]
            self.bay = (b["x_m"], b["y_m"], b["yaw_rad"])
            self.approach = (params["approach"]["x_m"], params["approach"]["y_m"])
            a.recalled("recalled by Jaafar")
            self.phase = "returning"
            a._set_state("RETURNING", "recalled by Jaafar")
            a._ack(kind, command_id, "executing")
        else:
            self._shutdown(kind, command_id, params)
        a.publish_motion()

    def _shutdown(self, kind: str, command_id: str, params: dict) -> None:
        a = self.agent
        if self.sync:  # a repeated SCOUT_SHUTDOWN while a sync runs: the new command takes it over
            self.sync["command"] = (kind, command_id)
            a._ack(kind, command_id, "executing")
            self._send_manifest()
            return
        a._set_state("SYNCING", f"saving the sortie record: {params['reason']}")
        record = {
            "sortie_id": params["sortie_id"], "robot_id": a.robot_id, "session_id": a.builder.session_id,
            "deployed_at_sim_s": self.deployed_at, "saved_at_sim_s": round(a.now, 3),
            "reason": params["reason"], "distance_m": round(a.hw.read_distance(), 4),
            "battery_pct": round(a.hw.read_battery().soc_pct, 3),
            "mission": a.mission.as_dict() if a.mission else None, "source": a.hw.source,
        }
        try:
            path = self.store.save(record)
        except OSError as error:
            self.command = None
            a._set_state("SECURED" if self.lock else "READY", f"sortie record not saved: {error}")
            a._ack(kind, command_id, "failed", "execution_error", f"sortie record not saved: {error}")
            a.publish_event("SCOUT_DATA_NOT_SAVED", "critical", f"{error}; Sfaroot keeps running and keeps its data")
            return
        self.command = None
        if self.files is None:  # no sync configured: the ATH-401 behaviour
            a._ack(kind, command_id, "completed", None, f"sortie record saved ({path.name})")
            self._halt("sortie record saved")
            return
        self._manifested = params["sortie_id"]
        files = self.files.manifest()
        self.sync = {"manifest_id": str(uuid.uuid4()), "files": files, "command": (kind, command_id),
                     "sent_at": 0.0, "record": path.name}
        a._ack(kind, command_id, "executing", None, f"record saved ({path.name}); {len(files)} files to synchronise")
        a._set_state("SYNCING", f"record saved; synchronising {len(files)} files with Jaafar")
        self._send_manifest()

    def _halt(self, why: str) -> None:
        a = self.agent
        a._set_state("HALTING", f"{why}; halting")
        a.publish_event("SCOUT_HALTING", "info", f"{why}; releasing the power rail after HALT_OK")
        if not self.halt_blocked:
            self.halt_ok = True
            self.halted = True

    # ---- sortie files and final sync (ATH-303) -------------------------------------
    def sample(self, now: float) -> None:
        """Append to the sortie track while Sfaroot is out of the bay."""
        a, sortie_id = self.agent, self.agent.builder.sortie_id
        if not self.files or not sortie_id or a.state not in ("DEPLOYING", "EXPLORING", "RETURNING", "DOCKING"):
            return
        if self._sampled_at is not None and now - self._sampled_at < TRACK_PERIOD_S - 1e-9:
            return
        self._sampled_at = now
        name = f"{sortie_id}.track.csv"
        if self.files.folder is not None and not (self.files.folder / name).exists():
            self.files.append(name, "sim_time_s,x_m,y_m,yaw_rad,state,source")
        p = a.hw.read_pose()
        self.files.append(name, f"{now:.3f},{p.x_m:.4f},{p.y_m:.4f},{p.yaw_rad:.5f},{a.state},{a.hw.source}")

    def log_event(self, message: dict) -> None:
        """Events of the sortie, until its manifest is taken; later ones travel only through the
        durable outbox, so a file never changes after Jaafar was told its size and checksum."""
        sortie_id = self.agent.builder.sortie_id
        if self.files and sortie_id and sortie_id != self._manifested:
            self.files.append(f"{sortie_id}.events.jsonl", json.dumps(message, separators=(",", ":")))

    def _send_manifest(self) -> None:
        a = self.agent
        self.sync["sent_at"] = time.monotonic()
        a._send(a.builder.build("sync.manifest", {"manifest_id": self.sync["manifest_id"], "complete": True,
                                                  "files": self.sync["files"]}))

    def sync_tick(self) -> None:
        if self.sync and time.monotonic() - self.sync["sent_at"] > MANIFEST_RESEND_S:
            self._send_manifest()  # Jaafar ignores a manifest it already has, and answers with its status

    def on_sync(self, kind: str, payload: dict) -> None:
        """Jaafar's `sim.sync.request` or `sync.status` for the current manifest."""
        s, a = self.sync, self.agent
        if not s or payload["manifest_id"] != s["manifest_id"]:
            return
        s["sent_at"] = time.monotonic()
        if kind == "sim.sync.request":
            entries = {f["file_id"]: f for f in s["files"]}
            for file_id in payload["file_ids"]:
                if file_id in entries:
                    for chunk in self.files.chunks(entries[file_id]):
                        a._send(a.builder.build("sim.sync.chunk", {"manifest_id": s["manifest_id"], **chunk}))
            return
        kind_, command_id = s["command"]
        if payload["phase"] == "complete" and payload["required_verified"] == payload["required_total"] == \
                sum(f["required"] for f in s["files"]):
            self.files.mark_persisted([f["file_id"] for f in s["files"]])  # marked, never deleted
            self.sync = None
            a._ack(kind_, command_id, "completed", None,
                   f"{payload['required_verified']} files verified on Jaafar; sortie record {s['record']}")
            self._halt(f"{payload['required_verified']} files verified on Jaafar")
        elif payload["phase"] == "incomplete":
            self.sync = None
            a._ack(kind_, command_id, "failed", "execution_error",
                   f"sync incomplete: {len(payload['failed_file_ids'])} files failed verification; data kept")
            a._set_state("SECURED" if self.lock else "READY", "sync incomplete; data kept on Sfaroot")
            a.publish_event("SCOUT_SYNC_INCOMPLETE", "critical",
                            f"{len(payload['failed_file_ids'])} files not verified on Jaafar; Sfaroot keeps them")

    def cancel(self, why: str) -> None:
        """STOP or link loss: stop the scout motion where it is. Nothing resumes by itself."""
        if not self.phase:
            return
        kind, command_id, name = self.command
        self.phase, self.command = None, None
        self.agent.hw.stop()
        self.agent._ack(kind, command_id, "cancelled", "stopped", why)
        self.agent.publish_motion()

    # ---- motion -----------------------------------------------------------------
    @property
    def target(self) -> tuple[float, float] | None:
        if self.phase == "deploying":
            return self.exit
        if self.phase == "returning":
            return self.approach
        if self.phase in ("aligning", "docking"):
            return self.bay[:2]
        return None

    def drive(self, now: float) -> bool:
        """Set the velocity for a scout motion. False when no scout motion is active."""
        a, s = self.agent, self.setup
        if not self.phase:
            return False
        pose = a.hw.read_pose()
        if self.phase == "deploying" and self.lock:
            a.hw.stop()  # accepted; the drive stays disabled until Jaafar's lock opens (I-4)
        elif self.phase == "deploying":
            out = math.hypot(pose.x_m - self.rendezvous[0], pose.y_m - self.rendezvous[1])
            if out >= s.deploy_distance_m - 0.01:
                a.hw.stop()
                self.phase, self.deployed_at = None, round(now, 3)
                kind, command_id, _ = self.command
                self.command = None
                a._set_state("EXPLORING", "clear of the bay")
                a._ack(kind, command_id, "completed", None, f"clear of the bay, {out:.2f} m out")
            else:
                a.hw.set_velocity(-s.hatch_speed_mps, 0.0)  # reverse straight out of the rear hatch
        elif self.phase == "returning":
            # planned on its own map; the approach point is docking geometry, so the body may stand
            # inside the planning margin there (tight_goal)
            linear, angular, remaining = a._steer(self.approach, a.speed, tight_goal=True)
            if a.nav and a.nav.status == "unreachable" and self._can_dock_from_here(pose):
                # The last few centimetres to the exact approach point are blocked (a wall corner), but
                # Sfaroot is next to it and its body fits the whole straight line to the bay: dock from here.
                a.hw.stop()
                a.publish_event("SCOUT_DOCKING_FROM_HERE", "info",
                                f"approach point ({self.approach[0]:.2f}, {self.approach[1]:.2f}) not reachable exactly; "
                                f"{math.dist((pose.x_m, pose.y_m), self.approach):.2f} m from it with a clear straight line "
                                "to the bay, so Sfaroot lines up from here")
                self.phase = "aligning"
                return True
            if a.nav and a.nav.status == "unreachable":
                # Never stand still in silence: report it at once, with the reason, and hold here.
                a.hw.stop()
                why = f"cannot reach the docking approach ({self.approach[0]:.2f}, {self.approach[1]:.2f}): {a.nav.reason}"
                a.publish_event("SCOUT_RETURN_BLOCKED", "warning", why)
                self.blocked(why)
                a._set_state("EXPLORING", f"return failed: {why}; holding where it is")
                return True
            if remaining <= 0.05:
                a.hw.stop()
                self.phase = "aligning"
            else:
                a.hw.set_velocity(linear, angular)
        elif self.phase == "aligning":
            error = wrap_angle(self.bay[2] - pose.yaw_rad)
            if abs(error) <= ALIGNED_RAD:
                a.hw.stop()
                self.phase = "docking"
                a._set_state("DOCKING", "aligned with the rear hatch; entering the bay")
            else:
                turn = a.config.turn_rate_radps
                a.hw.set_velocity(0.0, max(-turn, min(turn, 2.5 * error)))
        elif self.phase == "docking":
            linear, angular, remaining = go_to(pose, self.bay[:2], s.hatch_speed_mps, a.config.turn_rate_radps)
            if remaining <= IN_BAY_M:
                a.hw.stop()
                self.phase = None
                kind, command_id, _ = self.command
                self.command = None
                # Stopped where Sfaroot believes the bay is; only Jaafar's bay sensor confirms docking.
                a._ack(kind, command_id, "completed", None, f"stopped in the bay, {remaining:.3f} m from its centre")
            else:
                a.hw.set_velocity(linear, angular)
        return True

    DOCK_FROM_HERE_M = 0.3

    def _can_dock_from_here(self, pose) -> bool:
        """Within DOCK_FROM_HERE_M of the approach point, and Sfaroot's body (1 cm to spare) fits every
        5 cm of the straight line from here into the bay, on its own map."""
        a = self.agent
        if math.dist((pose.x_m, pose.y_m), self.approach) > self.DOCK_FROM_HERE_M:
            return False
        bx, by = self.bay[0], self.bay[1]
        length = math.dist((pose.x_m, pose.y_m), (bx, by))
        radius = a.nav.footprint.radius_m
        _, at = a.nav._local_clearance(pose.x_m, pose.y_m, length + radius + 0.3)
        # up to the edge of Jaafar's body (not on its own map); the last part is the bay itself
        n = max(1, int((length - 0.35) / 0.05))
        return all(at(pose.x_m + (bx - pose.x_m) * k * 0.05 / length, pose.y_m + (by - pose.y_m) * k * 0.05 / length)
                   >= radius + 0.01 for k in range(n + 1))

    def blocked(self, why: str) -> None:
        """The body could not move (operating area limit)."""
        if self.phase:
            kind, command_id, name = self.command
            self.phase, self.command = None, None
            self.agent._ack(kind, command_id, "failed", "execution_error", why)
