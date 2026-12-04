import os

os.environ.update({
    "LLM_PROVIDER": "fake",
    "INTERNAL_SECRET": "test-only-internal-secret-0123456789abcdef",
    "FAKE_MODE": "ok",
})

import asyncio
import copy

import pytest

from quiz import llm
from quiz.engine import Games
from shared import fake_model, recorder

PLAYER = "AA-PLAYER01"
OTHER = "AA-PLAYER02"
SECRET = os.environ["INTERNAL_SECRET"]
ORIGINAL = copy.deepcopy(fake_model.ANSWERS)


@pytest.fixture(autouse=True)
def clean_slate():
    fake_model.set_fake_mode(None)
    fake_model.ANSWERS.clear()
    fake_model.ANSWERS.update(copy.deepcopy(ORIGINAL))
    llm.PROMPTS.clear()
    recorder.reset()
    yield
    fake_model.set_fake_mode(None)


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def games():
    return Games()


def mars(view):
    """The practice question's correct option, found by its text (the page never gets the key)."""
    return view["current"]["options"].index("Mars")
