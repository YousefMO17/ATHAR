"""MQTT transport over Eclipse Mosquitto (ATH-201). Same operations as `ipc.py`.

One `MqttTransport` is one MQTT client with its own identity and credentials. Robots and ATHAR Core
each create their own; messages between them travel through the broker, never through Core.

Reliability rules (docs/MQTT.md):
- MQTT v5, clean start and a session that ends with the connection, so the broker never keeps
  commands for a client that is away. Nothing is replayed after a reconnect.
- QoS 1 for commands, acknowledgements, events, missions and lab traffic; QoS 0 for latest-only
  telemetry. Commands also carry an MQTT message expiry; the application checks `ttl_ms` anyway.
- Publishing while disconnected fails at once and is counted. Nothing is buffered for later.
- Incoming messages go to a bounded queue; when it is full the newest is dropped and counted.
- Reconnection is automatic with a delay that doubles from 0.5 s up to 8 s. Subscriptions are
  restored on every connect.
- A broker acknowledgement (PUBACK) only means the broker has the message. Whether a robot acted on
  it is known only from its `command.ack`.
"""
import logging
import math
import queue
import threading
import time
from dataclasses import dataclass, field

import paho.mqtt.client as paho
from paho.mqtt.packettypes import PacketTypes
from paho.mqtt.properties import Properties
from paho.mqtt.subscribeoptions import SubscribeOptions

from communication.transport import Transport, TransportStatus

NAME = "mqtt"
SENDER = "athar-sender"
RECONNECT_MIN_S, RECONNECT_MAX_S = 0.5, 8.0

log = logging.getLogger("athar.mqtt")


@dataclass
class MqttSettings:
    """Everything a process needs to open its own client. Plain data, so it can cross processes."""

    identity: str  # R01, R02 or GS
    username: str
    password: str = field(repr=False)
    host: str = "127.0.0.1"
    port: int = 1884
    subscriptions: list[str] = field(default_factory=list)
    keepalive_s: int = 5
    inbox_size: int = 2000
    # Retained presence: `online` is published on every connect, `offline` is the last will.
    presence_topic: str | None = None
    online: bytes | None = None
    offline: bytes | None = None

    @property
    def client_id(self) -> str:
        return f"athar-{self.identity.lower()}"


