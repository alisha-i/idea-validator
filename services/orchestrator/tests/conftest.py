"""Behaviour-test harness: real Verdict Engine + rubric-baseline scorer, wired in-process.

No network, no model: fast, free and deterministic (Guide §7 "behaviour tests").
"""

from __future__ import annotations

import asyncio
import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest

from common import Budget, MemoryEventSink, Tracer
from contracts import VerdictRequest
from src.clients import ServiceError, Services
from src.fsm import Context, RunControl

ROOT = Path(__file__).resolve().parents[3]


def _load_pkg(alias: str, path: Path):
    spec = importlib.util.spec_from_file_location(alias, path / "__init__.py", submodule_search_locations=[str(path)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[alias] = mod
    spec.loader.exec_module(mod)
    return mod


_load_pkg("verdict_src", ROOT / "services" / "verdict" / "src")
_load_pkg("scorer_src", ROOT / "services" / "scorer" / "src")
from scorer_src import heuristic  # noqa: E402
from verdict_src.engine import decide, get_config  # noqa: E402


class FakeServices(Services):
    """In-process stand-ins for M10 / M11 / M6 / M12 with switches for failure scenarios."""

    def __init__(self) -> None:
        super().__init__()
        self.score_calls: list[str] = []
        self.score_mode = "ok"  # ok | invalid | timeout | fabricated_ids
        self.search_results: list[dict[str, Any]] | None = None  # None → snapshot
        self.callbacks: list[dict[str, Any]] = []
        self.verdict_calls = 0
        self.scout_calls: list[dict[str, Any]] = []
        self.scout_results: list[dict[str, Any]] = []   # what the KB returns after scouting

    async def score(self, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
        self.score_calls.append(payload["dimension"])
        if self.score_mode == "timeout":
            raise ServiceError("scorer timed out after 3 attempts")
        if self.score_mode == "invalid":
            return {"score": "very high", "dimension": payload["dimension"]}, 1
        out = heuristic.score(payload["dimension"], payload["idea"], payload["profile"], payload["evidence"],
                              payload["features"])
        if self.score_mode == "fabricated_ids" and not out.get("abstained"):
            out["evidence_ids"] = ["card_fake#c9"]
        out |= {"rubric_version": payload["rubric_version"], "model": "rubric-baseline@v1", "cost_usd": 0.0005,
                "tokens_in": 400, "tokens_out": 60}
        return out, 0

    async def verdict(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.verdict_calls += 1
        return decide(VerdictRequest.model_validate(payload), get_config()).model_dump(mode="json")

    async def search(self, payload: dict[str, Any]):
        return self.search_results

    async def check(self, payload: dict[str, Any]):
        return None

    async def scout(self, payload: dict[str, Any]):
        self.scout_calls.append(payload)
        if self.scout_results:
            self.search_results = (self.search_results or []) + self.scout_results
        return {"records": len(self.scout_results), "requests": 4, "sources": {"github": {"ok": True}}}

    async def callback(self, url: str, payload: dict[str, Any]) -> None:
        self.callbacks.append(payload)


PROFILE = {"user_id": "u1", "skills": ["python", "react"], "hours_per_week": 10, "weeks_available": 12,
           "team_size": 1, "compute": "laptop", "goal": "portfolio", "interests": ["edtech"], "profile_version": 1}

IDEA = ("A study planner for university students that reads the course outline and builds a weekly "
        "revision schedule with reminders, so planning revision is no longer tedious.")


def make_ctx(payload: dict[str, Any], budget: float = 0.05) -> Context:
    sink = MemoryEventSink()
    return Context(run_id="run_t", payload=payload, tracer=Tracer("run_t", sink, agentops_url="", stdout=False),
                   sink=sink, budget=Budget(max_cost_usd=budget), control=RunControl())


@pytest.fixture
def services() -> FakeServices:
    return FakeServices()


async def answer_soon(ctx: Context, question_id: str, value: str) -> None:
    for _ in range(200):
        if ctx.control.answer(question_id, value):
            return
        await asyncio.sleep(0.01)


async def approve_soon(ctx: Context, value: bool) -> None:
    for _ in range(200):
        if ctx.control.approve(value):
            return
        await asyncio.sleep(0.01)


@pytest.fixture(autouse=True)
def short_timeouts(monkeypatch):
    from src.config import get_settings

    s = get_settings()
    monkeypatch.setattr(s, "answer_timeout_s", 0.5)
    monkeypatch.setattr(s, "approval_timeout_s", 0.5)


class AgentServices(FakeServices):
    """Agents mode: fake M7 / M8 / KB answers; the real verdict engine and rubric scorer underneath."""

    def __init__(self) -> None:
        super().__init__()
        self.agent_calls: list[tuple[str, dict]] = []
        self.round = 0
        self.search_results = [
            {"evidence_id": f"card_k{i}#c0", "card_id": f"card_k{i}", "source": src, "url": "https://x", "name": name,
             "quote": q, "relevance": rel}
            for i, (src, name, q, rel) in enumerate([
                ("github", "gitjournal", "GitJournal stores markdown notes in a git repository with sync", 4.6),
                ("hackernews", "joplin", "Please add git as a storage provider, manual sync is tedious", 4.0),
                ("reddit", "obsidian", "I wish note sync to git was simple for students", 3.2)])]

    @property
    def has_agents(self) -> bool:
        return True

    @property
    def has_validators(self) -> bool:
        return False

    async def niches(self, interests):
        return [{"id": "niche_notes", "name": "Note taking", "status": "rising", "size": 40, "gaps": 2, "interest_match": 1},
                {"id": "niche_cli", "name": "CLI tools", "status": "flat", "size": 90, "gaps": 0, "interest_match": 0}]

    async def niche(self, niche_id):
        return {"id": niche_id, "name": "Note taking", "size": 40, "status": "rising", "growth": 0.4,
                "examples": [{"name": "gitjournal"}],
                "gaps": [{"id": "gap_1", "title": "Git as a storage provider", "evidence_ids": ["card_k1#c0"],
                          "products": ["joplin"], "mentions": 5, "strength": 9}]}

    async def match_niches(self, text, k=3):
        return [{"id": "niche_notes", "name": "Note taking", "status": "rising", "growth": 0.4}]

    async def agent(self, path, payload):
        self.agent_calls.append((path, payload))
        if path == "/ideate":
            self.round += 1
            if self.round == 1:
                ideas = [{"title": "Git-synced markdown notes", "pitch": "store notes in a git repository with sync",
                          "gap_evidence": ["card_k1#c0"], "target_user": "students"},
                         {"title": "Joplin git storage plugin", "pitch": "add git as a storage provider to Joplin",
                          "gap_evidence": ["card_k1#c0"], "target_user": "joplin users"}]
            else:
                ideas = [{"title": "Revision notes to git classroom", "pitch": "share course notes via git for students",
                          "gap_evidence": ["card_k2#c0"], "target_user": "students"}]
            return {"ideas": ideas, "by": "llm", "cost_usd": 0.001, "tokens": 900,
                    "calls": [{"agent": "ideator", "prompt": "ideator@v1", "model": "fake"}]}
        if path == "/gap-analyst":
            return {"links": [{"idea_index": i, "evidence_ids": ["card_k2#c0"], "complaints": []}
                              for i in range(len(payload["ideas"]))], "by": "baseline", "cost_usd": 0, "calls": []}
        if path == "/skeptic":
            obs = [{"idea_index": i, "kind": "duplicate", "evidence_ids": ["card_k0#c0"],
                    "claim": "GitJournal already stores markdown notes in a git repository"}
                   for i, x in enumerate(payload["ideas"]) if x["title"] == "Git-synced markdown notes"]
            obs.append({"idea_index": 0, "kind": "weak_demand", "evidence_ids": [], "claim": "nobody wants this"})
            return {"objections": obs, "by": "llm", "cost_usd": 0.0005, "calls": []}
        raise AssertionError(path)
