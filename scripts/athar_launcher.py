"""Start, stop and install the desktop shortcut for ATHAR. Standard library only.

    python scripts/athar_launcher.py start [--no-browser]
    python scripts/athar_launcher.py stop
    python scripts/athar_launcher.py shortcut

Used by Start-ATHAR.bat, Stop-ATHAR.bat, Setup-ATHAR.bat and the desktop shortcut. It only ever
touches the ATHAR instance that answers on the configured port with the ATHAR health signature.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

READY_TIMEOUT_S = 45
STOP_TIMEOUT_S = 20
TITLE = "ATHAR Command Center"


class LauncherError(Exception):
    pass


def say(text: str) -> None:
    if sys.stdout:  # None when started without a console, from the shortcut
        print(text, flush=True)


def report(text: str) -> None:
    """Errors must be visible even when there is no console."""
    if sys.stderr:
        print(f"ERROR: {text}", file=sys.stderr, flush=True)
    elif sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, TITLE, 0x10)


def deployment():
    try:
        from backend.settings import Deployment
    except ImportError as error:
        raise LauncherError(f"A required package is missing ({error.name}). Run Setup-ATHAR.bat.") from error
    try:
        return Deployment.from_env()
    except ValueError as error:
        raise LauncherError(f"ATHAR_PORT or ATHAR_DATA_DIR is not valid.\n{error}") from error


def request(url: str, body: dict | None = None, timeout_s: float = 2.0) -> dict | None:
    """Return the JSON answer, or None if nothing usable answered."""
    data = json.dumps(body).encode() if body is not None else None
    call = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    # Never send local requests through a configured system proxy.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(call, timeout=timeout_s) as response:
            answer = json.load(response)
            return answer if isinstance(answer, dict) else None
    except (OSError, ValueError, urllib.error.URLError):
        return None


def running_instance(base: str) -> dict | None:
    health = request(f"{base}/api/health")
    return health if health and health.get("app") == "athar" else None


def start(open_browser: bool) -> None:
    config = deployment()
    base = f"http://{config.host}:{config.port}"
    if not (config.dashboard_dir / "index.html").is_file():
        raise LauncherError("The dashboard has not been built yet. Run Setup-ATHAR.bat once.")

    health = running_instance(base)
    if health:
        say("ATHAR is already running.")
        if (health.get("code") or {}).get("stale", "code" not in health):
            say("Warning: the running ATHAR is older than the code on disk (it was started before the last"
                " update or build). Pages may not work. Run Stop-ATHAR.bat, then Start-ATHAR.bat, to load it.")
        process = None
    else:
        say("Starting ATHAR Core and both virtual robots...")
        process = launch_core(config)
    deadline = time.monotonic() + READY_TIMEOUT_S
    while not (health and health["ready"]):
        # A second launcher may have won the race; then its instance answers and ours exits.
        if process and process.poll() is not None and not health:
            log = config.data_dir / "logs" / "core.log"
            if process.returncode == 2:
                raise LauncherError(f"Port {config.port} is used by another program. Close it, or set "
                                    "the ATHAR_PORT environment variable to a free port.")
            raise LauncherError(f"ATHAR Core stopped during start-up (exit code {process.returncode}).\n"
                                f"Details: {log}")
        if time.monotonic() > deadline:
            if health:  # up, but a robot process is missing: let the dashboard show which one
                say("ATHAR is running with a problem. See System Diagnostics.")
                break
            raise LauncherError(f"ATHAR did not become ready within {READY_TIMEOUT_S} s.\n"
                                f"Details: {config.data_dir / 'logs'}")
        time.sleep(0.2)
        health = running_instance(base)
    say(f"ATHAR is ready at {base}")
    broker = health.get("broker") if health else None
    if health and health.get("transport") == "mqtt":
        say(f"Robots communicate over MQTT through ATHAR's broker at {broker['host']}:{broker['port']}.")
    elif broker:
        say(f"MQTT is not available ({broker['detail']}); the robots use local IPC. See MQTT Broker.")
    if open_browser:
        webbrowser.open(base)


def launch_core(config) -> subprocess.Popen:
    logs = config.data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    python = Path(sys.executable)
    options = {}
    if sys.platform == "win32":
        python = python.with_name("python.exe")  # the shortcut runs pythonw.exe
        options["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    with open(logs / "console.log", "w", encoding="utf-8") as output:
        return subprocess.Popen([str(python), "-m", "backend"], cwd=ROOT, stdin=subprocess.DEVNULL,
                                stdout=output, stderr=subprocess.STDOUT, **options)


def stop() -> None:
    config = deployment()
    base = f"http://{config.host}:{config.port}"
    health = running_instance(base)
    if not health:
        say("ATHAR is not running.")
        return
    say("Stopping ATHAR...")
    request(f"{base}/api/shutdown", {"instance_id": health["instance_id"]})
    deadline = time.monotonic() + STOP_TIMEOUT_S
    while time.monotonic() < deadline:
        now = running_instance(base)
        if not now or now["instance_id"] != health["instance_id"]:
            say("ATHAR has stopped.")
            return
        time.sleep(0.2)
    raise LauncherError(f"ATHAR did not stop within {STOP_TIMEOUT_S} s. It is process {health['pid']}. "
                        "Nothing was forced to close.")


def shortcut() -> None:
    """Create or refresh the desktop shortcut for the current user. No administrator rights."""
    if sys.platform != "win32":
        raise LauncherError("The desktop shortcut is available on Windows only.")
    script = (
        "$ErrorActionPreference = 'Stop';"
        "$path = Join-Path ([Environment]::GetFolderPath('Desktop')) ($env:ATHAR_LINK + '.lnk');"
        "$link = (New-Object -ComObject WScript.Shell).CreateShortcut($path);"
        "$link.TargetPath = $env:ATHAR_TARGET; $link.Arguments = $env:ATHAR_ARGS;"
        "$link.WorkingDirectory = $env:ATHAR_ROOT; $link.IconLocation = $env:ATHAR_ICON;"
        "$link.Description = 'Start ATHAR and open the dashboard'; $link.Save(); $path")
    launcher = Path(__file__).resolve()
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, text=True, env={
            **os.environ, "ATHAR_LINK": TITLE, "ATHAR_ROOT": str(ROOT),
            "ATHAR_TARGET": str(Path(sys.executable).with_name("pythonw.exe")),
            "ATHAR_ARGS": f'"{launcher}" start',
            "ATHAR_ICON": str(ROOT / "scripts" / "athar.ico")})
    if result.returncode:
        raise LauncherError(f"Could not create the desktop shortcut.\n{result.stderr.strip()}")
    say(f"Desktop shortcut: {result.stdout.strip()}")


def main(arguments: list[str]) -> int:
    action = arguments[0] if arguments else ""
    try:
        if action == "start":
            start(open_browser="--no-browser" not in arguments)
        elif action == "stop":
            stop()
        elif action == "shortcut":
            shortcut()
        else:
            report("Use: athar_launcher.py start | stop | shortcut")
            return 64
    except LauncherError as error:
        report(str(error))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
