"""HTTP and WebSocket interface of ATHAR Core, and the host of the built dashboard."""
import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager
from typing import Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import Field, field_validator

from backend.core import Core, Refused
from backend.settings import VERSION, Deployment, Preferences, code_fingerprint
from robotics.agent import finite
from simulation.config import Overrides, RobotId, SimConfig, SortieFaults, Strict

LIVE_PERIOD_S = 0.1
LOCAL_HOSTS = {"127.0.0.1", "localhost", "testserver"}

log = logging.getLogger("athar.app")

MODES = [
    {"id": "simulation", "title": "Simulation", "available": True, "requires": [],
     "configurations": ["Virtual Jaafar + Virtual Sfaroot"]},
    {"id": "hybrid", "title": "Hybrid", "available": False,
     "configurations": ["Virtual Jaafar + Physical Sfaroot (planned first)",
                        "Physical Jaafar + Virtual Sfaroot"],
     "requires": ["Authenticated physical robot client on the MQTT network",
                  "ESP32 firmware for Sfaroot", "Connection validation and safety review"]},
    {"id": "hardware", "title": "Hardware", "available": False,
     "configurations": ["Physical Jaafar + Physical Sfaroot"],
     "requires": ["Everything Hybrid needs", "Raspberry Pi and ESP32 adapters for Jaafar",
                  "Physical emergency stop, tested", "Owner approval for motor operation"]},
]


class CommandBody(Strict):
    robot_id: RobotId
    name: Literal["MOVE", "RENEW_LEASE", "SET_SPEED", "GO_TO", "STOP", "DISABLE_MOTORS",
                  "MISSION_START", "MISSION_PAUSE", "MISSION_RESUME", "MISSION_CANCEL",
                  "MISSION_SKIP", "MISSION_UPDATE", "MISSION_CLEAR"]
    params: dict = {}

    @field_validator("params")
    @classmethod
    def finite(cls, params: dict) -> dict:
        """Python accepts NaN and 1e999 in JSON; browsers cannot read them back."""
        if not finite(params):
            raise ValueError("numbers must be finite")
        return params


class LabBody(Strict):
    source: Literal["GS", "R01", "R02"]
    to: Literal["GS", "R01", "R02"]
    kind: Literal["ping", "status", "position", "battery", "notify"]
    text: str = Field("", max_length=200)


class Waypoint(Strict):
    waypoint_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,24}$")
    x_m: float = Field(allow_inf_nan=False)
    y_m: float = Field(allow_inf_nan=False)


class AssignBody(Strict):
    waypoints: list[Waypoint] = Field(min_length=1, max_length=50)


class LinkProfileBody(Strict):
    profile: Literal["OFF", "HIGH", "MEDIUM", "LOW", "AUTO"]


class ReviewBody(Strict):
    verdict: Literal["confirmed", "rejected"] | None


class AutonomyBody(Strict):
    deploy_scout: bool = True


class InsertMapBody(Strict):
    """LOCAL - KNOWN MAP gives the robots the map; LOCAL - UNKNOWN ENVIRONMENT does not (ATH-502)."""
    knowledge: Literal["known", "unknown"] = "known"


class SortieBody(Strict):
    """Operator request for the scout sortie (ATH-401). Only `prepare` takes waypoints."""
    waypoints: list[Waypoint] = Field([], max_length=50)
    auto_deploy: bool = False


class ProbeBody(Strict):
    enabled: bool
    period_s: float = Field(1.0, ge=0.2, le=10)


class FaultBody(Strict):
    delay_ms: float = Field(0, ge=0, le=5000, allow_inf_nan=False)
    jitter_ms: float = Field(0, ge=0, le=5000, allow_inf_nan=False)
    drop_out_pct: float = Field(0, ge=0, le=100, allow_inf_nan=False)
    drop_in_pct: float = Field(0, ge=0, le=100, allow_inf_nan=False)
    link_down: bool = False


class PowerBody(Strict):
    on: bool


class SpeedBody(Strict):
    speed: float


class StepBody(Strict):
    ticks: int = Field(1, ge=1, le=1000)


class ExperimentBody(Strict):
    scenario_id: str
    config: SimConfig | None = None


class ScenarioBody(Strict):
    title: str = Field(min_length=1, max_length=60)
    description: str = Field("", max_length=300)
    config: SimConfig


class ModeBody(Strict):
    mode: Literal["simulation", "hybrid", "hardware"]


class ShutdownBody(Strict):
    instance_id: str


