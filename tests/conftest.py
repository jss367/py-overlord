import os
import random

import pytest


@pytest.fixture
def seed_rng(request):
    seed = getattr(request, "param", None)
    if seed is None:
        seed = int(os.environ.get("PY_OVERLORD_TEST_SEED", "1729"))
    random.seed(seed)
    yield seed


@pytest.fixture(autouse=True)
def isolate_simulations(monkeypatch):
    """Unit tests never append to the operator's experiment archive."""
    monkeypatch.setenv("PY_OVERLORD_RECORD", "0")
    monkeypatch.setenv("PY_OVERLORD_NOTEBOOK", "off")
