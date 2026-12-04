from __future__ import annotations

import json

import fakeredis.aioredis
import httpx
import pytest_asyncio

from src.clients import OrchestratorClient, set_orchestrator
from src.core import db as dbmod
from src.core.config import get_settings
from src.core.redis import set_redis


class FakeOrchestrator:
    """Records what the gateway sends to the orchestrator."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((request.url.path, json.loads(request.content or b"{}")))
        return httpx.Response(202, json={"accepted": True})


@pytest_asyncio.fixture
async def app(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{tmp_path}/t.db")
    monkeypatch.setenv("RATE_LIMIT_PER_MINUTE", "1000")
    monkeypatch.setenv("AUTH_RATE_LIMIT_PER_MINUTE", "1000")
    get_settings.cache_clear()
    dbmod.reset_engine()
    from src import models  # noqa: F401

    async with dbmod.get_engine().begin() as conn:
        await conn.run_sync(dbmod.Base.metadata.create_all)
    set_redis(fakeredis.aioredis.FakeRedis(decode_responses=True))
    fake = FakeOrchestrator()
    set_orchestrator(OrchestratorClient("http://orch", transport=httpx.MockTransport(fake.handler)))
    from src.main import create_app

    application = create_app()
    application.state.fake_orch = fake
    yield application
    set_orchestrator(None)
    set_redis(None)
    await dbmod.get_engine().dispose()
    dbmod.reset_engine()
    get_settings.cache_clear()


@pytest_asyncio.fixture
async def client(app):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def signup(client, email="sara@example.com") -> dict:
    r = await client.post("/auth/register", json={"email": email, "password": "s3cret-pass", "name": "Sara"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


PROFILE = {"skills": ["Python", "React", "python"], "hours_per_week": 10, "weeks_available": 12,
           "team_size": 1, "compute": "laptop", "goal": "portfolio", "interests": ["education"]}

IDEA = "A study planner that turns a university course outline into a weekly revision schedule with reminders."


def fake_verdict(idea_id: str, verdict: str = "PIVOT", score: float = 62.0) -> dict:
    dims = ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
    return {
        "idea_id": idea_id, "version": 1, "run_id": "r", "verdict": verdict, "stability": "STABLE",
        "score": score, "confidence": 0.7,
        "scores": [{"dimension": d, "score": 3.0, "confidence": 0.7, "evidence_ids": ["card_a#c0"]} for d in dims],
        "what_would_make_go": [{"change": "Raise feasibility from 3 to 5", "dimension": "feasibility",
                                "new_score": 72.0, "new_verdict": "GO", "stable": True,
                                "apply_scores": {"feasibility": 5.0}}],
    }


def internal_headers() -> dict:
    return {"X-Internal-Token": get_settings().internal_token}
