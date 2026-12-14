import pytest

from backend.core import Core
from backend.settings import Deployment


@pytest.fixture
def deployment(tmp_path):
    return Deployment(data_dir=tmp_path / "data")


@pytest.fixture
def core(deployment):
    """A real Core with two real robot processes; time moves only through `advance`."""
    core = Core(deployment, realtime=False)
    core.start()
    yield core
    core.stop()
