"""Controlled network faults inside one ATHAR MQTT client (ATH-103).

This is **application-level injection**: the client itself delays or discards messages, or closes
its own connection. It does not touch the operating system, other programs or any other host, so
what it causes must be reported as "messages dropped by the fault injector", never as measured IP
packet loss. The broker and the other clients are real and react for real (keepalive, last will,
reconnection).
"""
import random
import threading
from dataclasses import asdict, dataclass

MAX_DELAY_MS = 5000


@dataclass
class FaultSettings:
    delay_ms: float = 0.0  # added to every message in both directions
    jitter_ms: float = 0.0  # plus a uniform random 0..jitter
    drop_out_pct: float = 0.0  # messages this client publishes
    drop_in_pct: float = 0.0  # messages this client receives
    link_down: bool = False  # the client disconnects and stays away until restored

    def check(self) -> "FaultSettings":
        if not (0 <= self.delay_ms <= MAX_DELAY_MS and 0 <= self.jitter_ms <= MAX_DELAY_MS):
            raise ValueError(f"delay and jitter must be between 0 and {MAX_DELAY_MS} ms")
        if not (0 <= self.drop_out_pct <= 100 and 0 <= self.drop_in_pct <= 100):
            raise ValueError("drop rates must be between 0 and 100 %")
        return self

    @property
    def active(self) -> bool:
        return bool(self.delay_ms or self.jitter_ms or self.drop_out_pct or self.drop_in_pct or self.link_down)


class FaultInjector:
    """Decides the fate of each message. Seeded, so a drop pattern can be repeated."""

    def __init__(self, seed: int = 0):
        self.settings = FaultSettings()
        self._random = random.Random(seed)
        self._lock = threading.Lock()
        self.dropped_out = self.dropped_in = self.delayed = 0

    def configure(self, settings: FaultSettings, seed: int | None = None) -> None:
        with self._lock:
            self.settings = settings.check()
            if seed is not None:
                self._random.seed(seed)

    def _fate(self, drop_pct: float) -> float | None:
        """None: drop it. Otherwise the delay in seconds (0 for none)."""
        with self._lock:
            s = self.settings
            if drop_pct and self._random.random() * 100 < drop_pct:
                return None
            delay = s.delay_ms + (self._random.uniform(0, s.jitter_ms) if s.jitter_ms else 0)
        return delay / 1000

    def outgoing(self, topic: str, send) -> bool:
        """True: send now as usual. False: the injector dropped it or will send it later."""
        if not self.settings.active:
            return True
        fate = self._fate(self.settings.drop_out_pct)
        if fate is None:
            self.dropped_out += 1
            return False
        if fate == 0:
            return True
        self.delayed += 1
        timer = threading.Timer(fate, send)
        timer.daemon = True
        timer.start()
        return False

    def incoming(self, item, deliver) -> None:
        if not self.settings.active:
            deliver(item)
            return
        fate = self._fate(self.settings.drop_in_pct)
        if fate is None:
            self.dropped_in += 1
        elif fate == 0:
            deliver(item)
        else:
            self.delayed += 1
            timer = threading.Timer(fate, deliver, (item,))
            timer.daemon = True
            timer.start()

    def as_dict(self) -> dict:
        return {**asdict(self.settings), "active": self.settings.active, "dropped_out": self.dropped_out,
                "dropped_in": self.dropped_in, "delayed": self.delayed}
