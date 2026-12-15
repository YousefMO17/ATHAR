"""Measure application round trips through ATHAR's broker under controlled faults (ATH-103).

Runs a private ATHAR Core with its own broker on a free port and data folder, sends N probes per
link and condition, and prints a Markdown table. Nothing is estimated: unanswered probes are
counted, and a condition with no answers shows "—". Usage:
    .venv\\Scripts\\python scripts\\measure_network.py [probes per link, default 50]
"""
import platform
import socket
import statistics
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.core import PROBE_LINKS, Core  # noqa: E402
from backend.settings import Deployment, write_json  # noqa: E402

CONDITIONS = [
    ("No injected fault", {}),
    ("R02: 50 ms delay", {"delay_ms": 50}),
    ("R02: 50 ms delay, jitter up to 50 ms", {"delay_ms": 50, "jitter_ms": 50}),
    ("R02: drop 10 % incoming", {"drop_in_pct": 10}),
]


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def measure(core: Core, count: int) -> dict:
    core.probes.clear()
    for _ in range(count):
        with core._lock:
            for source, to in PROBE_LINKS:
                core.lab_request(source, to, "ping", probe=True)
        end = time.monotonic() + 0.2
        while time.monotonic() < end:
            with core._lock:
                core._receive()
                core._expire_lab()
            time.sleep(0.01)
    deadline = time.monotonic() + 8
    while any(e["outcome"] == "pending" for e in core.probes.values()) and time.monotonic() < deadline:
        with core._lock:
            core._receive()
            core._expire_lab()
        time.sleep(0.02)
    results = {}
    for source, to in PROBE_LINKS:
        entries = [e for e in core.probes.values() if e["from"] == source and e["to"] == to]
        rtts = [e["rtt_ms"] for e in entries if e["rtt_ms"] is not None]  # in sending order
        results[f"{source}→{to}"] = (len(entries), rtts)
    return results


def main(count: int) -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    data = Path(tempfile.mkdtemp(prefix="athar-measure-"))
    write_json(data / "settings.json", {"transport": "mqtt"})
    core = Core(Deployment(data_dir=data, broker_port=free_port()), realtime=False)
    core.start()
    try:
        if core.transport_name != "mqtt":
            raise SystemExit(f"MQTT unavailable: {core.broker_failure}")
        core.advance(1.0)
        print(f"Measured {time.strftime('%Y-%m-%d %H:%M')} on {platform.system()} {platform.release()}, "
              f"Python {platform.python_version()}, {count} probes per link and condition, loopback.\n")
        print("| Condition | Link | Answered | Median | 95th pct | Max | Jitter |")
        print("|---|---|---|---|---|---|---|")
        for name, faults in CONDITIONS:
            core.set_faults("R02", faults)
            for link, (sent, rtts) in measure(core, count).items():
                if rtts:
                    # jitter: mean change between consecutive answered probes, in sending order
                    jitter = statistics.mean(abs(a - b) for a, b in zip(rtts, rtts[1:])) if len(rtts) > 1 else 0
                    ordered = sorted(rtts)
                    p95 = ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))]
                    cells = [f"{statistics.median(rtts):.1f} ms", f"{p95:.1f} ms", f"{ordered[-1]:.1f} ms", f"{jitter:.1f} ms"]
                else:
                    cells = ["—"] * 4
                print(f"| {name} | {link} | {len(rtts)}/{sent} | " + " | ".join(cells) + " |")
        core.set_faults("R02", {})
    finally:
        core.stop()


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 50)
