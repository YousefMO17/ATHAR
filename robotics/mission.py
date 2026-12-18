"""Waypoint mission: an ordered queue of points that one robot visits by itself.

Pure state, no messages or motion: `RobotAgent` asks it which point to drive to and tells it when
that point is reached. Keeping it apart from the motion controller means `go_to` can later be
replaced by a ROS 2 / Nav2 goal without changing how missions are ordered, paused or reported.

Mission states (robot side; Draft and Ready exist only in the dashboard before sending):

    RUNNING --pause, STOP--> PAUSED --resume--> RUNNING
    RUNNING --last waypoint reached or skipped--> COMPLETED
    RUNNING, PAUSED --cancel, replaced, power off--> CANCELLED
    RUNNING, PAUSED --motion blocked--> FAILED

COMPLETED, CANCELLED and FAILED are final. Anything else is refused with `MissionError`.
The order is exactly the one received; the robot never reorders waypoints.
"""
from dataclasses import dataclass, field

MAX_WAYPOINTS = 50
FINAL = {"COMPLETED", "CANCELLED", "FAILED"}


class MissionError(ValueError):
    """The request does not fit the mission's current state."""


@dataclass
class Waypoint:
    waypoint_id: str
    x_m: float
    y_m: float
    speed_mps: float | None = None
    status: str = "pending"  # pending, active, reached, skipped, cancelled, failed
    at_s: float | None = None  # simulated time of the last status change
    reason: str | None = None
    explore: dict | None = None  # {"radius_m": float | None}: explore around this point (ATH-502)

    def as_dict(self) -> dict:
        return {"waypoint_id": self.waypoint_id, "x_m": self.x_m, "y_m": self.y_m,
                "speed_mps": self.speed_mps, "status": self.status, "at_s": self.at_s,
                "reason": self.reason, **({"explore": self.explore} if self.explore else {})}


