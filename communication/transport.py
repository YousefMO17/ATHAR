"""Transport interface used by robots and by ATHAR Core.

Nothing above this file knows how bytes travel. ATH-101 provides `ipc.py`; the MQTT task adds an
adapter with the same four operations and a `name` of its own.
"""
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass


@dataclass
class TransportStatus:
    name: str
    connected: bool
    sent: int = 0
    received: int = 0
    dropped: int = 0

    def as_dict(self) -> dict:
        return asdict(self)


class Transport(ABC):
    """One endpoint. Payloads are JSON bytes; `topic` follows docs/INTERFACES.md section 2."""

    name: str = "abstract"

    @abstractmethod
    def start(self) -> None: ...

    @abstractmethod
    def stop(self) -> None: ...

    @abstractmethod
    def publish(self, topic: str, payload: bytes, *, droppable: bool = False) -> bool:
        """Queue one message. Returns False if it was not handed over.

        `droppable` marks latest-only telemetry, which may be discarded when the queue is full
        instead of blocking the sender.
        """

    @abstractmethod
    def receive(self, timeout_s: float = 0.0) -> tuple[str, bytes] | None:
        """Return the next (topic, payload) addressed to this endpoint, or None."""

    @abstractmethod
    def status(self) -> TransportStatus: ...
