"""Core's side of the MQTT network: ATHAR's broker, the GS client, and one endpoint per robot.

Core has exactly one MQTT client (identity GS). Messages it receives are sorted by the identity of
the client that published them (an MQTT v5 user property, checked against the topic ACL and the
message's own `sender_id`), so the rest of Core keeps its one-endpoint-per-robot view. Robots never
talk through Core: their traffic to each other goes through the broker, and Core only listens.
"""
import queue
import threading
import time
from collections import deque

from backend.broker import BrokerManager
from communication.mqtt import MqttTransport
from communication.transport import Transport, TransportStatus
from simulation.config import ROBOTS

SYS_PREFIX = "$SYS/broker/"


class RobotEndpoint(Transport):
    """What Core sees of one robot: GS publishes to it, and reads what that robot published."""

    name = "mqtt"

    def __init__(self, link: "NetworkLink", robot_id: str):
        self.link, self.robot_id = link, robot_id
        self._inbox: queue.Queue = queue.Queue()
        self._status = TransportStatus(name="mqtt", connected=False)
        self.bytes_received = 0

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def publish(self, topic: str, payload: bytes, *, droppable: bool = False,
                expiry_s: float | None = None, retain: bool = False) -> bool:
        ok = self.link.client.publish(topic, payload, droppable=droppable, expiry_s=expiry_s)
        if ok:
            self._status.sent += 1
        else:
            self._status.dropped += 1
        return ok

    def receive(self, timeout_s: float = 0.0) -> tuple[str, bytes] | None:
        if self._inbox.empty():
            self.link.pump(timeout_s)
        try:
            item = self._inbox.get_nowait()
        except queue.Empty:
            return None
        if not item[0].endswith("/sim/presence"):  # published by the client itself, not counted as sent
            self._status.received += 1
        self.bytes_received += len(item[1])
        return item

    def status(self) -> TransportStatus:
        self._status.connected = self.link.client.status().connected
        return self._status


class NetworkLink:
    def __init__(self, data_dir, port: int, mission_id: str):
        self.broker = BrokerManager(data_dir, port)
        self.mission_id = mission_id
        self.client: MqttTransport | None = None
        self.endpoints = {robot_id: RobotEndpoint(self, robot_id) for robot_id in ROBOTS}
        self.sys: dict[str, str] = {}
        self.retained = 0
        self.foreign = 0  # messages from an identity this link does not know
        self.presence: dict[str, dict] = {}
        self.rtt_samples: deque = deque(maxlen=200)
        self._pump_lock = threading.Lock()

    def start(self, online: bytes, offline: bytes) -> bool:
        if not self.broker.start():
            return False
        settings = self.broker.settings("GS", self.mission_id, online=online, offline=offline)
        self.client = MqttTransport(settings)
        self.client.start()
        if not self.client.wait_connected(5):
            self.broker.detail = self.client.status().detail or "the GS client could not connect"
            self.stop()
            self.broker.state = "failed"
            return False
        return True

    def stop(self) -> None:
        if self.client:
            self.client.stop()
        self.broker.stop()

    def robot_settings(self, robot_id: str):
        return self.broker.settings(robot_id, self.mission_id)

    def pump(self, timeout_s: float = 0.0) -> None:
        """Sort everything the GS client received. Called from Core's thread only."""
        with self._pump_lock:
            item = self.client.receive_item(timeout_s)
            while item:
                route, payload, sender, retained = item
                if route.startswith(SYS_PREFIX):
                    self.sys[route[len(SYS_PREFIX):]] = payload.decode(errors="replace")[:80]
                elif retained:
                    self.retained += 1  # last known presence from before this connection; not live
                elif sender in self.endpoints:
                    self.endpoints[sender]._inbox.put((route, payload))
                else:
                    self.foreign += 1
                item = self.client.receive_item()

    def info(self) -> dict:
        status = self.client.status().as_dict() if self.client else None
        return {"broker": self.broker.info(), "gs_client": status,
                "gs_client_id": self.client.settings.client_id if self.client else None,
                "keepalive_s": self.client.settings.keepalive_s if self.client else None,
                "broker_acks": self.client.broker_acks if self.client else 0,
                "sys": dict(self.sys), "foreign_messages": self.foreign, "retained_skipped": self.retained}
