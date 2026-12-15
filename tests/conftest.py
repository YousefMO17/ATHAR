import pytest

from backend.core import Core
from backend.settings import Deployment, write_json


@pytest.fixture
def deployment(tmp_path):
    """Local IPC: these tests check robot logic and replay, which must not depend on a network.
    The MQTT path has its own tests against a real broker (tests/test_mqtt.py)."""
    data_dir = tmp_path / "data"
    write_json(data_dir / "settings.json", {"transport": "local-ipc"})
    return Deployment(data_dir=data_dir)


@pytest.fixture
def core(deployment):
    """A real Core with two real robot processes; time moves only through `advance`."""
    core = Core(deployment, realtime=False)
    core.start()
    yield core
    core.stop()