@dataclass
class WaypointMission:
    plan_id: str
    waypoints: list[Waypoint]
    started_at_s: float
    start_distance_m: float
    state: str = "RUNNING"
    finished_at_s: float | None = None
    distance_m: float = 0.0
    reason: str | None = None
    revision: int = 0
    _ids: set[str] = field(default_factory=set, repr=False)

    @classmethod
    def start(cls, plan_id: str, points: list[dict], now: float, odometer_m: float) -> "WaypointMission":
        waypoints = [Waypoint(p["waypoint_id"], float(p["x_m"]), float(p["y_m"]), p.get("speed_mps"), explore=p.get("explore"))
                     for p in points]
        check_unique([w.waypoint_id for w in waypoints])
        mission = cls(plan_id, waypoints, now, odometer_m, _ids={w.waypoint_id for w in waypoints})
        mission._activate_next(now)
        return mission

    # ---- queries -----------------------------------------------------------
    @property
    def active(self) -> Waypoint | None:
        return next((w for w in self.waypoints if w.status == "active"), None)

    @property
    def running(self) -> bool:
        return self.state == "RUNNING"

    @property
    def final(self) -> bool:
        return self.state in FINAL

    def progress(self) -> dict:
        done = sum(w.status in ("reached", "skipped") for w in self.waypoints)
        remaining = sum(w.status in ("pending", "active") for w in self.waypoints)
        return {"total": len(self.waypoints), "done": done, "remaining": remaining,
                "reached": sum(w.status == "reached" for w in self.waypoints)}

    def track(self, odometer_m: float) -> None:
        """Distance driven since the start; frozen once the mission is final."""
        if not self.final:
            self.distance_m = max(0.0, odometer_m - self.start_distance_m)

    def as_dict(self) -> dict:
        active = self.active
        return {"plan_id": self.plan_id, "state": self.state, "revision": self.revision,
                "waypoints": [w.as_dict() for w in self.waypoints],
                "active_waypoint_id": active.waypoint_id if active else None,
                "progress": self.progress(), "started_at_s": self.started_at_s,
                "finished_at_s": self.finished_at_s, "distance_m": round(self.distance_m, 4),
                "reason": self.reason}

    # ---- transitions -------------------------------------------------------
    def reached(self, now: float, reason: str | None = None) -> None:
        """The active waypoint is within the arrival tolerance (or, for an explore waypoint, its
        exploration is over; `reason` then says what was and was not covered)."""
        self._close_active("reached", now, reason)
        self._activate_next(now)

    def skip(self, waypoint_id: str, now: float) -> None:
        active = self.active
        if self.final or not active:
            raise MissionError(f"mission is {self.state}")
        if active.waypoint_id != waypoint_id:
            raise MissionError(f"{waypoint_id} is not the active waypoint ({active.waypoint_id} is)")
        self._close_active("skipped", now, "skipped by operator")
        self._activate_next(now)

    def pause(self, now: float, reason: str) -> None:
        if self.state != "RUNNING":
            raise MissionError(f"mission is {self.state}, not RUNNING")
        self.state, self.reason = "PAUSED", reason
        self.revision += 1

    def resume(self, now: float) -> None:
        if self.state != "PAUSED":
            raise MissionError(f"mission is {self.state}, not PAUSED")
        self.state, self.reason = "RUNNING", None
        self.revision += 1

    def cancel(self, now: float, reason: str) -> None:
        if self.final:
            raise MissionError(f"mission is already {self.state}")
        self._finish("CANCELLED", now, reason, "cancelled")

    def fail(self, now: float, reason: str) -> None:
        if self.final:
            raise MissionError(f"mission is already {self.state}")
        self._finish("FAILED", now, reason, "failed")

    def replace_pending(self, points: list[dict], now: float) -> None:
        """New order and values for the waypoints not yet started. History is never rewritten.

        Each point either keeps the ID of a pending waypoint (moved or edited) or brings a new ID
        (appended). Pending waypoints left out are cancelled, not deleted, so they stay visible.
        """
        if self.final:
            raise MissionError(f"mission is {self.state}")
        ids = [p["waypoint_id"] for p in points]
        check_unique(ids)
        pending = {w.waypoint_id: w for w in self.waypoints if w.status == "pending"}
        for waypoint_id in ids:
            if waypoint_id in self._ids and waypoint_id not in pending:
                raise MissionError(f"{waypoint_id} has already started and cannot be changed")
        if len(self.waypoints) - len(pending) + len(points) > MAX_WAYPOINTS:
            raise MissionError(f"a mission holds at most {MAX_WAYPOINTS} waypoints")
        fixed = [w for w in self.waypoints if w.status != "pending"]
        dropped = [w for w in pending.values() if w.waypoint_id not in ids]
        for w in dropped:
            w.status, w.at_s, w.reason = "cancelled", now, "removed by operator"
        updated = [Waypoint(p["waypoint_id"], float(p["x_m"]), float(p["y_m"]), p.get("speed_mps"), explore=p.get("explore"))
                   for p in points]
        self._ids |= set(ids)
        # Started and removed points first, in their original order; then the new queue.
        self.waypoints = fixed + dropped + updated
        self.revision += 1
        if self.active is None and self.state in ("RUNNING", "PAUSED"):
            self._activate_next(now)

    # ---- helpers -----------------------------------------------------------
    def _close_active(self, status: str, now: float, reason: str | None) -> None:
        active = self.active
        if active:
            active.status, active.at_s, active.reason = status, now, reason
        self.revision += 1

    def _activate_next(self, now: float) -> None:
        following = next((w for w in self.waypoints if w.status == "pending"), None)
        if following:
            following.status, following.at_s = "active", now
            self.revision += 1
        elif self.state in ("RUNNING", "PAUSED"):
            self._finish("COMPLETED", now, None, "cancelled")

    def _finish(self, state: str, now: float, reason: str | None, leftover: str) -> None:
        for w in self.waypoints:
            if w.status in ("pending", "active"):
                w.status, w.at_s, w.reason = leftover, now, reason
        self.state, self.finished_at_s, self.reason = state, now, reason
        self.revision += 1


def check_unique(ids: list[str]) -> None:
    seen = set()
    for waypoint_id in ids:
        if waypoint_id in seen:
            raise MissionError(f"waypoint ID {waypoint_id} is used twice")
        seen.add(waypoint_id)
