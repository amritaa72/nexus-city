import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(scope="module")
def mv():
    from app.sim.engine import Multiverse
    return Multiverse()


@pytest.fixture()
def fresh_mv(mv):
    """The shared Multiverse, reset to a clean start for tests that change the world a lot."""
    mv.reset()
    yield mv
    mv.reset()
