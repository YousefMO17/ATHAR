"""Run ATHAR Core: `python -m backend`."""
import logging
import socket
import sys
from logging.handlers import RotatingFileHandler

import uvicorn

from backend.app import create_app
from backend.settings import Deployment


def main() -> int:
    deployment = Deployment.from_env()
    logs = deployment.data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(),
                  RotatingFileHandler(logs / "core.log", maxBytes=2_000_000, backupCount=3,
                                      encoding="utf-8")])

    # Take the port before starting any robot process, so a second copy fails without side effects.
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if sys.platform == "win32":
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind((deployment.host, deployment.port))
    except OSError as error:
        logging.error("port %d is already in use: %s", deployment.port, error)
        return 2

    server = None

    def request_shutdown():
        server.should_exit = True

    app = create_app(deployment, on_shutdown=request_shutdown)
    server = uvicorn.Server(uvicorn.Config(app, log_config=None, access_log=False,
                                           timeout_graceful_shutdown=3))
    server.run(sockets=[listener])
    return 0


if __name__ == "__main__":
    sys.exit(main())
