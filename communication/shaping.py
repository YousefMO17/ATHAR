"""Bandwidth-aware sending on the robot (ATH-603): a token bucket in front of the MQTT client, with
strict P0-P4 priority queues.

The link capacity is a **simulated** limit, set from the dashboard as a network simulation control
(LOW, MEDIUM, HIGH, or AUTO, which varies it over time). It runs in ATHAR's own sending path,
in simulated time, so it is repeatable. It shapes what this robot publishes. It is not a radio
model, and its numbers are not measurements of a real link.

Safety first, whatever the bandwidth:
- P0 (commands and their acknowledgements) is sent at once, even when the bucket is empty
  (the bucket goes into debt). It never waits behind anything.
- Lower classes are served strictly in order. P3 and P4 are sent only when the bucket holds their
  whole size (P4: plus a reserve of RESERVE x one second's capacity), so a large frame can never put
  the link into debt that would delay control or semantic messages. Only P0-P2 may borrow.
- A live camera frame is useful only while it is fresh. P4 keeps only the newest frame and drops
  any frame older than FRAME_MAX_AGE_S. Frames are never stored for later and never replayed after
  a reconnection.
- Telemetry (P2) keeps only the latest message of each type: an old pose is worthless once a newer
  one exists.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

# Assumed link capacities, in bytes per second of simulated time. Network simulation values only.
PROFILES = {"HIGH": 250_000, "MEDIUM": 48_000, "LOW": 6_000}
AUTO_CYCLE = (("HIGH", 60.0), ("MEDIUM", 60.0), ("LOW", 60.0), ("MEDIUM", 40.0))
FRAME_MAX_AGE_S = 2.0
RESERVE = 0.25  # share of one second's capacity media must leave free for P0-P2
CAPS = {0: 500, 1: 1000, 2: 300, 3: 100, 4: 1}

P0 = {"command", "command.ack", "sim.command", "sim.command.ack"}
P1 = {"event", "sim.semantic", "sim.sortie", "state.sortie", "sim.mission", "sim.presence", "sim.store.ack",
      "sync.manifest", "sync.status", "sim.sync.request", "sim.sync.chunk", "sim.autonomy", "state.robot"}
P2 = {"heartbeat", "sim.status", "sim.map.update", "sim.edge"}
P4 = {"sim.frame"}
COALESCE = {"telemetry.pose", "telemetry.battery", "sim.status", "heartbeat", "sim.edge", "sim.buffer"}


def priority_of(type_: str) -> int:
    if type_ in P0:
        return 0
    if type_ in P1:
        return 1
    if type_ in P2 or type_.startswith("telemetry."):
        return 2
    if type_ in P4:
        return 4
    return 3


def profile_at(profile: str, sim_time_s: float) -> str:
    """The capacity profile in force: AUTO walks AUTO_CYCLE in simulated time."""
    if profile != "AUTO":
        return profile
    period = sum(d for _, d in AUTO_CYCLE)
    t = sim_time_s % period
    for name, duration in AUTO_CYCLE:
        if t < duration:
            return name
        t -= duration
    return AUTO_CYCLE[-1][0]


@dataclass
class ClassStats:
    sent: int = 0
    sent_bytes: int = 0
    dropped_obsolete: int = 0
    dropped_overflow: int = 0
    coalesced: int = 0
    last_wait_s: float = 0.0
    max_wait_s: float = 0.0
    waits: deque = field(default_factory=lambda: deque(maxlen=20))


class LinkShaper:
    def __init__(self, profile: str = "HIGH"):
        self.profile = profile
        self.tokens = 0.0
        self.last: float | None = None
        self.queues: dict[int, deque] = {p: deque() for p in range(5)}
        self.stats = {p: ClassStats() for p in range(5)}

    @property
    def rate(self) -> float:
        return float(PROFILES[profile_at(self.profile, self.last or 0.0)])

    def set_profile(self, profile: str) -> None:
        if profile not in (*PROFILES, "AUTO"):
            raise ValueError(f"unknown link profile {profile}")
        self.profile = profile

    def offer(self, type_: str, route: str, data: bytes, now: float, on_sent=None) -> None:
        p = priority_of(type_)
        q, s = self.queues[p], self.stats[p]
        if type_ in COALESCE:
            for i, item in enumerate(q):
                if item[0] == type_:
                    del q[i]
                    s.coalesced += 1
                    break
        if p == 4:
            while q:  # only the newest frame is worth sending
                q.popleft()
                s.dropped_obsolete += 1
        elif len(q) >= CAPS[p]:
            q.popleft()
            s.dropped_overflow += 1
        q.append((type_, route, data, now, on_sent))

    def link_lost(self) -> None:
        """Frames waiting for a link that is gone are obsolete by the time it returns."""
        s = self.stats[4]
        s.dropped_obsolete += len(self.queues[4])
        self.queues[4].clear()

    def drain(self, now: float, publish) -> None:
        """Send what the bucket allows, highest priority first. `publish(route, data)` -> bool."""
        if self.last is None:
            self.last = now
        rate = self.rate
        self.tokens = min(self.tokens + max(0.0, now - self.last) * rate, rate)  # burst: one second
        self.last = now
        for p in range(5):
            q, s = self.queues[p], self.stats[p]
            while q:
                type_, route, data, at, on_sent = q[0]
                if p == 4 and now - at > FRAME_MAX_AGE_S:
                    q.popleft()
                    s.dropped_obsolete += 1
                    continue
                if p == 4 and len(data) > rate * (1 - RESERVE):
                    q.popleft()  # can never fit this link: obsolete at once, the edge engine steps down
                    s.dropped_obsolete += 1
                    continue
                if p > 0 and self.tokens <= 0:
                    return  # strict priority: nothing lower may pass a waiting higher class
                if p >= 3 and self.tokens < len(data) + (RESERVE * rate if p == 4 else 0):
                    return
                if not publish(route, data):
                    return  # the link is down; keep the queue (frames are dropped by link_lost)
                q.popleft()
                self.tokens -= len(data)
                wait = now - at
                s.sent += 1
                s.sent_bytes += len(data)
                s.last_wait_s = wait
                s.max_wait_s = max(s.max_wait_s, wait)
                s.waits.append(wait)
                if on_sent:
                    on_sent()

    def view(self) -> dict:
        return {"profile": self.profile, "in_force": profile_at(self.profile, self.last or 0.0),
                "rate_bytes_per_s": self.rate,
                "classes": {f"P{p}": {"queued": len(self.queues[p]), "sent": s.sent, "sent_bytes": s.sent_bytes,
                                      "dropped_obsolete": s.dropped_obsolete, "dropped_overflow": s.dropped_overflow,
                                      "coalesced": s.coalesced, "last_wait_s": round(s.last_wait_s, 3),
                                      "max_wait_s": round(s.max_wait_s, 3)}
                            for p, s in self.stats.items()}}