class LocalOnly:
    """Refuse requests from other web pages (DNS rebinding and cross-site requests)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            headers = {k.decode().lower(): v.decode("latin-1") for k, v in scope["headers"]}
            host = headers.get("host", "")
            origin = headers.get("origin")
            allowed = (urlsplit(f"//{host}").hostname in LOCAL_HOSTS
                       and (origin is None or urlsplit(origin).netloc == host))
            if not allowed:
                if scope["type"] == "websocket":
                    await receive()
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await JSONResponse({"detail": "local requests only"}, 403)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def create_app(deployment: Deployment, *, realtime: bool = True, on_shutdown=None) -> FastAPI:
    core = Core(deployment, realtime=realtime)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await asyncio.to_thread(core.start)
        app.state.closing = asyncio.Event()
        yield
        app.state.closing.set()
        await asyncio.to_thread(core.stop)

    app = FastAPI(title="ATHAR Core", version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.core = core
    app.add_middleware(LocalOnly)

    @app.exception_handler(Refused)
    async def refused(_: Request, error: Refused):
        return JSONResponse({"detail": str(error)}, 409)

    @app.exception_handler(RequestValidationError)
    async def invalid(_: Request, error: RequestValidationError):
        # Without the refused input, which may itself be impossible to encode as JSON.
        return JSONResponse({"detail": [{"loc": e["loc"], "msg": e["msg"]} for e in error.errors()]}, 422)

    @app.exception_handler(KeyError)
    async def missing(_: Request, error: KeyError):
        return JSONResponse({"detail": f"not found: {error.args[0]}"}, 404)

    # ---- health and live state --------------------------------------------
    started_code = code_fingerprint(deployment.dashboard_dir)

    @app.get("/api/health")
    def health():
        on_disk = code_fingerprint(deployment.dashboard_dir)
        return {"app": "athar", "instance_id": core.instance_id, "pid": os.getpid(),
                "version": VERSION, "ready": core.ready,
                "code": {"running": started_code, "on_disk": on_disk, "stale": on_disk != started_code},
                "runtimes": {r.robot_id: r.status for r in core.supervisor.runtimes.values()},
                "transport": core.transport_name,
                "broker": (core.network.broker.info() if core.network else core.broker_failure)}

    @app.get("/api/state")
    def state():
        return core.snapshot()

    @app.get("/api/robots/{robot_id}")
    def robot(robot_id: RobotId):
        return next(r for r in core.snapshot()["robots"] if r["id"] == robot_id)

    @app.websocket("/api/live")
    async def live(socket: WebSocket):
        await socket.accept()
        cursor = 0
        closing: asyncio.Event = app.state.closing
        try:
            while not closing.is_set():
                update = await asyncio.to_thread(core.live, cursor)
                if update["samples"]:
                    cursor = max(s["i"] for s in update["samples"])
                await socket.send_text(json.dumps(update, separators=(",", ":")))
                await asyncio.sleep(LIVE_PERIOD_S)
            await socket.close(1001)
        except (WebSocketDisconnect, RuntimeError):
            pass  # the browser went away; the simulation is not affected

    @app.get("/api/messages")
    def messages(after: int = 0, limit: int = 500):
        return core.messages_after(after, max(1, min(limit, 2000)))

    # ---- commands ----------------------------------------------------------
    @app.post("/api/commands")
    def command(body: CommandBody):
        return _public(core.send_command(body.robot_id, body.name, body.params))

    # ---- network (ATH-201) -----------------------------------------------------
    @app.get("/api/network")
    def network():
        with core._lock:
            return core.network_view()

    @app.post("/api/network/lab")
    def lab(body: LabBody):
        return core.lab_request(body.source, body.to, body.kind, body.text)

    @app.post("/api/network/broker/{action}")
    def broker(action: Literal["start", "stop", "restart"]):
        return core.broker_control(action)

    @app.put("/api/network/probing")
    def probing(body: ProbeBody):
        core.set_probing(body.enabled, body.period_s)
        return {"ok": True}

    @app.put("/api/network/faults/{robot_id}")
    def faults(robot_id: RobotId, body: FaultBody):
        return core.set_faults(robot_id, body.model_dump())

    @app.post("/api/sortie/{action}")
    def sortie(action: Literal["prepare", "clear_plan", "wake", "deploy", "recall", "shutdown", "acknowledge"],
               body: SortieBody | None = None):
        params = body.model_dump() if body and action == "prepare" else {}
        return core.sortie_action(action, params)

    @app.put("/api/sortie/faults")
    def sortie_faults(body: SortieFaults):
        return core.set_sortie_faults(body)

    @app.post("/api/network/assign")
    def assign(body: AssignBody):
        return core.assign_scout([w.model_dump() for w in body.waypoints])

    @app.post("/api/stop-all")
    def stop_all():
        return [_public(c) for c in core.stop_all()]

    @app.post("/api/robots/{robot_id}/power")
    def power(robot_id: RobotId, body: PowerBody):
        return _public(core.set_power(robot_id, body.on))

    @app.post("/api/robots/{robot_id}/overrides")
    def overrides(robot_id: RobotId, body: Overrides):
        core.set_overrides(robot_id, body)
        return {"ok": True}

    @app.get("/api/exploration/{layer}.png")
    def exploration_png(layer: Literal["R01", "R02", "combined"], truth: bool = False):
        """A discovered map as an image. `truth` overlays the simulator's ground truth: for the
        engineer's evaluation only, never sent to a robot."""
        view = core.exploration
        if not view:
            raise HTTPException(404, "no environment inserted")
        return Response(view.png(layer, truth), media_type="image/png", headers={"Cache-Control": "no-store"})

    @app.put("/api/link-profile")
    def link_profile(body: LinkProfileBody):
        try:
            return core.set_link_profile(body.profile)
        except Refused as refusal:
            raise HTTPException(409, str(refusal)) from refusal

    @app.get("/api/frames/{robot_id}.jpg")
    def latest_frame(robot_id: Literal["R01", "R02"]):
        """The latest simulated camera image this robot sent (rendered from the 2D world)."""
        jpeg = core.frame(robot_id)
        if not jpeg:
            raise HTTPException(404, "no frame received")
        return Response(jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.post("/api/semantic/{entry_id}/review")
    def semantic_review(entry_id: str, body: ReviewBody):
        try:
            return core.review_semantic(entry_id, body.verdict)
        except Refused as refusal:
            raise HTTPException(404, str(refusal)) from refusal

    @app.post("/api/autonomy/start")
    def autonomy_start(body: AutonomyBody):
        try:
            return core.start_autonomy(body.deploy_scout)
        except Refused as refusal:
            raise HTTPException(409, str(refusal)) from refusal

    @app.get("/api/maps")
    def maps(q: str = ""):
        """The Map Library: validated environments with source, scale and navigation readiness."""
        return {"maps": core.maps.entries(q)}

    @app.get("/api/maps/{map_id}")
    def map_geometry(map_id: str):
        try:
            return core.map_geometry(map_id)
        except LookupError as error:
            raise HTTPException(404, str(error)) from error

    @app.post("/api/maps/{map_id}/insert")
    def insert_map(map_id: str, body: InsertMapBody):
        try:
            return core.insert_map(map_id, body.knowledge)
        except Refused as refusal:
            raise HTTPException(409, str(refusal)) from refusal

    @app.get("/api/history/{table}.json")
    def history_json(table: Literal["missions", "sorties", "experiments", "explorations"]):
        """Every row of one persistent history table (ATH-402), oldest first."""
        return JSONResponse(core.history_rows(table), headers={
            "Content-Disposition": f'attachment; filename="athar_{table}.json"'})

    @app.get("/api/history/{table}.csv")
    def history_csv(table: Literal["missions", "sorties", "experiments", "explorations"]):
        return StreamingResponse(iter(core.history_csv(table)), media_type="text/csv; charset=utf-8", headers={
            "Content-Disposition": f'attachment; filename="athar_{table}.csv"'})

    @app.get("/api/3d/{source}.{fmt}")
    def scene3d(source: Literal["plan", "discovered", "measured"], fmt: Literal["json", "glb"]):
        """ATH-404: Mode A extrusion as JSON (for the viewer) or a GLB file; `measured` is Mode B,
        which has no source yet and answers 503 with the reason."""
        try:
            scene = core.scene3d(source)
        except Refused as refusal:
            raise HTTPException(503 if source == "measured" else 409, str(refusal)) from refusal
        if fmt == "json":
            return scene
        from backend.model3d import to_glb
        return Response(to_glb(scene), media_type="model/gltf-binary", headers={
            "Content-Disposition": f'attachment; filename="athar_{scene["map_id"]}_{source}.glb"'})

    @app.get("/api/reports/{exploration_id}.{fmt}")
    def report(exploration_id: str, fmt: Literal["json", "csv", "html", "pdf"], lang: Literal["en", "ar"] = "en"):
        """A mission report (ATH-403): deterministic, from the saved exploration record."""
        try:
            body, media = core.report(exploration_id, fmt, lang)
        except Refused as refusal:
            raise HTTPException(404 if "no exploration" in str(refusal) else 503, str(refusal)) from refusal
        disposition = "inline" if fmt in ("html", "pdf") else "attachment"
        return Response(body, media_type=media, headers={
            "Content-Disposition": f'{disposition}; filename="athar_report_{exploration_id[:8]}_{lang}.{fmt}"'})

    @app.get("/api/history")
    def history():
        """Persistent mission, sortie and experiment history (ATH-303)."""
        return core.history_view()

    @app.post("/api/robots/{robot_id}/restart")
    def restart(robot_id: RobotId):
        core.restart_runtime(robot_id)
        return {"ok": True}

    # ---- simulation --------------------------------------------------------
    @app.post("/api/simulation/{action}")
    def simulation(action: Literal["run", "pause", "reset"]):
        getattr(core, action)()
        return core.snapshot()["simulation"]

    @app.post("/api/simulation-step")
    def step(body: StepBody):
        core.step(body.ticks)
        return core.snapshot()["simulation"]

    @app.put("/api/simulation-speed")
    def speed(body: SpeedBody):
        core.set_speed(body.speed)
        return {"speed": core.speed}

    @app.get("/api/scenarios")
    def scenarios():
        return core.scenarios()

    @app.post("/api/scenarios", status_code=201)
    def save_scenario(body: ScenarioBody):
        return core.save_scenario(body.title, body.description, body.config)

    @app.delete("/api/scenarios/{scenario_id}")
    def delete_scenario(scenario_id: str):
        core.delete_scenario(scenario_id)
        return {"ok": True}

    @app.get("/api/experiment")
    def experiment():
        return core.experiment

    @app.post("/api/experiment")
    def new_experiment(body: ExperimentBody):
        core.new_experiment(body.scenario_id, body.config)
        return core.experiment

    # ---- recordings --------------------------------------------------------
    @app.get("/api/recordings")
    def recordings():
        return core.recorder.list()

    @app.post("/api/recordings/start")
    def start_recording():
        return core.start_recording()

    @app.post("/api/recordings/stop")
    def stop_recording():
        return core.stop_recording()

    @app.get("/api/recordings/{recording_id}/{kind}.csv")
    def export(recording_id: str, kind: Literal["telemetry", "events"], robot: RobotId | None = None):
        rows = core.recorder.csv(recording_id, kind, robot if kind == "telemetry" else None)
        name = f"athar_{recording_id}_{robot or 'all' if kind == 'telemetry' else 'events'}.csv"
        return StreamingResponse(rows, media_type="text/csv; charset=utf-8", headers={
            "Content-Disposition": f'attachment; filename="{name}"'})

    # ---- modes and settings -----------------------------------------------
    @app.get("/api/modes")
    def modes():
        return {"active": "simulation", "modes": MODES}

    @app.put("/api/modes")
    def set_mode(body: ModeBody):
        mode = next(m for m in MODES if m["id"] == body.mode)
        if not mode["available"]:
            raise Refused(f"{mode['title']} mode is not implemented. It needs: "
                          + "; ".join(mode["requires"]))
        return {"active": body.mode}

    @app.get("/api/settings")
    def settings():
        return {"preferences": core.preferences, "schema": Preferences.model_json_schema(),
                "deployment": {"host": deployment.host, "port": deployment.port,
                               "data_folder": deployment.data_dir.name}}

    @app.put("/api/settings")
    def save_settings(body: Preferences):
        core.save_preferences(body)
        return core.preferences

    @app.post("/api/shutdown")
    def shutdown(body: ShutdownBody):
        if body.instance_id != core.instance_id:
            raise Refused("that ATHAR instance is no longer running")
        if on_shutdown:
            on_shutdown()
        return {"ok": True}
    # ---- dashboard ---------------------------------------------------------
    @app.get("/api/{path:path}", include_in_schema=False)
    def unknown_api(path: str):
        raise HTTPException(404, f"no such endpoint: /api/{path}")

    index = deployment.dashboard_dir / "index.html"
    if index.is_file():
        app.mount("/assets", StaticFiles(directory=deployment.dashboard_dir / "assets"))

    @app.get("/{path:path}", include_in_schema=False)
    def dashboard(path: str):
        if not index.is_file():
            return HTMLResponse("<h1>ATHAR Core is running</h1><p>The dashboard is not built. "
                                "Run Setup-ATHAR.bat.</p>", 503)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


def _public(command: dict) -> dict:
    return {k: v for k, v in command.items() if not k.startswith("_")}
