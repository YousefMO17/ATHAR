"""Starts, watches and stops the virtual robot processes."""
import logging
import multiprocessing as mp
import time

from communication.ipc import QueueTransport, queue_pair
from communication.mqtt import MqttSettings
from communication.transport import Transport
from simulation.config import ROBOTS
from simulation.robot_process import run

QUEUE_SIZE = 2000
REPLY_TIMEOUT_S = 10.0

log = logging.getLogger("athar.supervisor")


class RuntimeFailure(RuntimeError):
    """The robot process died or stopped answering."""


class RobotRuntime:
    def __init__(self, robot_id: str):
        self.robot_id = robot_id
        self.status = "stopped"  # running, failed, stopped
        self.error: str | None = None
        self.exit_code: int | None = None
        self.restarts = 0
        self.process: mp.Process | None = None
        self.transport: Transport | None = None  # Core's endpoint for this robot
        self.info: dict = {}
        self._control = None

    @property
    def running(self) -> bool:
        return self.status == "running"

    def start(self, mission_id: str, mqtt: tuple[Transport, MqttSettings] | None = None,
              data_dir: str | None = None) -> None:
        """Local IPC by default. With `mqtt`, the robot process opens its own MQTT client from the
        settings, and Core reads this robot's messages through the given endpoint."""
        if self.running:
            raise RuntimeError(f"{self.robot_id} already has an active runtime")
        ctx = mp.get_context("spawn")  # same behaviour on Windows and Linux
        if mqtt:
            self.transport, robot_side = mqtt
        else:
            self.transport, robot_side = queue_pair(ctx, QUEUE_SIZE)
        self._control, robot_control = ctx.Pipe()
        self.process = ctx.Process(target=run, name=f"athar-{self.robot_id}", daemon=True,
                                   args=(self.robot_id, mission_id, robot_side, robot_control, data_dir))
        self.process.start()
        robot_control.close()
        self.transport.start()
        self.status, self.error, self.exit_code, self.info = "running", None, None, {}

    def send(self, op: str, **fields) -> None:
        try:
            self._control.send({"op": op, **fields})
        except (OSError, ValueError) as error:
            raise self._fail("control channel closed") from error

    def reply(self) -> dict:
        """Wait for the answer to `send`. Raises RuntimeFailure, or ValueError if refused."""
        deadline = time.monotonic() + REPLY_TIMEOUT_S
        while not self._control.poll(0.05):
            if not self.process.is_alive():
                raise self._fail("process exited unexpectedly")
            if time.monotonic() > deadline:
                raise self._fail(f"no answer within {REPLY_TIMEOUT_S:.0f} s")
        try:
            answer = self._control.recv()
        except (EOFError, OSError) as error:
            raise self._fail("process exited unexpectedly") from error
        if not answer.pop("ok"):
            raise ValueError(answer["error"])
        self.info = answer or self.info
        return answer

    def request(self, op: str, **fields) -> dict:
        self.send(op, **fields)
        return self.reply()

    def check_alive(self) -> None:
        if self.running and not self.process.is_alive():
            raise self._fail("process exited unexpectedly")

    def _fail(self, why: str) -> RuntimeFailure:
        self.process.join(0.5)
        self.exit_code = self.process.exitcode
        self._release()
        self.status = "failed"
        self.error = why if self.exit_code is None else f"{why} (exit code {self.exit_code})"
        log.error("%s runtime failed: %s", self.robot_id, self.error)
        return RuntimeFailure(f"{self.robot_id}: {self.error}")

    def stop(self) -> None:
        if self.running:
            try:
                self.request("shutdown")
                self.process.join(3)
            except RuntimeFailure:
                pass
            self._release()
        self.status = "stopped"

    def _release(self) -> None:
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(2)
        self._control.close()
        if isinstance(self.transport, QueueTransport):
            self.transport.close()


class Supervisor:
    """Exactly one runtime per robot identity."""

    def __init__(self):
        self.runtimes = {robot_id: RobotRuntime(robot_id) for robot_id in ROBOTS}

    def __getitem__(self, robot_id: str) -> RobotRuntime:
        return self.runtimes[robot_id]

    def running(self) -> list[RobotRuntime]:
        return [r for r in self.runtimes.values() if r.running]

    def stop_all(self) -> None:
        for runtime in self.runtimes.values():
            runtime.stop()
