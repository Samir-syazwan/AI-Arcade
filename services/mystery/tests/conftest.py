import os

os.environ.update({
    "LLM_PROVIDER": "fake",
    "INTERNAL_SECRET": "test-only-internal-secret-0123456789abcdef",
    "FAKE_MODE": "ok",
})

import pytest

from mystery import llm
from mystery.games import Games
from shared import fake_model, recorder

PLAYER = "AA-PLAYER01"
OTHER = "AA-PLAYER02"
SECRET = os.environ["INTERNAL_SECRET"]


@pytest.fixture(autouse=True)
def clean_slate():
    fake_model.set_fake_mode(None)
    llm.PROMPTS.clear()
    recorder.reset()
    yield
    fake_model.set_fake_mode(None)


@pytest.fixture
def games(tmp_path):
    g = Games(str(tmp_path / "checkpoints.db"))
    yield g
    g.close()


@pytest.fixture
def game(games):
    return games.create(PLAYER)["id"]
