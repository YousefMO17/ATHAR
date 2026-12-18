"""Repeated robot-to-robot Communication Lab exchanges through ATHAR's own Mosquitto.

Runs a realtime Core (like the desktop app) on free ports, with fault injection disabled for the
measured exchanges. It first repeats the owner's acceptance sequence: some of R01's messages are lost
to fault testing and the faults are cleared. Then it measures requests one at a time in every
direction, concurrent requests, and requests while Sfaroot runs a mission. Prints counts and
round-trip statistics. Loopback only; not a benchmark.

    .venv\\Scripts\\python scripts\\measure_peer_lab.py [--repeat 25]
"""
from __future__ import annotations

import argparse
import socket
import statistics
import sys
import tempfile
import time
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core import Core  # noqa: E402
from backend.settings import Deployment, write_json  # noqa: E402


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait_done(core: Core, ids: list[str], timeout_s: float = 10) -> list[dict]:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        with core._lock:
            entries = [dict(core.lab[i]) for i in ids]
        if all(e["outcome"] != "pending" for e in entries):
            return entries
        time.sleep(0.02)
    with core._lock:
        return [dict(core.lab[i]) for i in ids]


def report(name: str, entries: list[dict]) -> None:
    rtts = [e["rtt_ms"] for e in entries if e["outcome"] == "answered"]
    failed = [e for e in entries if e["outcome"] != "answered"]
    line = f"{name:<34} sent {len(entries):>3}  answered {len(rtts):>3}  failed {len(failed):>2}"
    if rtts:
        line += (f"  min {min(rtts):6.1f}  median {statistics.median(rtts):6.1f}"
                 f"  max {max(rtts):6.1f} ms")
    print(line)
    for e in failed[:3]:
        print(f"    {e['outcome']}: {e['detail']} (stopped at {e.get('stopped_at')})")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeat", type=int, default=25)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    data = Path(tempfile.mkdtemp()) / "data"
    write_json(data / "settings.json", {"transport": "mqtt"})
    core = Core(Deployment(data_dir=data, broker_port=free_port()), realtime=True)
    core.start()
    try:
        assert core.transport_name == "mqtt", core.broker_failure
        time.sleep(2)
        # The owner's sequence: fault testing lost some of R01's messages, then faults were cleared.
        core.set_faults("R01", {"drop_out_pct": 100})
        for _ in range(3):
            core.lab_request("R01", "R02", "ping")
        core.set_faults("R01", {})
        time.sleep(0.5)
        print(f"Fault injection disabled for all measured exchanges; {args.repeat} requests per row.\n")
        for source, to, kind in [("R01", "R02", "ping"), ("R02", "R01", "ping"), ("R01", "R02", "battery"),
                                 ("R02", "R01", "battery"), ("R01", "R02", "status"), ("R02", "R01", "notify"),
                                 ("GS", "R01", "ping"), ("GS", "R02", "ping")]:
            ids = []
            for _ in range(args.repeat):
                entry = core.lab_request(source, to, kind, "test" if kind == "notify" else "")
                ids.append(entry["request_id"])
                wait_done(core, [entry["request_id"]])
            report(f"{source}→{to} {kind}, one at a time", wait_done(core, ids))
        ids = [core.lab_request(s, t, "ping")["request_id"] for s, t in [("R01", "R02"), ("R02", "R01")] * 10]
        report("concurrent, 20 different IDs", wait_done(core, ids))
        core.run()
        command = core.send_command("R02", "MISSION_START", {"plan_id": str(uuid.uuid4()), "replace": False, "waypoints": [
            {"waypoint_id": "S1", "x_m": 3.0, "y_m": -1.5}, {"waypoint_id": "S2", "x_m": 3.0, "y_m": 2.0}]})
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with core._lock:
                if core.snapshot()["robots"][1]["movement"] == "mission":
                    break
            time.sleep(0.1)
        else:
            print(f"Sfaroot did not start the mission: {core.commands[command['id']]}")
        ids = []
        for _ in range(args.repeat):
            ids.append(core.lab_request("R01", "R02", "ping")["request_id"])
            wait_done(core, ids[-1:])
        with core._lock:
            moving = core.snapshot()["robots"][1]["movement"]
        report(f"R01→R02 ping, Sfaroot {moving}", wait_done(core, ids))
    finally:
        core.stop()


if __name__ == "__main__":
    main()
