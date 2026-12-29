"""Shared pytest setup: mock mode, isolated state file, app fixtures."""

import os
import sys
import tempfile
from pathlib import Path

import pytest

os.environ.setdefault("STATE_FILE", str(Path(tempfile.mkdtemp()) / "state.json"))
os.environ.setdefault("MOCK_MODE", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import main as app_main


@pytest.fixture
def main():
    return app_main


@pytest.fixture
def areas():
    return [{"id": "living", "name": "Living"}, {"id": "empty", "name": "Empty"}]


@pytest.fixture
def light(main):
    def make(entity_id, name, area, state="off", brightness=None, members=None,
             modes=("color_temp",), kelvin=None, rgb=None, min_k=2000, max_k=6500,
             hidden=False):
        return main._light(entity_id, name, area, state, brightness, members,
                           modes, kelvin, rgb, min_k, max_k, hidden=hidden)

    return make
