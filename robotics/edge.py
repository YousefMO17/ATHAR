"""The robot's edge decision engine for media (ATH-603). Runs on the robot, not on the dashboard.

Deterministic policy, no learning. The robot is never told the link profile; it watches its own
sending queues and decides how much camera media to send:

| Mode   | Live frames                                   | Always sent        |
|--------|-----------------------------------------------|--------------------|
| HIGH   | 640x480 JPEG q75, one per second              | control, semantic, |
| MEDIUM | 320x240 JPEG q60, one every 2 s               | telemetry          |
| LOW    | none; a 160x120 q50 snapshot of a new person  |                    |
|        | or hazard track only                          |                    |

Step down at once when a frame had to be dropped as obsolete, a frame waited more than
DOWN_WAIT_S, or telemetry waited more than TELEMETRY_WAIT_S. Step up one level only after UP_AFTER_S
of clean sending (hysteresis, so the mode does not flap); an upgrade that fails quickly doubles
that wait, up to UP_AFTER_MAX_S. Safety traffic never depends on this:
the shaper serves it first.
"""
from __future__ import annotations

MODES = ("LOW", "MEDIUM", "HIGH")
SETTINGS = {"HIGH": {"size": (640, 480), "quality": 75, "period_s": 1.0},
            "MEDIUM": {"size": (320, 240), "quality": 60, "period_s": 2.0},
            "LOW": {"size": (160, 120), "quality": 50, "period_s": None}}
DOWN_WAIT_S = 1.5
TELEMETRY_WAIT_S = 2.0
UP_AFTER_S = 15.0
UP_AFTER_MAX_S = 120.0  # an upgrade that fails within FAILED_UPGRADE_S doubles the wait (backoff)
FAILED_UPGRADE_S = 30.0


class EdgeEngine:
    def __init__(self, now: float = 0.0):
        self.mode = "HIGH"
        self.since = now
        self.clean_since = now
        self.decisions: list[dict] = []
        self._seen = {"obsolete": 0, "frames": 0}
        self.last_frame_at: float | None = None
        self.up_after = UP_AFTER_S
        self.last_upgrade: float | None = None

    def _set(self, mode: str, now: float, reason: str) -> None:
        if mode != self.mode:
            if MODES.index(mode) > MODES.index(self.mode):
                self.last_upgrade = now
            elif self.last_upgrade is not None and now - self.last_upgrade < FAILED_UPGRADE_S:
                self.up_after = min(self.up_after * 2, UP_AFTER_MAX_S)
            elif self.last_upgrade is not None:
                self.up_after = UP_AFTER_S
            self.decisions.append({"at_s": round(now, 3), "from": self.mode, "to": mode, "reason": reason})
            self.decisions = self.decisions[-20:]
            self.mode, self.since = mode, now
        self.clean_since = now

    def update(self, now: float, shaper_view: dict | None) -> None:
        """Called about once a second with the shaper's own statistics."""
        if shaper_view is None:  # unshaped link: nothing limits media
            if self.mode != "HIGH" and now - self.clean_since >= self.up_after:
                self._set(MODES[MODES.index(self.mode) + 1], now, "no backlog")
            return
        p4, p2 = shaper_view["classes"]["P4"], shaper_view["classes"]["P2"]
        obsolete = p4["dropped_obsolete"] - self._seen["obsolete"]
        self._seen["obsolete"] = p4["dropped_obsolete"]
        frame_wait = p4["last_wait_s"] if p4["sent"] != self._seen["frames"] else 0.0
        self._seen["frames"] = p4["sent"]
        level = MODES.index(self.mode)
        trouble = None
        if obsolete > 0 and self.mode != "LOW":
            trouble = f"{obsolete} frame(s) became obsolete in the queue"
        elif frame_wait > DOWN_WAIT_S:
            trouble = f"a frame waited {frame_wait:.1f} s"
        elif p2["queued"] and p2["last_wait_s"] > TELEMETRY_WAIT_S:
            trouble = f"telemetry waited {p2['last_wait_s']:.1f} s"
        if trouble:
            if level > 0:
                self._set(MODES[level - 1], now, trouble)
            else:
                self.clean_since = now
        elif level < 2 and now - self.clean_since >= self.up_after:
            self._set(MODES[level + 1], now, f"{self.up_after:g} s without backlog")

    def frame_due(self, now: float) -> dict | None:
        period = SETTINGS[self.mode]["period_s"]
        if period is None:
            return None
        if self.last_frame_at is None or now - self.last_frame_at >= period - 1e-9:
            self.last_frame_at = now
            return SETTINGS[self.mode]
        return None

    def view(self) -> dict:
        return {"mode": self.mode, "since_s": round(self.since, 3), "decisions": self.decisions[-20:],
                "up_after_s": self.up_after,
                "settings": SETTINGS[self.mode]}
