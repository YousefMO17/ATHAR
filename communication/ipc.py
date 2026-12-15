"""Local inter-process transport built on bounded multiprocessing queues.

This is local IPC on one computer. It is not MQTT and not a network, and it must be reported as
`local-ipc` wherever it is shown.
"""
import queue
from multiprocessing.context import BaseContext

from communication.transport import Transport, TransportStatus

NAME = "local-ipc"


class QueueTransport(Transport):
    """One side of a queue pair. Created in Core, then passed to a robot process."""

    name = NAME

    def __init__(self, inbox, outbox, send_timeout_s: float = 1.0):
        self._inbox = inbox
        self._outbox = outbox
        self._send_timeout_s = send_timeout_s
        self._status = TransportStatus(name=NAME, connected=False)

    def start(self) -> None:
        self._status.connected = True

    def stop(self) -> None:
        self._status.connected = False

    def publish(self, topic: str, payload: bytes, *, droppable: bool = False,
                expiry_s: float | None = None, retain: bool = False) -> bool:
        # Queues deliver immediately and keep nothing, so expiry and retain have no meaning here.
        if not self._status.connected:
            return False
        try:
            if droppable:
                self._outbox.put_nowait((topic, payload))
            else:
                self._outbox.put((topic, payload), timeout=self._send_timeout_s)
        except queue.Full:
            self._status.dropped += 1
            return False
        self._status.sent += 1
        return True

    def receive(self, timeout_s: float = 0.0) -> tuple[str, bytes] | None:
        if not self._status.connected:
            return None
        try:
            item = self._inbox.get(timeout=timeout_s) if timeout_s > 0 else self._inbox.get_nowait()
        except queue.Empty:
            return None
        self._status.received += 1
        return item

    def status(self) -> TransportStatus:
        return self._status

    def close(self) -> None:
        """Release the queues without waiting for a peer that may already be dead."""
        self.stop()
        for q in (self._inbox, self._outbox):
            q.cancel_join_thread()
            q.close()


def queue_pair(ctx: BaseContext, maxsize: int) -> tuple[QueueTransport, QueueTransport]:
    """Return connected (core side, robot side) endpoints."""
    to_robot, to_core = ctx.Queue(maxsize), ctx.Queue(maxsize)
    return QueueTransport(to_core, to_robot), QueueTransport(to_robot, to_core)
