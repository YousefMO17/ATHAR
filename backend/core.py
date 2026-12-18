"""ATHAR Core: the one authority over simulation time, robot processes, commands and live state.

Threading model: a single engine thread advances time and reads messages; HTTP handlers call the
public methods from other threads. Every public method takes `self._lock`, so there are no
partial updates. Core never edits a robot's position: it only sends commands or control requests.
"""
import json
import math
import logging
import threading
import time
import uuid
from collections import OrderedDict, deque
from datetime import datetime, timezone

from backend.history import HistoryStore
from mapping.provider import MapCatalog
from ai_interfaces import perception as perception_backends
from backend.exploration import ExplorationView
from backend import model3d
from backend import report as reports
from backend.semantic import SemanticView
from simulation import perception_training
from simulation.world import World
from backend.network import NetworkLink
from backend.recorder import Recorder
from backend.registry import RobotRecord
from backend.settings import VERSION, Deployment, PreferenceStore, Preferences
from backend.supervisor import RobotRuntime, RuntimeFailure, Supervisor
from communication.contracts import MessageBuilder, topic, utc_now, validate
from communication.durable import Inbox, data_class
from communication.ipc import NAME as IPC_NAME
from simulation import dock
from simulation.config import ROBOTS, Overrides, SimConfig, SortieFaults
from simulation.scenarios import BUILTIN, Scenario

SPEEDS = (0.1, 10.0)
ENGINE_PERIOD_S = 0.02
MAX_TICKS_PER_BATCH = 100
COMMAND_TTL_MS = 2000
ACK_TIMEOUT_S = 3.0
TERMINAL = {"rejected", "completed", "cancelled", "failed"}
LAB_TIMEOUT_S = 3.0
MISSION_STATUS = {"RUNNING": "running", "PAUSED": "paused", "COMPLETED": "completed",
                  "CANCELLED": "cancelled", "FAILED": "failed"}
OPEN_MISSION = ("submitted", "accepted", "running", "paused")
TRACE_ORDER = {"created": 0, "published": 1, "not_sent": 1.5, "seen_on_broker": 2, "destination_answered": 3,
               "destination_refused": 3, "validation_error": 3.5, "response_received": 4}
LAB_KINDS = ("ping", "status", "position", "battery", "notify")
PROBE_LINKS = (("GS", "R01"), ("GS", "R02"), ("R01", "R02"))
MONITOR_PERIOD_S = 1.0
RESCUE_TICKS_PER_BATCH = 20  # the dock contacts are exchanged between batches: keep them short
SORTIE_ACTIONS = ("prepare", "clear_plan", "wake", "deploy", "recall", "shutdown", "acknowledge")
MISSION_EVENTS = ("SCOUT_ACCEPTED", "SCOUT_REFUSED", "SCOUT_COMPLETED", "SCOUT_CANCELLED", "SCOUT_FAILED")
SERIES = 180  # points kept per link: three minutes at one probe per second

log = logging.getLogger("athar.core")


class Refused(ValueError):
    """The request is understood but not allowed in the current situation."""


