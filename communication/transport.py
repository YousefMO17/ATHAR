"""Transport interface used by robots and by ATHAR Core.

Nothing above this file knows how bytes travel: `ipc.py` (local queues, ATH-101) and `mqtt.py`
(Mosquitto, ATH-201) implement the same operations.
"""
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field


@dataclass
class TransportStatus:
    name: str
    connected: bool
    sent: int = 0
    received: int = 0
    dropped: int = 0
    duplicates: int = 0
    reconnects: int = 0
    # Messages received per sending identity. MQTT fills it; IPC has one peer and leaves it empty.
    received_by_sender: dict = field(default_factory=dict)
    detail: str = ""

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
    def publish(self, topic: str, payload: bytes, *, droppable: bool = False,
                expiry_s: float | None = None, retain: bool = False) -> bool:
        """Queue one message. Returns False if it was not handed over.

        `droppable` marks latest-only telemetry, which may be discarded when the queue is full
        instead of blocking the sender. `expiry_s` asks the transport to discard the message if it
        cannot be delivered in time (MQTT v5 message expiry); the application still checks
        `ttl_ms` itself. `retain` keeps the last value on the broker; never used for commands.
        Returning True means handed to the transport, never that the receiver acted on it.
        """

    @abstractmethod
    def receive(self, timeout_s: float = 0.0) -> tuple[str, bytes] | None:
        """Return the next (topic, payload) addressed to this endpoint, or None."""

    @abstractmethod
    def status(self) -> TransportStatus: ...