class MqttTransport(Transport):
    name = NAME

    def __init__(self, settings: MqttSettings, faults=None):
        self.settings = settings
        self.faults = faults  # optional fault injector (ATH-103); None in normal operation
        self._inbox: queue.Queue = queue.Queue(settings.inbox_size)
        self._status = TransportStatus(name=NAME, connected=False)
        self._status_lock = threading.Lock()
        self._ever_connected = False
        self._closing = False
        self.connected_at: float | None = None
        self.held_down = False  # link cut on purpose by the fault injector
        self.broker_acks = 0
        self.client = paho.Client(paho.CallbackAPIVersion.VERSION2, client_id=settings.client_id,
                                  protocol=paho.MQTTv5)
        self.client.username_pw_set(settings.username, settings.password)
        self.client.reconnect_delay_set(RECONNECT_MIN_S, RECONNECT_MAX_S)
        self.client.max_queued_messages_set(500)  # bounded; publish() itself refuses while offline
        if settings.presence_topic and settings.offline:
            self.client.will_set(settings.presence_topic, settings.offline, qos=1, retain=True,
                                 properties=self._properties(PacketTypes.WILLMESSAGE))
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.on_publish = self._on_publish

    # ---- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        connect = Properties(PacketTypes.CONNECT)
        connect.SessionExpiryInterval = 0
        self.client.connect_async(self.settings.host, self.settings.port, self.settings.keepalive_s,
                                  clean_start=True, properties=connect)
        self.client.loop_start()

    def set_link(self, up: bool) -> None:
        """Fault testing: leave the broker and stay away, or come back. Never used in normal operation.

        Going down is announced with the offline presence, like a clean stop; the broker's last will
        covers the case of a client that vanishes without a word.
        """
        if up and self.held_down:
            self.held_down = self._closing = False
            self.start()
        elif not up and not self.held_down:
            self.held_down = True
            self.stop()
            self._status.detail = "link cut by the fault injector"

    def resume(self) -> None:
        """Open the client again after `stop`, as a robot does when it is switched on (D-41)."""
        if self._closing and not self.held_down:
            self._closing = False
            self.start()

    def wait_connected(self, timeout_s: float = 5.0) -> bool:
        deadline = time.monotonic() + timeout_s
        while not self._status.connected and time.monotonic() < deadline:
            time.sleep(0.02)
        return self._status.connected

    def stop(self) -> None:
        """Clean disconnect: say we are offline first, because a clean disconnect sends no will."""
        self._closing = True
        if self._status.connected and self.settings.presence_topic and self.settings.offline:
            self.client.publish(self.settings.presence_topic, self.settings.offline, qos=1, retain=True,
                                properties=self._properties())
            time.sleep(0.05)
        self.client.disconnect()
        self.client.loop_stop()
        self._status.connected = False

    close = stop

    def _on_connect(self, client, userdata, flags, reason, properties) -> None:
        if reason.is_failure:
            self._status.detail = f"refused by broker: {reason}"
            log.warning("%s: connection refused: %s", self.settings.client_id, reason)
            return
        with self._status_lock:
            if self._ever_connected:
                self._status.reconnects += 1
            self._ever_connected = True
            self._status.connected, self._status.detail = True, ""
        self.connected_at = time.monotonic()
        options = SubscribeOptions(qos=1, noLocal=True)
        if self.settings.subscriptions:
            client.subscribe([(t, options) for t in self.settings.subscriptions])
        if self.settings.presence_topic and self.settings.online:
            client.publish(self.settings.presence_topic, self.settings.online, qos=1, retain=True,
                           properties=self._properties())

    def _on_disconnect(self, client, userdata, flags, reason, properties) -> None:
        self._status.connected = False
        if not self._closing:
            self._status.detail = f"disconnected: {reason}"
            log.warning("%s: disconnected: %s", self.settings.client_id, reason)

    def _on_publish(self, client, userdata, mid, reason, properties) -> None:
        self.broker_acks += 1

    def _on_message(self, client, userdata, message) -> None:
        sender = dict(getattr(message.properties, "UserProperty", None) or []).get(SENDER, "?")
        item = (message.topic, message.payload, sender, message.retain)
        if self.faults:
            self.faults.incoming(item, self._deliver)
        else:
            self._deliver(item)

    def _deliver(self, item) -> None:
        try:
            self._inbox.put_nowait(item)
        except queue.Full:
            with self._status_lock:
                self._status.dropped += 1

    # ---- messages ------------------------------------------------------------
    def publish(self, topic: str, payload: bytes, *, droppable: bool = False,
                expiry_s: float | None = None, retain: bool = False) -> bool:
        if not self._status.connected:
            with self._status_lock:
                self._status.dropped += 1
            return False
        properties = self._properties()
        if expiry_s:
            properties.MessageExpiryInterval = max(1, math.ceil(expiry_s))
        send = lambda: self.client.publish(topic, payload, qos=0 if droppable else 1, retain=retain,
                                           properties=properties)
        if self.faults and not self.faults.outgoing(topic, send):
            with self._status_lock:
                self._status.sent += 1  # handed over; the injector decided its fate
            return True
        info = send()
        with self._status_lock:
            if info.rc != paho.MQTT_ERR_SUCCESS:
                self._status.dropped += 1
                return False
            self._status.sent += 1
        return True

    def _properties(self, packet=PacketTypes.PUBLISH) -> Properties:
        properties = Properties(packet)
        properties.UserProperty = (SENDER, self.settings.identity)
        return properties

    def receive(self, timeout_s: float = 0.0) -> tuple[str, bytes] | None:
        item = self.receive_item(timeout_s)
        return (item[0], item[1]) if item else None

    def receive_item(self, timeout_s: float = 0.0) -> tuple[str, bytes, str, bool] | None:
        """Like `receive`, plus the sender identity and the retained flag."""
        try:
            item = self._inbox.get(timeout=timeout_s) if timeout_s > 0 else self._inbox.get_nowait()
        except queue.Empty:
            return None
        with self._status_lock:
            self._status.received += 1
            if not item[3]:  # retained values are old news from before this connection
                counts = self._status.received_by_sender
                counts[item[2]] = counts.get(item[2], 0) + 1
        return item

    def status(self) -> TransportStatus:
        with self._status_lock:
            snapshot = TransportStatus(**{**self._status.as_dict(),
                                          "received_by_sender": dict(self._status.received_by_sender)})
        return snapshot

    @property
    def queued(self) -> int:
        return self._inbox.qsize()
