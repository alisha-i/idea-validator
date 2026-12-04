import asyncio

import httpx
import pytest

from common import MemoryEventSink
from src.config import get_settings
from src.main import app
from src.runner import Runner

from .conftest import IDEA, PROFILE, FakeServices

pytestmark = pytest.mark.asyncio
H = {"X-Internal-Token": get_settings().internal_token}


@pytest.fixture
def wired():
    services = FakeServices()
    app.state.runner = Runner(MemoryEventSink(), services)
    yield services
    del app.state.runner


async def test_start_run_executes_and_calls_back(wired):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://o") as c:
        body = {"run_id": "run_a", "kind": "validate", "user_id": "u1", "idea_id": "idea_1", "idea_text": IDEA,
                "profile": PROFILE | {"hours_per_week": 40, "weeks_available": 20}, "callback_url": "http://gw/cb"}
        r = await c.post("/runs", json=body, headers=H)
        assert r.status_code == 202
        for _ in range(100):
            if wired.callbacks:
                break
            await asyncio.sleep(0.05)
    cb = wired.callbacks[0]
    assert cb["status"] == "succeeded"
    assert cb["result"]["verdict"]["verdict"]
    assert cb["result"]["trace_steps"] > 5


async def test_internal_token_required(wired):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://o") as c:
        r = await c.post("/runs", json={})
        assert r.status_code == 403


async def test_approve_when_not_waiting_is_409(wired):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://o") as c:
        r = await c.post("/runs/run_zzz/approve", json={"approve": True}, headers=H)
        assert r.status_code == 409
