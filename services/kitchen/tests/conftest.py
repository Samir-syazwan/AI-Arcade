import os

os.environ.update({
    "LLM_PROVIDER": "fake",
    "INTERNAL_SECRET": "test-only-internal-secret-0123456789abcdef",
    "FAKE_MODE": "ok",
    "PYTHONIOENCODING": "utf-8",
})

import copy
import time

import pytest

from kitchen import llm
from kitchen.jobs import ACTIVE, Jobs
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


@pytest.fixture
def jobs(tmp_path):
    j = Jobs(str(tmp_path / "jobs.db"), workers=2)
    yield j
    j.close()


def wait(jobs, job_id, player=PLAYER, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        view = jobs.get(job_id, player)
        if view["status"] not in ACTIVE:
            return view
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def cook(jobs, ingredients, allergies=(), player=PLAYER):
    gid = jobs.create(player)["id"]
    jobs.cook(gid, player, list(ingredients), list(allergies))
    return wait(jobs, gid, player)


def calls(step=None):
    return [c for c in recorder.snapshot() if step is None or c["step"] == step]