class Core:
    def __init__(self, deployment: Deployment, *, realtime: bool = True):
        self.deployment = deployment
        self.instance_id = str(uuid.uuid4())
        self.store = PreferenceStore(deployment.data_dir / "settings.json")
        self.preferences, warning = self.store.load()
        self.recorder = Recorder(deployment.data_dir / "recordings")
        self.supervisor = Supervisor()
        self.records = {robot_id: RobotRecord(robot_id) for robot_id in ROBOTS}
        self.link_profile = "OFF"  # simulated link capacity (ATH-603); OFF: unshaped, no camera media
        self.frames: dict[str, dict] = {}
        self.frame_stats: dict[str, dict] = {}
        self.events: deque[dict] = deque(maxlen=500)
        self.messages: deque[dict] = deque(maxlen=2000)
        self.commands: OrderedDict[str, dict] = OrderedDict()
        self.history: deque[dict] = deque(maxlen=20)
        self.validation_failures = 0
        self.errors: deque[dict] = deque(maxlen=50)
        self.run_state = "ready"  # ready, running, paused, finished
        self.speed = self.preferences.default_speed
        self.tick = 0
        self.scenario: Scenario = next((s for s in BUILTIN if s.id == self.preferences.start_scenario), BUILTIN[0])
        self.sortie_faults = SortieFaults()  # simulated sortie failures in force (ATH-401)
        self._seen_events: OrderedDict[str, None] = OrderedDict()
        self.replayed = {r: 0 for r in ROBOTS}
        self.config: SimConfig = self.preferences.apply_to(self.scenario.config)
        self.experiment: dict = {}
        self._script: list = []
        self._counter = 0
        self._budget = 0.0
        self._realtime = realtime
        self._stopping = threading.Event()
        self._engine: threading.Thread | None = None
        self._engine_beat = 0.0
        self._status_at = 0.0
        self._lock = threading.RLock()
        self._builder = self._new_builder()
        self.network: NetworkLink | None = None
        self.transport_name = IPC_NAME
        self.broker_failure: dict | None = None
        self.presence: dict[str, dict] = {}
        self.lab: OrderedDict[str, dict] = OrderedDict()
        self.probes: OrderedDict[str, dict] = OrderedDict()
        # Missions given to robots and what became of them, from observed messages only (by plan_id).
        self.mission_history: OrderedDict[str, dict] = OrderedDict()
        # Persistent history and the ground station's store of durable robot messages (ATH-303).
        self.maps = MapCatalog()
        self.archive = HistoryStore(deployment.data_dir / "history.sqlite")
        self.reports_dir = deployment.data_dir / "reports"  # end-of-run map images for reports (ATH-403)
        self.gs_inbox = Inbox(deployment.data_dir / "gs_inbox.sqlite")
        self._to_confirm: list[str] = []
        self._saved: dict[str, str] = {}
        self._open_sortie: str | None = None
        for record in reversed(self.archive.latest("missions", 50)):
            self.mission_history[record["plan_id"]] = record
            self._saved["missions:" + record["plan_id"]] = json.dumps(record, sort_keys=True)
        self.history.extend(self.archive.latest("experiments", 20))
        self.probing = False
        self.probe_period_s = 1.0
        self._probe_at = 0.0
        self._monitor_at = 0.0
        self.throughput: deque[dict] = deque(maxlen=SERIES)
        self.started_at = time.monotonic()
        if warning:
            self._event("SETTINGS_INVALID", "warning", warning)

    # ======================== process lifetime ==============================
    def start(self) -> None:
        try:  # ATH-601: the simulation classifier, trained once per machine (simulation only)
            perception_training.ensure(perception_backends.MODELS_DIR)
        except Exception as error:  # noqa: BLE001 - perception stays off and says why
            self._event("PERCEPTION_UNAVAILABLE", "warning", f"simulation classifier not trained: {error}")
        with self._lock:
            self._open_network()
            for runtime in self.supervisor.runtimes.values():
                self._start_runtime(runtime)
            self._event("CORE_STARTED", "info", f"ATHAR Core {VERSION}, two virtual runtimes, "
                                                f"transport {self.transport_name}")
            self.new_experiment(self.scenario.id)
        if self._realtime:
            self._engine_beat = time.monotonic()
            self._engine = threading.Thread(target=self._run_engine, name="engine", daemon=True)
            self._engine.start()

    def stop(self) -> None:
        self._stopping.set()
        if self._engine:
            self._engine.join(5)
        with self._lock:
            if self.tick and self.experiment:
                self._archive()  # the experiment that was running stays in the history
            self.recorder.stop("application stopped")
            self.supervisor.stop_all()
            self._close_network()
            self.archive.close()
            self.gs_inbox.db.close()

    # ======================== network (ATH-201) =============================
    def _open_network(self) -> None:
        """Start ATHAR's own broker and the GS client, or fall back to local IPC, visibly."""
        self.network, self.transport_name, self.broker_failure = None, IPC_NAME, None
        self.presence.clear()
        if self.preferences.transport != "mqtt":
            return
        link = NetworkLink(self.deployment.data_dir, self.deployment.broker_port,
                           self.preferences.mission_id)
        if link.start(self._presence(True), self._presence(False)):
            self.network, self.transport_name = link, "mqtt"
            self._event("BROKER_STARTED", "info",
                        f"ATHAR Mosquitto on 127.0.0.1:{link.broker.port}, pid {link.broker.pid}")
        else:
            self.broker_failure = link.broker.info()
            self._error("BROKER_UNAVAILABLE", f"{link.broker.detail}; local IPC is used instead")

    def _close_network(self) -> None:
        if self.network:
            self.network.stop()
            self._event("BROKER_STOPPED", "info", "ATHAR broker stopped")
        self.network = None

    def _presence(self, online: bool) -> bytes:
        return json.dumps(self._builder.build("sim.presence", {
            "online": online, "client_id": "athar-gs",
            "reason": "connected" if online else "offline (clean stop or broker last will)"})).encode()

    def _start_runtime(self, runtime: RobotRuntime) -> None:
        link = self.network
        runtime.start(self.preferences.mission_id,
                      (link.endpoints[runtime.robot_id], link.robot_settings(runtime.robot_id)) if link else None,
                      str(self.deployment.data_dir))

    def _need_network(self) -> NetworkLink:
        if not self.network:
            raise Refused("this needs the MQTT transport; switch it on in Settings")
        return self.network

    def lab_request(self, source: str, to: str, kind: str, text: str = "", *, probe: bool = False) -> dict:
        """Communication Lab: one real request over the broker, answered by the other side."""
        with self._lock:
            self._need_network()
            if source == to:
                raise Refused("choose two different identities")
            if kind not in LAB_KINDS:
                raise Refused(f"unknown request {kind}")
            if to == "GS" and kind in ("position", "battery"):
                raise Refused("the ground station has no position or battery")
            # A scout docked and off on purpose is not a link to measure. In the Engineering Lab a
            # powered-off robot stays a measurable failure: the request is sent and times out.
            if self.config.rescue and "R02" in (source, to) and self.supervisor["R02"].info.get("powered") is False:
                raise Refused("Sfaroot is powered off in Jaafar's bay (expected); wake it first")
            entry = {"request_id": str(uuid.uuid4()), "from": source, "to": to, "kind": kind,
                     "outcome": "pending", "rtt_ms": None, "detail": "", "sent_at": utc_now(),
                     "_since": time.perf_counter(), "trace": [], "stopped_at": None}
            self._trace(entry, "created", f"{source} → {to}, {kind}")
            # Registered before the request leaves: on loopback the answer can come back within
            # milliseconds, while this call is still reading the sender's traffic.
            store, limit = (self.probes, 3 * SERIES * len(PROBE_LINKS)) if probe else (self.lab, 100)
            store[entry["request_id"]] = entry
            while len(store) > limit:
                store.popitem(last=False)
            payload = {"request_id": entry["request_id"], "to": to, "kind": kind}
            if text:
                payload["text"] = text[:200]
            if source == "GS":
                runtime = self.supervisor[to]
                message = self._builder.build("sim.lab.request", payload)
                route = topic(self._builder.mission_id, to, "sim.lab.request")
                raw = json.dumps(message).encode()
                if runtime.transport.publish(route, raw):
                    self._trace(entry, "published", "handed to the GS client (QoS 1)")
                else:
                    entry.update(outcome="not_sent", detail="the GS client is not connected", stopped_at="sender")
                    self._trace(entry, "not_sent", entry["detail"])
                self._log_message("out", "GS", to, route, message, [], len(raw))
            else:
                runtime = self.supervisor[source]
                try:
                    if not runtime.running:
                        raise Refused(f"{source} process is not running")
                    try:
                        answer = self._guard(runtime, lambda: runtime.request(
                            "lab", request_id=entry["request_id"], to=to, kind=kind, text=text))
                    except ValueError as error:
                        raise Refused(str(error)) from error
                    if not answer:
                        raise Refused(runtime.error or f"{source} process failed")
                except Refused:
                    store.pop(entry["request_id"], None)  # never sent, so never listed
                    raise
                if answer.get("sent") is False:
                    entry.update(outcome="not_sent", detail=f"{source} is not connected to the broker",
                                 stopped_at="sender")
                    self._trace(entry, "not_sent", entry["detail"])
                else:
                    self._trace(entry, "published", f"handed to {source}'s own client (QoS 1)")
                self._receive_from(runtime, answer["transport"]["sent"])
            return self._lab_view(entry)

    def _lab_view(self, entry: dict) -> dict:
        return {k: v for k, v in entry.items() if not k.startswith("_")}

    def _lab_entry(self, request_id: str) -> dict | None:
        return self.lab.get(request_id) or self.probes.get(request_id)

    def _lab_finished(self, request_id: str, outcome: str, rtt_ms: float | None, detail: str) -> None:
        entry = self._lab_entry(request_id)
        if entry and entry["outcome"] == "pending":
            entry.update(outcome=outcome, rtt_ms=rtt_ms, detail=detail)
            if outcome == "timeout":
                entry["stopped_at"] = self._where_stopped(entry)
            self._trace(entry, "completed" if outcome == "answered" else outcome, detail)

    @staticmethod
    def _trace(entry: dict, stage: str, detail: str = "") -> None:
        """One step of a Lab request, only from evidence Core has. Times are Core's clock since creation."""
        entry["trace"].append({"stage": stage, "ms": round((time.perf_counter() - entry["_since"]) * 1000, 1),
                               "detail": detail[:200]})
        # Messages from two robots may reach Core in either order; list steps in protocol order and
        # keep the time each was observed.
        entry["trace"].sort(key=lambda step: TRACE_ORDER.get(step["stage"], 9))

    @staticmethod
    def _where_stopped(entry: dict) -> str:
        seen = {step["stage"] for step in entry["trace"]}
        if "response_received" in seen:
            return "result"  # the sender had its answer; only its report to GS is missing
        if "destination_answered" in seen or "destination_refused" in seen:
            return "response"  # the answer was on the broker but the sender never confirmed it
        if "seen_on_broker" in seen or entry["from"] == "GS":
            return "destination"  # the request was out; no answer was seen
        return "request"  # not even the request was seen on the broker

    def _trace_message(self, direction: str, source: str, message: dict, errors: list[str]) -> None:
        payload = message.get("payload") if isinstance(message.get("payload"), dict) else {}
        request_id, kind = payload.get("request_id"), message.get("type")
        if not isinstance(request_id, str) or not str(kind).startswith("sim.lab."):
            return
        entry = self._lab_entry(request_id)
        if not entry:
            return
        if errors:
            self._trace(entry, "validation_error", f"{kind} from {source}: {errors[0]}")
        elif kind == "sim.lab.request" and direction == "peer":
            self._trace(entry, "seen_on_broker", "the request passed the broker (seen by Core's own subscription)")
        elif kind == "sim.lab.response":
            if payload.get("ok"):
                self._trace(entry, "destination_answered", f"{source} received the request and answered")
            else:
                self._trace(entry, "destination_refused", f"{source}: {payload.get('reason') or 'refused'}")
            if payload.get("to") == "GS":
                self._trace(entry, "response_received", "GS received the answer")
        elif kind == "sim.lab.result" and payload.get("outcome") == "answered":
            self._trace(entry, "response_received", f"{source} received the answer, {payload.get('rtt_ms')} ms")

    def _expire_lab(self) -> None:
        now = time.perf_counter()
        for entry in [*self.lab.values(), *self.probes.values()]:
            # Robots time out their own requests and report it; this is the backstop.
            limit = LAB_TIMEOUT_S if entry["from"] == "GS" else LAB_TIMEOUT_S * 2
            if entry["outcome"] == "pending" and now - entry["_since"] > limit:
                self._lab_finished(entry["request_id"], "timeout", None, f"no answer within {limit:.0f} s")

    def _answer_lab(self, runtime: RobotRuntime, request: dict) -> None:
        """A robot asked the ground station something."""
        payload = request["payload"]
        data, ok, reason = {}, True, None
        if payload["kind"] == "status":
            data = {"run_state": self.run_state, "sim_time_s": self.sim_time}
        elif payload["kind"] == "notify":
            data = {"received": payload.get("text", "")}
            self._event("ROBOT_NOTIFICATION", "info", f"from {request['sender_id']}: {payload.get('text', '')[:160]}",
                        origin=request["sender_id"])
        elif payload["kind"] != "ping":
            ok, reason = False, "the ground station has no position or battery"
        message = self._builder.build("sim.lab.response", {
            "request_id": payload["request_id"], "to": request["sender_id"], "kind": payload["kind"],
            "ok": ok, "reason": reason, "data": data})
        route = topic(self._builder.mission_id, "GS", "sim.lab.response")
        raw = json.dumps(message).encode()
        runtime.transport.publish(route, raw)
        self._log_message("out", "GS", request["sender_id"], route, message, [], len(raw))

    def assign_scout(self, waypoints: list[dict], plan_id: str | None = None) -> dict:
        """Ask Jaafar to give Sfaroot a waypoint mission. The order travels R01 → broker → R02."""
        with self._lock:
            self._need_network()
            runtime = self.supervisor["R01"]
            if not runtime.running:
                raise Refused("R01 process is not running")
            plan_id = plan_id or str(uuid.uuid4())
            try:
                answer = self._guard(runtime, lambda: runtime.request(
                    "assign", robot="R02", plan_id=plan_id, waypoints=waypoints))
            except ValueError as error:
                raise Refused(str(error)) from error
            if not answer:
                raise Refused(runtime.error or "R01 process failed")
            self._receive_from(runtime, answer["transport"]["sent"])
            if not answer["sent"]:
                raise Refused(answer["detail"])
            self.experiment["interventions"] += 1
            self._open_history({"plan_id": plan_id, "waypoints": waypoints}, "R02", "R01", answer["command_id"])
            return {"plan_id": plan_id, "command_id": answer["command_id"]}

    def broker_control(self, action: str) -> dict:
        """Start or stop ATHAR's own broker process. Never touches any other broker or service."""
        with self._lock:
            link = self._need_network()
            if action in ("stop", "restart"):
                link.broker.stop()
                self._event("BROKER_STOPPED", "warning", "ATHAR broker stopped by the operator")
            if action in ("start", "restart"):
                if not link.broker.start():
                    raise Refused(link.broker.detail)
                self._event("BROKER_STARTED", "info", f"ATHAR broker started, pid {link.broker.pid}")
            return link.broker.info()

    # ======================== network monitoring and faults (ATH-103) ==========
    def set_probing(self, enabled: bool, period_s: float = 1.0) -> None:
        with self._lock:
            if enabled:
                self._need_network()
            self.probing, self.probe_period_s = enabled, period_s
            self._event("PROBING", "info", f"link probes {'every %g s' % period_s if enabled else 'stopped'}")

    def monitor_tick(self, now: float) -> None:
        """Once a second: throughput sample; and, if probing is on, one ping per link."""
        if not self.network:
            return
        if now - self._monitor_at >= MONITOR_PERIOD_S:
            self._monitor_at = now
            self.throughput.append({"t": now, "ts": utc_now(), **{
                robot_id: {"messages": e.status().received, "bytes": e.bytes_received}
                for robot_id, e in self.network.endpoints.items()}})
        if self.probing and now - self._probe_at >= self.probe_period_s:
            self._probe_at = now
            for source, to in PROBE_LINKS:
                if self._link_off(source, to):
                    continue  # suspended: a docked, powered-off scout is not a failed link
                try:
                    self.lab_request(source, to, "ping", probe=True)
                except Refused:
                    pass

    def _link_off(self, source: str, to: str) -> str | None:
        """Why a link is not applicable now, or None: only a scout docked and off on purpose."""
        if self.config.rescue and "R02" in (source, to) and self.supervisor["R02"].info.get("powered") is False:
            return "Sfaroot is powered off in Jaafar's bay (expected)"
        return None

    def set_faults(self, robot_id: str, values: dict) -> dict:
        """Application-level faults inside one robot's MQTT client. See communication/faults.py."""
        with self._lock:
            self._need_network()
            runtime = self.supervisor[robot_id]
            if not runtime.running:
                raise Refused(f"{robot_id} process is not running")
            try:
                answer = self._guard(runtime, lambda: runtime.request("faults", values=values))
            except (ValueError, TypeError) as error:
                raise Refused(str(error)) from error
            if not answer:
                raise Refused(runtime.error or "robot process failed")
            faults = answer["faults"]
            self.experiment["interventions"] += 1
            described = ", ".join(f"{k} {v:g}" for k, v in values.items() if k != "link_down" and v)
            self._event("FAULTS_SET", "warning" if faults["active"] else "info",
                        f"{robot_id}: " + ("link cut" if values.get("link_down") else described or "all faults cleared"))
            return faults

    def _monitor_view(self) -> dict:
        links = []
        for source, to in PROBE_LINKS:
            entries = [e for e in self.probes.values() if e["from"] == source and e["to"] == to][-SERIES:]
            done = [e for e in entries if e["outcome"] != "pending"]
            rtts = [e["rtt_ms"] for e in done if e["rtt_ms"] is not None]
            ordered = sorted(rtts)
            jitter = (sum(abs(a - b) for a, b in zip(rtts, rtts[1:])) / (len(rtts) - 1)) if len(rtts) > 1 else None
            links.append({
                "link": f"{source}→{to}", "not_applicable": self._link_off(source, to),
                "probes": len(done), "answered": len(rtts),
                "unanswered": len(done) - len(rtts),
                "unanswered_pct": round(100 * (len(done) - len(rtts)) / len(done), 1) if done else None,
                "last_ms": rtts[-1] if rtts else None, "min_ms": ordered[0] if ordered else None,
                "avg_ms": round(sum(rtts) / len(rtts), 3) if rtts else None,
                "p95_ms": ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))] if ordered else None,
                "max_ms": ordered[-1] if ordered else None,
                "jitter_ms": round(jitter, 3) if jitter is not None else None,
                "series": [[e["sent_at"], e["rtt_ms"]] for e in done][-120:],
            })
        rates = []
        samples = list(self.throughput)
        for a, b in zip(samples, samples[1:]):
            span = b["t"] - a["t"]
            rates.append({"ts": b["ts"], **{r: {"messages_per_s": round((b[r]["messages"] - a[r]["messages"]) / span, 2),
                                                 "bytes_per_s": round((b[r]["bytes"] - a[r]["bytes"]) / span, 1)}
                                             for r in ROBOTS}})
        return {"probing": self.probing, "period_s": self.probe_period_s, "links": links,
                "throughput": rates[-120:],
                "faults": {r: self.supervisor[r].info.get("faults") for r in ROBOTS}}

    def network_view(self) -> dict:
        link = self.network
        clients = []
        for identity in ("GS", *ROBOTS):
            presence = self.presence.get(identity, {})
            if identity == "GS":
                connected = link.client.status().connected if link else None
            else:
                runtime = self.supervisor[identity]
                connected = runtime.info.get("transport", {}).get("connected") if link and runtime.running else None
            off = identity != "GS" and self.supervisor[identity].info.get("powered") is False
            clients.append({"identity": identity, "client_id": f"athar-{identity.lower()}",
                            "expected_off": off and identity == "R02" and self.config.rescue,
                            "powered_off": off,
                            "username": f"athar-{identity.lower()}", "connected": connected,
                            "presence": presence.get("online"), "presence_reason": presence.get("reason"),
                            "presence_at": presence.get("at")})
        lab = [self._lab_view(e) for e in self.lab.values()]
        summary = {}
        for entry in lab:
            key = f"{entry['from']}→{entry['to']}"
            row = summary.setdefault(key, {"pair": key, "sent": 0, "answered": 0, "timeout": 0, "rtts": []})
            row["sent"] += 1
            row["answered"] += entry["outcome"] == "answered"
            row["timeout"] += entry["outcome"] == "timeout"
            if entry["rtt_ms"] is not None:
                row["rtts"].append(entry["rtt_ms"])
        for row in summary.values():
            rtts = row.pop("rtts")
            row.update(last_ms=rtts[-1] if rtts else None, min_ms=min(rtts) if rtts else None,
                       avg_ms=round(sum(rtts) / len(rtts), 3) if rtts else None,
                       max_ms=max(rtts) if rtts else None)
        r01 = self.supervisor["R01"].info
        return {
            "requested": self.preferences.transport, "active": self.transport_name,
            **(link.info() if link else {"broker": self.broker_failure, "gs_client": None, "sys": {}}),
            "clients": clients, "lab": lab[-40:], "lab_summary": list(summary.values()),
            "assignment": r01.get("assignment"),
            "history": list(reversed(self.mission_history.values())),
            "peers": {r: self.supervisor[r].info.get("peers", []) for r in ROBOTS},
            "late_commands": {r: self.supervisor[r].info.get("late_commands", 0) for r in ROBOTS},
            "monitor": self._monitor_view(),
        }

    def _run_engine(self) -> None:
        last = time.monotonic()
        while not self._stopping.wait(ENGINE_PERIOD_S):
            now = time.monotonic()
            elapsed, last = now - last, now
            self._engine_beat = now
            try:
                with self._lock:
                    self._check_processes()
                    self._receive()
                    self._expire_commands()
                    self._expire_lab()
                    self.monitor_tick(now)
                    if self.run_state == "running":
                        self._budget += elapsed * self.speed / self.config.dt_s
                        ticks = min(int(self._budget), MAX_TICKS_PER_BATCH)
                        # Time that could not be simulated is dropped, not caught up in a burst.
                        self._budget = min(self._budget - ticks, 1.0)
                        self._advance(ticks)
                    elif now - self._status_at > 1.0:
                        # Paused: no steps, so ask for the robots' own status to keep it current.
                        self._status_at = now
                        for runtime in self.supervisor.running():
                            self._guard(runtime, lambda: runtime.request("status"))
            except Exception as error:
                log.exception("engine error")
                with self._lock:
                    self.run_state = "paused"
                    self._error("ENGINE_ERROR", f"{type(error).__name__}: {error}")

    # ======================== simulation clock ==============================
    @property
    def sim_time(self) -> float:
        return round(self.tick * self.config.dt_s, 6)

    @property
    def _last_tick(self) -> int | None:
        return round(self.config.duration_s / self.config.dt_s) if self.config.duration_s else None

    def run(self) -> None:
        with self._lock:
            if self.run_state == "finished":
                raise Refused("the experiment has finished; reset it to run again")
            if self.run_state != "running":
                resumed = self.run_state == "paused"
                self.run_state, self._budget = "running", 0.0
                self._event("SIM_RESUMED" if resumed else "SIM_STARTED", "info",
                            f"{self.scenario.title} at {self.speed}x")

    def pause(self) -> None:
        with self._lock:
            if self.run_state == "running":
                self.run_state = "paused"
                self._event("SIM_PAUSED", "info", f"at {self.sim_time:.2f} s")

    def step(self, ticks: int = 1) -> None:
        with self._lock:
            if self.run_state == "running":
                raise Refused("pause the simulation before stepping")
            if self.run_state == "finished":
                raise Refused("the experiment has finished; reset it to run again")
            self.run_state = "paused"
            self._advance(ticks)

    def advance(self, seconds: float) -> None:
        """Run as fast as possible. Used by tests and headless runs."""
        with self._lock:
            self._advance(round(seconds / self.config.dt_s))

    def set_speed(self, speed: float) -> None:
        with self._lock:
            if not SPEEDS[0] <= speed <= SPEEDS[1]:
                raise Refused(f"speed must be between {SPEEDS[0]}x and {SPEEDS[1]}x")
            self.speed = speed
            self._event("SIM_SPEED", "info", f"{speed}x")

    def _advance(self, ticks: int) -> None:
        """Step both robots together. Batches end exactly where a scripted command is due."""
        while ticks > 0 and self.run_state != "finished":
            self._run_due_script()
            batch = min(ticks, RESCUE_TICKS_PER_BATCH if self.config.rescue else MAX_TICKS_PER_BATCH)
            if self._script:
                batch = min(batch, self._due_tick(self._script[0]) - self.tick)
            if self._last_tick is not None:
                batch = min(batch, self._last_tick - self.tick)
            if batch > 0:
                self._step_robots(batch)
                self.tick += batch
                ticks -= batch
                self._receive_all_sent()
            if self._last_tick is not None and self.tick >= self._last_tick:
                self.run_state = "finished"
                self._archive()
                self._event("SIM_FINISHED", "info", f"duration of {self.config.duration_s} s reached")

    def _step_robots(self, ticks: int) -> None:
        waiting: list[RobotRuntime] = []
        worlds = {}
        r01, r02 = self.supervisor["R01"], self.supervisor["R02"]
        if self.config.rescue and r01.running and r02.running:
            worlds["R01"], worlds["R02"] = dock.world(self.config, self.sortie_faults, r01.info, r02.info)
        for runtime in self.supervisor.running():
            try:
                runtime.send("step", ticks=ticks, world=worlds.get(runtime.robot_id),
                             commands_sent=runtime.transport.status().sent)
                waiting.append(runtime)
            except RuntimeFailure as failure:
                self._runtime_failed(runtime, failure)
        for runtime in waiting:
            self._guard(runtime, runtime.reply)

    def _due_tick(self, step) -> int:
        return round(step.at_s / self.config.dt_s)

    def _run_due_script(self) -> None:
        while self._script and self._due_tick(self._script[0]) <= self.tick:
            step = self._script.pop(0)
            if step.command.startswith("POWER_"):
                self.set_power(step.robot, step.command == "POWER_ON", origin="scenario")
            elif step.command == "SCOUT_SORTIE":
                self._scripted_sortie(dict(step.params))
            else:
                self.send_command(step.robot, step.command, dict(step.params), origin="scenario")

    # ======================== scout sortie (ATH-401) ========================
    def sortie_action(self, action: str, params: dict | None = None) -> dict:
        """An operator request for the sortie. Jaafar decides and acts; Core only passes it on."""
        with self._lock:
            if action not in SORTIE_ACTIONS:
                raise Refused(f"unknown sortie action {action}")
            if not self.config.rescue:
                raise Refused("the scout sortie exists only in the Operational Rescue profile")
            self._need_network()
            runtime = self.supervisor["R01"]
            if not runtime.running or not runtime.info.get("powered"):
                raise Refused("Jaafar is not running")
            try:
                answer = self._guard(runtime, lambda: runtime.request("sortie", action=action, params=params or {}))
            except ValueError as error:
                raise Refused(str(error)) from error
            if not answer:
                raise Refused(runtime.error or "R01 process failed")
            self._receive_from(runtime)
            self.experiment["interventions"] += 1
            return answer["sortie"]

    def set_sortie_faults(self, faults: SortieFaults) -> dict:
        with self._lock:
            self.sortie_faults = faults
            scout = self.supervisor["R02"]
            if self.config.rescue and scout.running:  # now, not at the next step: a command may arrive first
                self._guard(scout, lambda: scout.request("sortie_faults", faults=faults.model_dump()))
            on = [name for name, value in faults.model_dump().items() if value]
            self._event("SORTIE_FAULTS", "warning" if on else "info",
                        "simulated: " + (", ".join(on) if on else "no sortie faults"))
            return faults.model_dump()

    def _scripted_sortie(self, params: dict) -> None:
        trigger = {"narrow_passage": "narrow passage ahead of Jaafar",
                   "difficult_area": "area too difficult for Jaafar"}.get(params.get("trigger"), "scenario request")
        self._event("SIMULATED_TRIGGER", "info", f"simulated {trigger}: Jaafar requests a scout sortie")
        try:
            if params.get("waypoints"):
                self.sortie_action("prepare", {"waypoints": params["waypoints"], "auto_deploy": True})
            self.sortie_action("wake", {"trigger": f"simulated {trigger}"})
        except Refused as refusal:
            self._event("SORTIE_NOT_STARTED", "warning", str(refusal))

    def sortie_view(self) -> dict | None:
        """The sortie as Jaafar reports it over the network, and where a docked Sfaroot is drawn."""
        if not self.config.rescue:
            return None
        record = self.records["R01"]
        detail, contract = record.payload("sim.sortie"), record.payload("state.sortie")
        docked_pose = None
        if detail and detail["lock"] == "engaged" and (pose := record.payload("telemetry.pose")):
            p = pose["pose"]  # derived from Jaafar's own telemetry, not from the scout
            docked_pose = {"x_m": p["x_m"], "y_m": p["y_m"], "yaw_rad": p["yaw_rad"]}
        return {"profile": "operational_rescue", "report": detail, "contract": contract,
                "report_age_s": record._age("sim.sortie"), "docked_pose": docked_pose,
                "faults": self.sortie_faults.model_dump(), "setup": self.config.sortie.model_dump(exclude={"faults"})}

    # ======================== experiments and scenarios =====================
    def scenarios(self) -> list[Scenario]:
        with self._lock:
            found = []
            for scenario in BUILTIN:
                config = self.preferences.apply_to(scenario.config)
                found.append(scenario.model_copy(update={"config": config}))
            for path in sorted(self._scenario_folder.glob("*.json")):
                try:
                    found.append(Scenario.model_validate_json(path.read_text(encoding="utf-8")))
                except (OSError, ValueError):
                    log.warning("ignored invalid scenario file %s", path.name)
            return found

    @property
    def _scenario_folder(self):
        return self.deployment.data_dir / "scenarios"

    def save_scenario(self, title: str, description: str, config: SimConfig) -> Scenario:
        with self._lock:
            slug = "".join(c if c.isascii() and c.isalnum() else "-" for c in title.lower())
            scenario = Scenario(id=f"custom-{slug.strip('-')[:30] or 'scenario'}-{uuid.uuid4().hex[:4]}",
                                title=title, description=description, config=config, builtin=False)
            self._scenario_folder.mkdir(parents=True, exist_ok=True)
            (self._scenario_folder / f"{scenario.id}.json").write_text(
                scenario.model_dump_json(indent=2), encoding="utf-8")
            self._event("SCENARIO_SAVED", "info", title)
            return scenario

    def delete_scenario(self, scenario_id: str) -> None:
        with self._lock:
            match = next((s for s in self.scenarios() if s.id == scenario_id and not s.builtin), None)
            if not match:
                raise KeyError(scenario_id)
            (self._scenario_folder / f"{match.id}.json").unlink()

    # ======================== maps (ATH-501, ATH-503) ========================
    def environment_view(self) -> dict | None:
        e = self.config.environment
        if not e.map_id:
            return None
        entry = self.maps.entry(e.map_id)
        return {"map_id": e.map_id, "name": entry["name"], "knowledge": e.knowledge, "revision": entry["revision"],
                "width_m": entry["width_m"], "height_m": entry["height_m"], "scale": entry["scale"],
                "source": entry["source"], "safety_margin_m": e.safety_margin_m,
                "footprints_m": {r: self.config.radius(r) for r in ROBOTS}}

    def map_geometry(self, map_id: str) -> dict:
        """What the dashboard draws: walls, openings, rooms and obstacles. Never the ground-truth
        entities (people, hazards); those are for the simulator and the evaluation only."""
        return self.maps.load(map_id).to_dict(ground_truth=False)

    def insert_map(self, map_id: str, knowledge: str = "known") -> dict:
        """Load a validated map as a new experiment. Refused while anything is in progress, so an
        active mission is never reset silently."""
        with self._lock:
            try:
                entry = self.maps.entry(map_id)
            except LookupError as error:
                raise Refused(str(error)) from error
            if not entry["ready"]:
                raise Refused(f"{entry['name']} is not navigation-ready: {'; '.join(entry['problems'])}")
            if self.run_state == "running":
                raise Refused("pause the simulation before inserting a map")
            if any(r["status"] in ("accepted", "running", "paused") for r in self.mission_history.values()):
                raise Refused("a mission is still open; cancel it or start a new experiment first")
            report = (self.supervisor["R01"].info.get("sortie") or {})
            if report.get("state") not in (None, "DOCKED_OFF"):
                raise Refused(f"the scout sortie is {report['state']}; close it before changing the map")
            env = self.maps.load(map_id)
            start = env.start
            base = self.scenario.config
            robots = {r: s.model_copy() for r, s in base.robots.items()}
            heading = math.degrees(start.get("yaw", 0.0))
            robots["R01"] = robots["R01"].model_copy(update={"x_m": start["x"], "y_m": start["y"], "heading_deg": heading})
            r02 = self._free_spot(env, (start["x"], start["y"])) if not base.rescue else (start["x"], start["y"])
            robots["R02"] = robots["R02"].model_copy(update={"x_m": r02[0], "y_m": r02[1], "heading_deg": heading})
            config = base.model_copy(update={
                "area_width_m": max(2.0, env.width), "area_height_m": max(2.0, env.height), "robots": robots,
                "script": [], "environment": base.environment.model_copy(update={"map_id": map_id,
                                                                                  "knowledge": knowledge})})
            config = SimConfig.model_validate(config.model_dump())
            self.scenario = self.scenario.model_copy(update={"title": entry["name"]})
            self.config = config
            self._begin(f"{entry['name']} ({'known map' if knowledge == 'known' else 'unknown environment'})")
            self._event("MAP_LOADED", "info", f"{entry['name']} loaded ({entry['width_m']} x {entry['height_m']} m, "
                                              f"{'known map' if knowledge == 'known' else 'unknown environment'})")
            return self.environment_view()

    def _new_exploration(self):
        if not self.config.environment.map_id:
            return None
        env = self.maps.load(self.config.environment.map_id)
        r01 = self.config.robots["R01"]
        return ExplorationView(env, {r: self.config.radius(r) for r in ROBOTS}, (r01.x_m, r01.y_m))

    def exploration_view(self) -> dict | None:
        if not self.exploration:
            return None
        g = self.exploration.truth
        return {"evaluation": self.exploration.evaluation(),
                "bounds": [round(g.origin[0], 4), round(g.origin[1], 4),
                           round(g.origin[0] + g.shape[1] * g.resolution, 4), round(g.origin[1] + g.shape[0] * g.resolution, 4)],
                "autonomy": self.records["R01"].payload("sim.autonomy"),
                "versions": dict(self.exploration.updates),
                "label": "Simulated exploration and mapping with known poses; not SLAM. "
                         "Evaluation compares with the simulator's ground truth."}

    # ---- adaptive communication (ATH-603) ---------------------------------------------------
    LINK_PROFILES = ("OFF", "HIGH", "MEDIUM", "LOW", "AUTO")

    def set_link_profile(self, profile: str) -> dict:
        """A network simulation control: the capacity each robot's sending is shaped to. The robots'
        own edge engines decide what media to send; they are not told this value."""
        if profile not in self.LINK_PROFILES:
            raise Refused(f"unknown link profile {profile}")
        with self._lock:
            self.link_profile = profile
            self._apply_link_profile()
            self._event("LINK_PROFILE_SET", "info", f"simulated link capacity: {profile}"
                        + ("" if profile == "OFF" else " (network simulation control, not a radio measurement)"))
            return self.comms_view()

    def _apply_link_profile(self) -> None:
        for runtime in self.supervisor.running():
            self._guard(runtime, lambda r=runtime: r.request("link_profile", profile=self.link_profile))

    def _take_frame(self, robot_id: str, message: dict) -> None:
        import base64
        p = message["payload"]
        try:
            jpeg = base64.b64decode(p["data"], validate=True)
        except ValueError:
            jpeg = b""
        stats = self.frame_stats.setdefault(robot_id, {"frames": 0, "bytes": 0, "by_mode": {}, "by_reason": {}})
        stats["frames"] += 1
        stats["bytes"] += len(jpeg)
        stats["by_mode"][p["mode"]] = stats["by_mode"].get(p["mode"], 0) + 1
        stats["by_reason"][p["reason"]] = stats["by_reason"].get(p["reason"], 0) + 1
        meta = {k: v for k, v in p.items() if k != "data"}
        meta["age_on_arrival_s"] = round(max(0.0, self.sim_time - p["captured_at_s"]), 3)
        self.frames[robot_id] = {"jpeg": jpeg, "meta": meta}
        message["payload"] = {**meta, "data": f"<{len(jpeg)} bytes of JPEG, kept once by ATHAR Core>"}

    def frame(self, robot_id: str) -> bytes | None:
        entry = self.frames.get(robot_id)
        return entry["jpeg"] if entry else None

    def comms_view(self) -> dict:
        robots = {}
        for r in ROBOTS:
            robots[r] = {"edge": self.records[r].payload("sim.edge"), "frames": self.frame_stats.get(r),
                         "last_frame": (self.frames.get(r) or {}).get("meta")}
        return {"profile": self.link_profile, "robots": robots,
                "label": "LOW / MEDIUM / HIGH / AUTO set a simulated link capacity in ATHAR's own sending path "
                         "(network simulation). Each robot's edge engine chooses its media from what it measures."}

    EXPLORATION_SAVE_S = 15.0
    FINAL = ("COMPLETED", "INCOMPLETE", "ABORTED")

    def _track_exploration(self, report: dict) -> None:
        """The persistent record of one LOCAL autonomy run (ATH-402): saved when its state changes,
        every EXPLORATION_SAVE_S of simulated time, and when it ends."""
        record = self._exploration
        if record["state"] in self.FINAL:
            return
        changed = report["state"] != record["state"]
        if not changed and report["sim_time_s"] - self._exploration_saved_at < self.EXPLORATION_SAVE_S:
            return
        self._exploration_saved_at = report["sim_time_s"]
        layers = (self.exploration.evaluation()["layers"] if self.exploration else {})
        entries = self.semantic.fused() if getattr(self, "semantic", None) else []
        people = [e for e in entries if e["class"] == "person"]
        sortie = (self.records["R01"].payload("sim.sortie") or {})
        record.update({
            "state": report["state"], "reason": report["reason"], "updated_at": utc_now(),
            "sim_time_s": report["sim_time_s"], "coverage_m2_jaafar_map": report["coverage_m2"],
            "coverage_pct_jaafar": (layers.get("R01") or {}).get("coverage_pct"),
            "coverage_pct_sfaroot": (layers.get("R02") or {}).get("coverage_pct"),
            "coverage_pct_combined": (layers.get("combined") or {}).get("coverage_pct"),
            "free_marked_wrongly": (layers.get("combined") or {}).get("free_marked_wrongly"),
            "sortie_used": any(d["decision"] == "DEPLOY_SCOUT" for d in report["decisions"]),
            "sortie_state": sortie.get("state"), "rendezvous_version": (report["rendezvous"] or {}).get("version"),
            "rendezvous": report["rendezvous"], "decision_log": report["decisions"],
            "decisions": [d["decision"] for d in report["decisions"]],
            "possible_persons": sum(1 for e in people if e["status"] == "observed"),
            "confirmed_victims": sum(1 for e in people if (e.get("review") or {}).get("verdict") == "confirmed"),
            "rejected": sum(1 for e in entries if (e.get("review") or {}).get("verdict") == "rejected"),
            "semantic_entries": [{k: e[k] for k in ("id", "class", "label", "status", "source", "x_m", "y_m", "observers")}
                                 for e in entries],
            "link_profile": self.link_profile,
            "frames": {r: dict(s) for r, s in self.frame_stats.items()},
            "evaluation_note": "coverage and accuracy are the engineer's evaluation against the simulator's ground truth",
        })
        self._persist("explorations", record["exploration_id"], record)
        if record["state"] in self.FINAL and self.exploration:
            # the discovered map as it was at the end: saved once, so the report never changes
            path = self.reports_dir / f"{record['exploration_id']}-map.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.write_bytes(self.exploration.png("combined", False))

    def scene3d(self, source: str) -> dict:
        """ATH-404 Mode A: the inserted map's own geometry, or what the robots discovered."""
        with self._lock:
            if not self.config.environment.map_id:
                raise Refused("insert a map first: the 3D view extrudes an environment")
            env = self.maps.load(self.config.environment.map_id)
            if source == "plan":
                return model3d.from_plan(env)
            if source == "discovered":
                if not self.exploration:
                    raise Refused("nothing discovered yet")
                return model3d.from_discovered(env, self.exploration.combined())
            raise Refused(model3d.NO_MEASURED_SOURCE)

    REPORT_FORMATS = {"json": "application/json", "csv": "text/csv; charset=utf-8",
                      "html": "text/html; charset=utf-8", "pdf": "application/pdf"}

    def report(self, exploration_id: str, fmt: str, lang: str) -> tuple[bytes, str]:
        """One exploration run's report (ATH-403), built only from what was saved."""
        if fmt not in self.REPORT_FORMATS or lang not in ("en", "ar"):
            raise Refused("format must be json, csv, html or pdf and language en or ar")
        with self._lock:
            record = next((r for r in self.archive.all("explorations") if r["exploration_id"] == exploration_id), None)
        if record is None:
            raise Refused(f"no exploration {exploration_id}")
        content = reports.build(record)
        if fmt == "json":
            return reports.to_json(content), self.REPORT_FORMATS[fmt]
        if fmt == "csv":
            return reports.to_csv(content), self.REPORT_FORMATS[fmt]
        png = self.reports_dir / f"{exploration_id}-map.png"
        page = reports.to_html(content, lang, png.read_bytes() if png.exists() else None)
        if fmt == "html":
            return page.encode("utf-8"), self.REPORT_FORMATS[fmt]
        try:
            return reports.to_pdf(page), self.REPORT_FORMATS[fmt]
        except RuntimeError as error:
            raise Refused(str(error)) from error

    def semantic_view(self) -> dict | None:
        if not getattr(self, "semantic", None):
            return None
        raw = {r: (self.supervisor[r].info.get("semantic") or {}).get("raw_bytes") for r in ROBOTS}
        return self.semantic.view(raw)

    def review_semantic(self, entry_id: str, verdict: str | None) -> dict:
        """The operator's verdict on a semantic entry: only this can confirm a victim."""
        with self._lock:
            try:
                entry = self.semantic.review(entry_id, verdict, utc_now())
            except KeyError as error:
                raise Refused(f"no semantic entry {entry_id}") from error
            self._event("SEMANTIC_REVIEWED", "info", f"{entry_id} ({entry['class']}): {verdict or 'review cleared'} by operator")
            self._review_into_exploration()
            return entry

    def _review_into_exploration(self) -> None:
        """An operator's verdict belongs in the run's saved record, even after the run ended."""
        record = getattr(self, "_exploration", None)
        if not record:
            return
        entries = self.semantic.fused()
        people = [e for e in entries if e["class"] == "person"]
        record.update({
            "possible_persons": sum(1 for e in people if e["status"] == "observed"),
            "confirmed_victims": sum(1 for e in people if (e.get("review") or {}).get("verdict") == "confirmed"),
            "rejected": sum(1 for e in entries if (e.get("review") or {}).get("verdict") == "rejected"),
            "semantic_entries": [{k: e[k] for k in ("id", "class", "label", "status", "source", "x_m", "y_m", "observers")}
                                 for e in entries],
            "updated_at": utc_now()})
        self._persist("explorations", record["exploration_id"], record)

    def start_autonomy(self, deploy_scout: bool = True) -> dict:
        """LOCAL autonomy: Jaafar explores the whole map with its own sensor and map, and decides
        itself whether to deploy Sfaroot. It is a mission like any other: pause, resume, cancel and
        STOP ALL apply. `deploy_scout` False keeps Sfaroot in the bay (Jaafar-only runs)."""
        with self._lock:
            if not self.config.environment.map_id:
                raise Refused("insert a map first: LOCAL autonomy needs an environment")
            reported = self.records["R01"].payload("telemetry.pose")
            if not reported:
                raise Refused("Jaafar's position is not known yet; run the simulation for a moment")
            pose = reported["pose"]
        plan_id = str(uuid.uuid4())
        with self._lock:
            env = self.environment_view() or {}
            self._exploration = {
                "exploration_id": plan_id, "experiment_id": self.experiment["id"], "map_id": env.get("map_id"),
                "map_name": env.get("name"), "knowledge": env.get("knowledge"), "deploy_scout": deploy_scout,
                "link_profile": self.link_profile, "state": "STARTING", "reason": "", "started_at": utc_now(),
                "updated_at": utc_now(), "sim_time_s": self.sim_time}
            self._exploration_saved_at = -1e9
            self._persist("explorations", plan_id, self._exploration)
        return self.send_command("R01", "MISSION_START", {
            "plan_id": plan_id, "replace": False,
            "waypoints": [{"waypoint_id": "EXPLORE", "x_m": round(pose["x_m"], 3), "y_m": round(pose["y_m"], 3),
                           "explore": {"radius_m": None, "deploy_scout": deploy_scout}}]}, origin="autonomy")

    def _free_spot(self, env, near: tuple[float, float]) -> tuple[float, float]:
        world = World(env)
        r02 = self.config.radius("R02") + 0.1
        for dx, dy in ((0, -0.8), (0, 0.8), (-0.8, 0), (0.8, 0), (0.8, 0.8), (-0.8, -0.8), (0.8, -0.8), (-0.8, 0.8)):
            x, y = near[0] + dx, near[1] + dy
            if world.fits(x, y, r02):
                return x, y
        raise Refused("no free place for Sfaroot next to Jaafar's start")

    def new_experiment(self, scenario_id: str, config: SimConfig | None = None) -> None:
        """Reset both robots and start a fresh, empty experiment in the `ready` state."""
        with self._lock:
            scenario = next((s for s in self.scenarios() if s.id == scenario_id), None)
            if not scenario:
                raise KeyError(scenario_id)
            self.scenario = scenario
            self.config = config or scenario.config
            self._begin(f"{scenario.title}{' (edited)' if config and config != scenario.config else ''}")

    def reset(self) -> None:
        """Repeat the current experiment from its initial conditions."""
        with self._lock:
            self._begin(self.experiment["title"])

    def _begin(self, title: str) -> None:
        if self.tick and self.run_state != "finished":
            self._archive()
        if self.recorder.active:
            self.recorder.stop("experiment ended")
        self._close_commands("cancelled", "superseded", "experiment reset")
        for record in self.mission_history.values():
            if record["status"] in OPEN_MISSION:
                record.update(status="unknown", finished_at=utc_now(),
                              reason="experiment reset before the robot reported an end")
        self._persist_missions()
        self.run_state, self.tick, self._budget = "ready", 0, 0.0
        self.exploration = self._new_exploration()
        self.frames, self.frame_stats = {}, {}
        self._apply_link_profile()
        env = self.maps.load(self.config.environment.map_id) if self.config.environment.map_id else None
        self.semantic = SemanticView(env.entities if env else ())
        self.sortie_faults = self.config.sortie.faults
        self._script = sorted(self.config.script, key=lambda s: s.at_s)
        now = datetime.now(timezone.utc)
        self.experiment = {
            "id": f"EXP-{now:%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}", "title": title,
            "scenario_id": self.scenario.id, "created_at": utc_now(), "interventions": 0,
            "mission_id": self.preferences.mission_id, "config": self.config.model_dump(),
        }
        for record in self.records.values():
            record.clear()
        for runtime in self.supervisor.running():
            self._reset_robot(runtime)
        self._event("EXPERIMENT_CREATED", "info", f"{self.experiment['id']}: {title}")
        if self.preferences.auto_record:
            self.start_recording()

    def _reset_robot(self, runtime: RobotRuntime) -> None:
        answer = self._guard(runtime, lambda: runtime.request(
            "reset", config=self.config.model_dump(), tick=self.tick))
        if answer:
            self.records[runtime.robot_id].adopt_session(answer["session_id"])
            self._receive_from(runtime, answer["transport"]["sent"])

    def _archive(self) -> None:
        self.history.appendleft(entry := {
            "experiment_id": self.experiment["id"], "title": self.experiment["title"],
            "seed": self.config.seed, "sim_time_s": self.sim_time,
            "interventions": self.experiment["interventions"],
            "fingerprints": {robot_id: runtime.info.get("fingerprint") if runtime.running else None
                             for robot_id, runtime in self.supervisor.runtimes.items()},
        })
        self._persist("experiments", entry["experiment_id"], {**entry, "archived_at": utc_now()})

    # ======================== commands ======================================
    def send_command(self, robot_id: str, name: str, params: dict, *,
                     origin: str = "dashboard") -> dict:
        """Build, validate and publish a command. Its status comes from the robot's own ACKs."""
        with self._lock:
            runtime, record = self.supervisor[robot_id], self.records[robot_id]
            command = self._track(robot_id, name, params, origin)
            if not runtime.running:
                return self._set_status(command, "rejected", "unsafe_state", "robot process is not running")
            if not runtime.info.get("powered"):
                return self._set_status(command, "rejected", "unsafe_state", "robot is powered off")
            kind = "command" if name in ("STOP", "DISABLE_MOTORS") else "sim.command"
            message = self._builder.build(
                kind,
                {"command_id": command["id"], "target": robot_id, "name": name, "params": params},
                stream=f"command.{robot_id}", session_id=record.session_id, ttl_ms=COMMAND_TTL_MS)
            if errors := validate(message):
                return self._set_status(command, "rejected", "invalid", errors[0])
            route = topic(self._builder.mission_id, robot_id, "command")
            sent = runtime.transport.publish(route, json.dumps(message).encode(),
                                             expiry_s=COMMAND_TTL_MS / 1000)
            self._log_message("out", "GS", robot_id, route, message, [], len(json.dumps(message)))
            if not sent:
                why = "not connected to the broker" if self.network else "command queue is full"
                return self._set_status(command, "failed", "execution_error", why)
            if name == "MISSION_START":
                self._open_history(params, robot_id, "GS", command["id"])
            return dict(command)

    def stop_all(self) -> list[dict]:
        """Simulator STOP for every robot. This is software, not a physical emergency stop."""
        with self._lock:
            self._event("STOP_ALL", "warning", "simulator stop requested for both robots")
            return [self.send_command(robot_id, "STOP", {}, origin="stop all") for robot_id in ROBOTS]

    def set_power(self, robot_id: str, on: bool, *, origin: str = "dashboard") -> dict:
        """Simulator control, not a robot message: a robot that is off cannot receive messages."""
        with self._lock:
            runtime = self.supervisor[robot_id]
            command = self._track(robot_id, "POWER_ON" if on else "POWER_OFF", {}, origin)
            if not runtime.running:
                return self._set_status(command, "rejected", "unsafe_state", "robot process is not running")
            try:
                answer = self._guard(runtime, lambda: runtime.request("power", on=on))
            except ValueError as error:
                return self._set_status(command, "rejected", "unsafe_state", str(error))
            if not answer:
                return self._set_status(command, "failed", "execution_error", runtime.error)
            self._receive_from(runtime, answer["transport"]["sent"])
            self._event("ROBOT_POWER", "info", f"{robot_id} switched {'on' if on else 'off'}")
            return self._set_status(command, "completed", None, "", by=robot_id)

    def set_overrides(self, robot_id: str, overrides: Overrides) -> None:
        with self._lock:
            runtime = self.supervisor[robot_id]
            if not runtime.running:
                raise Refused("robot process is not running")
            values = overrides.model_dump(exclude_none=True)
            answer = self._guard(runtime, lambda: runtime.request("override", values=values))
            if not answer:
                raise Refused(runtime.error or "robot process failed")
            self.experiment["interventions"] += 1
            self._event("SENSOR_OVERRIDE", "warning" if values else "info",
                        f"{robot_id}: " + (", ".join(f"{k} = {v:g}" for k, v in values.items())
                                         or "all sensors restored"))

    def _track(self, robot_id: str, name: str, params: dict, origin: str) -> dict:
        command = {"id": str(uuid.uuid4()), "robot_id": robot_id, "name": name, "params": params,
                   "origin": origin, "status": "submitted", "reason": None, "detail": "",
                   "decided_by": None, "sim_time_s": self.sim_time,
                   "history": [{"status": "submitted", "ts": utc_now()}]}
        self.commands[command["id"]] = command
        while len(self.commands) > 300:
            self.commands.popitem(last=False)
        command["_sent_at"] = time.monotonic()
        if origin != "scenario":
            self.experiment["interventions"] += 1
        return command

    def _set_status(self, command: dict, status: str, reason: str | None, detail: str,
                    by: str = "core") -> dict:
        """Record a status change. Nothing can follow a terminal status."""
        if command["status"] not in TERMINAL:
            command.update(status=status, reason=reason, detail=detail or command["detail"],
                           decided_by=by)
            command["history"].append({"status": status, "ts": utc_now()})
        return dict(command)

    def _close_commands(self, status: str, reason: str, detail: str, robot_id: str | None = None):
        for command in self.commands.values():
            if robot_id in (None, command["robot_id"]):
                self._set_status(command, status, reason, detail)

    def _expire_commands(self) -> None:
        now = time.monotonic()
        for command in self.commands.values():
            if command["status"] == "submitted" and now - command["_sent_at"] > ACK_TIMEOUT_S:
                self._set_status(command, "failed", "execution_error", "no acknowledgement from the robot")

    # ======================== messages ======================================
    def _receive(self) -> None:
        if self.network:
            self.network.broker.check()
            self.network.pump()
        for runtime in self.supervisor.running():
            self._receive_from(runtime)
        self._confirm_stored()

    def _confirm_stored(self) -> None:
        """Tell Jaafar which of its durable messages the ground station has stored (ATH-303)."""
        runtime = self.supervisor["R01"]
        while self._to_confirm and runtime.running:
            ids = self._to_confirm[:100]
            message = self._builder.build("sim.store.ack", {"receiver": "GS", "msg_ids": ids})
            route = topic(self._builder.mission_id, "GS", "sim.store.ack")
            raw = json.dumps(message).encode()
            if not runtime.transport.publish(route, raw):
                return  # not connected: kept, Jaafar resends and they are confirmed later
            self._to_confirm = self._to_confirm[100:]
            self._log_message("out", "GS", "R01", route, message, [], len(raw))

    def _persist(self, table: str, key: str, body: dict) -> None:
        """Write a history row only when it changed."""
        text = json.dumps(body, sort_keys=True)
        if self._saved.get(f"{table}:{key}") != text:
            self.archive.put(table, key, body)
            self._saved[f"{table}:{key}"] = text

    def _persist_missions(self) -> None:
        for plan_id, record in self.mission_history.items():
            self._persist("missions", plan_id, record)

    def history_rows(self, table: str) -> list[dict]:
        with self._lock:
            return self.archive.all(table)

    def history_csv(self, table: str) -> list[str]:
        with self._lock:
            return list(self.archive.csv(table))

    def history_view(self) -> dict:
        with self._lock:
            return {"missions": self.archive.latest("missions", 200), "sorties": self.archive.latest("sorties", 100),
                    "experiments": self.archive.latest("experiments", 100),
                    "explorations": self.archive.latest("explorations", 100),
                    "counts": {t: self.archive.count(t) for t in ("missions", "sorties", "experiments", "explorations")},
                    "gs_inbox": self.gs_inbox.stats(), "file": str(self.archive.path)}

    def _receive_all_sent(self) -> None:
        for runtime in self.supervisor.running():
            self._receive_from(runtime, runtime.info["transport"]["sent"])

    def _receive_from(self, runtime: RobotRuntime, expected: int = 0) -> None:
        """Read what is waiting; with `expected`, also wait for messages known to be on the way.

        Only over local IPC, where nothing is lost. Over MQTT a message counted as sent may be lost
        (QoS 0, injected faults) or delayed, so the count would never be reached and every call would
        stall for the whole deadline; the network pump delivers late messages anyway."""
        if self.transport_name == "mqtt":
            expected = 0
        deadline = time.monotonic() + 1.0
        while True:
            behind = runtime.transport.status().received < expected
            item = runtime.transport.receive(0.02 if behind else 0.0)
            if item:
                self.ingest(runtime, *item)
            elif not behind or time.monotonic() > deadline:
                return

    def ingest(self, runtime: RobotRuntime, route: str, raw: bytes) -> None:
        """Application boundary: validate, check identity, then update state."""
        robot_id = runtime.robot_id
        try:
            message = json.loads(raw)
            errors = validate(message)
        except ValueError:
            message, errors = raw[:2000].decode(errors="replace"), ["not valid JSON"]
        peer_to = None
        if not errors:
            kind, payload = message["type"], message["payload"]
            mission = self._builder.mission_id
            expected_route = topic(mission, robot_id, kind)
            if message["sender_id"] != robot_id:
                errors = [f"sender_id {message['sender_id']} arrived on the {robot_id} endpoint"]
            elif (self.network and robot_id == "R01" and kind in ("command", "sim.command")
                  and payload["target"] == "R02" and route == topic(mission, "R02", "command")):
                peer_to = "R02"  # Jaafar assigning work to Sfaroot through the broker
            elif self.network and kind == "sim.lab.request" and route == topic(mission, payload["to"], kind):
                peer_to = payload["to"]
            elif route != expected_route:
                errors = [f"routing key {route} does not match the message"]
            elif kind in ("command", "sim.command"):
                errors = ["robot-to-robot commands are only allowed from R01 to R02 over MQTT"]
        if errors:
            self.validation_failures += 1
            self._log_message("in", robot_id, "GS", route, message, errors, len(raw))
            self._event("MESSAGE_REJECTED", "warning", f"{robot_id}: {errors[0][:160]}")
            return
        if peer_to:
            self._log_message("peer", robot_id, peer_to, route, message, [], len(raw))
            payload = message["payload"]
            if message["type"] == "sim.command" and payload["name"] == "MISSION_START":
                self._open_history(payload["params"], peer_to, robot_id, payload["command_id"])
            self._record("messages", message)
            if peer_to == "GS":
                self._answer_lab(runtime, message)
            return
        if message["type"] == "sim.presence":  # its own session; may be an old retained will
            payload = message["payload"]
            self.presence[robot_id] = {"online": payload["online"], "reason": payload["reason"],
                                       "at": utc_now()}
            self._log_message("in", robot_id, "GS", route, message, [], len(raw))
            return
        if data_class(message):
            self.gs_inbox.store(message)  # committed before it is confirmed (ATH-303)
            if robot_id == "R01" and message["msg_id"] not in self._to_confirm:
                self._to_confirm.append(message["msg_id"])
        if message["type"] == "sim.sortie" and not message["replayed"]:
            p = message["payload"]
            # The closing report has no sortie ID any more; it closes the sortie seen last.
            sortie_id = p["sortie_id"] or (self._open_sortie if p["state"] == "DOCKED_OFF" else None)
            if sortie_id:
                self._persist("sorties", sortie_id, {"sortie_id": sortie_id, "state": p["state"],
                                                     "stage": p["stage"], "reason": p["reason"],
                                                     "sync": p.get("sync"), "stages": p["stages"],
                                                     "profile": p["profile"], "reported_at": message["ts"]})
            self._open_sortie = p["sortie_id"]
        if message["type"] == "sim.autonomy" and not message["replayed"] and getattr(self, "_exploration", None):
            self._track_exploration(message["payload"])
        if message["type"] == "sim.semantic" and getattr(self, "semantic", None):
            # an observation stays true when it arrives late: replayed ones are merged too (ATH-602)
            self.semantic.ingest(message["sender_id"], message["msg_id"], message["payload"], len(raw), message["replayed"])
        if message["replayed"]:
            # Buffered history sent after a link loss or restart (ATH-301): shown and logged as
            # replayed, never applied to the robot's live state.
            self._log_message("in", robot_id, "GS", route, message, [], len(raw))
            self._record("messages", message)
            self.replayed[robot_id] += 1
            if message["type"] == "event" and self._first_event(message["msg_id"]):
                p = message["payload"]
                self._event(p["code"], p["severity"], f"replayed, from {message['ts']}: {p['detail']}", origin=robot_id)
            return
        if message["type"] == "sim.frame":
            self._take_frame(robot_id, message)  # keeps the JPEG once; logs see a placeholder
        record = self.records[robot_id]
        if not record.ingest(message):
            return
        to = message["payload"].get("to") if message["type"] == "sim.lab.response" else "GS"
        self._log_message("in" if to == "GS" else "peer", robot_id, to, route, message, [], len(raw))
        self._record("messages", message)
        payload = message["payload"]
        if message["type"] == "sim.map.update" and self.exploration and payload["map_id"] == self.config.environment.map_id:
            self.exploration.merge(robot_id, payload, len(raw))
        if message["type"] == "telemetry.pose":
            self._counter += 1
            self._record("telemetry", record.sample(self._counter))
        elif message["type"] == "event" and self._first_event(message["msg_id"]):
            self._event(payload["code"], payload["severity"], payload["detail"], origin=robot_id)
        elif message["type"] in ("command.ack", "sim.command.ack"):
            if command := self.commands.get(payload["command_id"]):
                self._set_status(command, payload["status"], payload["reason"], payload.get("detail", ""),
                            by=robot_id)
        elif message["type"] == "sim.lab.response" and payload["to"] == "GS":
            if (entry := self._lab_entry(payload["request_id"])) and entry["outcome"] == "pending":
                rtt = round((time.perf_counter() - entry["_since"]) * 1000, 3)
                self._lab_finished(payload["request_id"], "answered" if payload["ok"] else "refused",
                                   rtt, payload["reason"] or "")
                entry["data"] = payload["data"]
        elif message["type"] == "sim.lab.result":
            self._lab_finished(payload["request_id"], payload["outcome"], payload["rtt_ms"],
                               payload.get("detail", ""))
        self._follow_history(robot_id, message["type"], payload)

    def _first_event(self, msg_id: str) -> bool:
        """An event is shown once, however often it is retransmitted."""
        if msg_id in self._seen_events:
            return False
        self._seen_events[msg_id] = None
        while len(self._seen_events) > 5000:
            self._seen_events.popitem(last=False)
        return True

    # ---- mission history ---------------------------------------------------
    def _open_history(self, params: dict, robot: str, coordinator: str, command_id: str) -> None:
        if params["plan_id"] in self.mission_history:
            return  # already opened, from the peer message or the request
        waypoints = params.get("waypoints", [])
        self.mission_history[params["plan_id"]] = {
            "plan_id": params["plan_id"], "assignment_id": command_id, "coordinator": coordinator,
            "robot": robot, "waypoints": len(waypoints), "waypoint_ids": [w["waypoint_id"] for w in waypoints],
            "status": "submitted", "ack": None, "reason": "", "created_at": utc_now(), "accepted_at": None,
            "finished_at": None, "active_waypoint": None, "reached": 0, "remaining": len(waypoints),
            "coordinator_informed": None,
        }
        while len(self.mission_history) > 50:
            self.mission_history.popitem(last=False)  # the persistent history keeps every record
        self._persist_missions()

    def _follow_history(self, robot_id: str, kind: str, payload: dict) -> None:
        if kind in ("command.ack", "sim.command.ack"):
            record = next((r for r in self.mission_history.values() if r["assignment_id"] == payload["command_id"]
                           and r["robot"] == robot_id), None)
            if record and record["ack"] is None and payload["status"] in ("completed", "rejected", "failed"):
                accepted = payload["status"] == "completed"
                record.update(ack="accepted" if accepted else "rejected")
                if accepted:
                    record.update(accepted_at=utc_now(), status="accepted" if record["status"] == "submitted" else record["status"])
                else:
                    record.update(status="rejected", finished_at=utc_now(),
                                  reason=f"{payload['reason']}: {payload.get('detail', '')}".strip(": "))
        elif kind == "sim.mission" and payload.get("mission"):
            mission = payload["mission"]
            record = self.mission_history.get(mission["plan_id"])
            if record and record["robot"] == robot_id and record["status"] not in ("rejected",):
                status = MISSION_STATUS.get(mission["state"], record["status"])
                record.update(status=status, active_waypoint=mission["active_waypoint_id"],
                              reached=mission["progress"]["reached"], remaining=mission["progress"]["remaining"],
                              reason=mission.get("reason") or record["reason"])
                if status not in OPEN_MISSION and not record["finished_at"]:
                    record["finished_at"] = utc_now()
        elif kind == "event" and robot_id == "R01" and payload["code"].startswith("SCOUT_"):
            record = next((r for r in reversed(self.mission_history.values()) if r["coordinator"] == "R01"), None)
            if record and payload["code"] in MISSION_EVENTS:
                record["coordinator_informed"] = {"code": payload["code"], "at": utc_now()}
        if kind in ("command.ack", "sim.command.ack", "sim.mission", "event"):
            self._persist_missions()

    def _log_message(self, direction: str, source: str, destination: str, route: str,
                     message: object, errors: list[str], size: int) -> None:
        self._counter += 1
        fields = message if isinstance(message, dict) else {}
        payload = fields.get("payload") if isinstance(fields.get("payload"), dict) else {}
        self.messages.append({
            "id": self._counter, "direction": direction, "source": source,
            "destination": destination, "type": fields.get("type"), "session_id": fields.get("session_id"),
            "seq": fields.get("seq"), "ts": fields.get("ts") or utc_now(), "valid": not errors,
            "errors": errors, "transport": self.transport_name, "routing_key": route, "size_bytes": size,
            "command_id": payload.get("command_id"), "message": message,
        })
        if isinstance(message, dict):
            self._trace_message(direction, source, message, errors)

    # ======================== failures and events ===========================
    def _guard(self, runtime: RobotRuntime, action):
        """Run a control request; a dead process becomes a visible failure, not an exception."""
        try:
            return action()
        except RuntimeFailure as failure:
            self._runtime_failed(runtime, failure)
            return None

    def _check_processes(self) -> None:
        for runtime in self.supervisor.running():
            self._guard(runtime, runtime.check_alive)

    def _runtime_failed(self, runtime: RobotRuntime, failure: Exception) -> None:
        self._error("RUNTIME_FAILED", str(failure))
        self._close_commands("failed", "execution_error", "robot process failed", runtime.robot_id)

    def restart_runtime(self, robot_id: str) -> None:
        """Replace one robot process. The robot returns to its initial conditions."""
        with self._lock:
            runtime = self.supervisor[robot_id]
            runtime.stop()
            self._close_commands("failed", "execution_error", "robot process restarted", robot_id)
            self.records[robot_id].clear()
            self._start_runtime(runtime)
            runtime.restarts += 1
            self.experiment["interventions"] += 1
            self._reset_robot(runtime)
            self._event("RUNTIME_RESTARTED", "warning", f"{robot_id} returned to its initial conditions")

    def _event(self, code: str, severity: str, detail: str, origin: str = "core") -> None:
        self._counter += 1
        event = {"id": self._counter, "ts": utc_now(), "t": self.sim_time, "origin": origin,
                 "severity": severity, "code": code, "detail": detail}
        self.events.append(event)
        self._record("events", event)

    def _error(self, code: str, detail: str) -> None:
        self._event(code, "critical", detail)
        self.errors.append(self.events[-1])

    # ======================== recording and settings ========================
    def _record(self, kind: str, row: dict) -> None:
        if self.recorder.active and not self.recorder.write(kind, row):
            self.recorder.stop("size limit reached")
            self._event("RECORDING_LIMIT", "warning",
                        f"stopped at {self.preferences.recording_max_mb} MB")

    def start_recording(self) -> dict:
        with self._lock:
            try:
                meta = self.recorder.start(self.experiment, self.preferences.recording_max_mb)
            except ValueError as error:
                raise Refused(str(error)) from error
            self._event("RECORDING_STARTED", "info", meta["id"])
            return dict(meta)

    def stop_recording(self) -> dict:
        with self._lock:
            if not self.recorder.active:
                raise Refused("nothing is being recorded")
            self._event("RECORDING_STOPPED", "info", self.recorder.active["id"])
            return self.recorder.stop("stopped by operator")

    def _new_builder(self) -> MessageBuilder:
        return MessageBuilder("GS", self.preferences.mission_id, source="simulated")

    def save_preferences(self, preferences: Preferences) -> None:
        with self._lock:
            mission_changed = (preferences.mission_id != self.preferences.mission_id
                               or preferences.transport != self.preferences.transport)
            if mission_changed and self.run_state == "running":
                raise Refused("pause the simulation before changing the mission ID or transport")
            self.store.save(preferences)
            self.preferences = preferences
            self._event("SETTINGS_SAVED", "info", "area and timing apply to the next experiment")
            if mission_changed:
                self.supervisor.stop_all()
                self._close_network()
                self._builder = self._new_builder()
                self._open_network()
                for runtime in self.supervisor.runtimes.values():
                    self._start_runtime(runtime)
                self._begin(self.experiment["title"])

    # ======================== views =========================================
    def snapshot(self) -> dict:
        with self._lock:
            robots = [self.records[r].view(self.supervisor[r], self.config.robots[r],
                                           self.preferences.stale_after_s) for r in ROBOTS]
            for robot in robots:  # docked and switched off on purpose is a healthy condition (ATH-401)
                robot["expected_off"] = self.config.rescue and robot["id"] == "R02" and robot["power"] == "off"
                # the robot's own navigation state, read over the simulator's control pipe like `body`
                robot["nav"] = self.supervisor[robot["id"]].info.get("nav")
                robot["perception"] = self.supervisor[robot["id"]].info.get("perception")
            recording = self.recorder.active
            return {
                "mode": "simulation",
                "version": VERSION,
                "uptime_s": round(time.monotonic() - self.started_at, 1),
                "simulation": {
                    "state": self.run_state, "time_s": self.sim_time, "tick": self.tick,
                    "dt_s": self.config.dt_s, "speed": self.speed,
                    "duration_s": self.config.duration_s,
                    "area": {"width_m": self.config.area_width_m, "height_m": self.config.area_height_m},
                },
                "experiment": {k: v for k, v in self.experiment.items() if k != "config"},
                "robots": robots,
                "events": list(self.events)[-60:],
                "commands": [{k: v for k, v in c.items() if k != "_sent_at"}
                             for c in self.commands.values() if c["name"] != "RENEW_LEASE"][-40:],
                "history": list(self.history),
                "profile": self.config.sortie.profile,
                "environment": self.environment_view(),
                "exploration": self.exploration_view(),
                "semantic": self.semantic_view(),
                "comms": self.comms_view(),
                "buffers": {r: {"report": self.records[r].payload("sim.buffer"),
                                "age_s": self.records[r]._age("sim.buffer"),
                                "replayed_seen_by_gs": self.replayed[r]} for r in ROBOTS},
                "sortie": self.sortie_view(),
                "network": self.network_view(),
                "recording": {k: recording[k] for k in ("id", "started_at", "size_bytes", "counts")}
                             if recording else None,
                "diagnostics": {
                    "scheduler": self._scheduler_status(),
                    "transport": self.transport_name,
                    "validation_failures": self.validation_failures,
                    "errors": list(self.errors),
                    "messages_logged": self._counter,
                },
            }

    def _scheduler_status(self) -> str:
        if not self._engine:
            return "manual"
        if not self._engine.is_alive():
            return "failed"
        return "running" if time.monotonic() - self._engine_beat < 5 else "stalled"

    def live(self, index: int) -> dict:
        """One dashboard update: state plus telemetry newer than `index`, read together."""
        with self._lock:
            return {**self.snapshot(), "samples": self.samples_after(index)}

    def samples_after(self, index: int, limit: int = 2500) -> list[dict]:
        """Telemetry newer than `index`, oldest first, at most `limit` per robot."""
        with self._lock:
            found = []
            for record in self.records.values():
                new = []
                for sample in reversed(record.samples):
                    if sample["i"] <= index or len(new) >= limit:
                        break
                    new.append(sample)
                found += reversed(new)
            return found

    def messages_after(self, index: int, limit: int) -> list[dict]:
        with self._lock:
            return [m for m in self.messages if m["id"] > index][-limit:]

    @property
    def ready(self) -> bool:
        """Both robot processes answer and the clock thread is alive."""
        with self._lock:
            return (len(self.supervisor.running()) == len(ROBOTS)
                    and all("transport" in r.info for r in self.supervisor.running())
                    and self._scheduler_status() in ("running", "manual"))
