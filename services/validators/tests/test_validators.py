"""M9 tests: parallel scorers, rubric-specific features, evidence rule, abstention, LLM effort estimate, re-score only."""

import importlib.util
import json
import sys
from pathlib import Path

import httpx
import pytest

from common import LLMClient
from src.main import app

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "scorer_pkg", ROOT / "services/scorer/src/__init__.py", submodule_search_locations=[str(ROOT / "services/scorer/src")]
)
mod = importlib.util.module_from_spec(spec)
sys.modules["scorer_pkg"] = mod
spec.loader.exec_module(mod)
from scorer_pkg import heuristic  # noqa: E402

pytestmark = pytest.mark.asyncio
PROFILE = {
    "user_id": "u",
    "skills": ["python"],
    "hours_per_week": 10,
    "weeks_available": 12,
    "team_size": 1,
    "goal": "portfolio",
    "interests": ["productivity"],
    "profile_version": 1,
}
IDEA = "A pomodoro focus timer chrome extension that blocks distracting sites and tracks streaks"
EV = [
    {
        "evidence_id": f"card_{i}#c0",
        "card_id": f"card_{i}",
        "source": src,
        "url": "https://x",
        "name": f"P{i}",
        "quote": q,
        "relevance": rel,
        "stars": stars,
    }
    for i, (src, q, rel, stars) in enumerate(
        [
            ("github", "Pomodoro timer extension, please add site blocking", 4.2, 900),
            ("hackernews", "I wish my focus timer blocked distracting sites", 3.5, 0),
            ("reddit", "Tracking streaks is annoying in current pomodoro apps", 3.1, 0),
            ("github", "Unrelated CLI for databases", 0.8, 50),
        ]
    )
]


class M10:
    def __init__(self, mode="ok"):
        self.mode, self.payloads = mode, []

    def handler(self, req):
        p = json.loads(req.content)
        self.payloads.append(p)
        if self.mode == "500":
            return httpx.Response(500)
        out = heuristic.score(p["dimension"], p["idea"], p["profile"], p["evidence"], p["features"])
        if self.mode == "fake_ids":
            out["evidence_ids"] = ["card_zzz#c0"]
        return httpx.Response(
            200,
            json=out
            | {
                "rubric_version": p["rubric_version"],
                "model": "rubric-baseline@v1",
                "cost_usd": 0.0001,
                "tokens_in": 10,
                "tokens_out": 5,
            },
        )


async def run(body, m10=None, llm=None):
    m10 = m10 or M10()
    app.state.transport = httpx.MockTransport(m10.handler)
    app.state.llm = llm or LLMClient(base_url="", model="", record_mode="off")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://m9") as c:
        r = await c.post("/score", json=body)
    del app.state.transport, app.state.llm
    return r.json(), m10


async def test_four_scorers_six_dimensions_with_rubric_features():
    out, m10 = await run({"idea": IDEA, "profile": PROFILE, "evidence": EV})
    dims = [s["dimension"] for s in out["scores"]]
    assert dims == ["demand_pain", "competition", "differentiation", "feasibility", "risk", "learning"]
    assert {c["agent"] for c in out["calls"]} == {"demand_scorer", "competition_scorer", "feasibility_scorer", "risk_scorer"}
    by_dim = {p["dimension"]: set(p["features"]) for p in m10.payloads}
    assert "hours_margin" in by_dim["feasibility"] and "hours_margin" not in by_dim["demand_pain"]
    assert "risk_blockers" in by_dim["risk"] and "trend_growth" in by_dim["demand_pain"]
    assert out["facts"]["n_platforms"] == 3 and out["estimate_by"] == "heuristic"
    for s in out["scores"]:
        assert set(s["evidence_ids"]) <= {e["evidence_id"] for e in EV}


async def test_fake_ids_lead_to_abstention():
    out, _ = await run({"idea": IDEA, "profile": PROFILE, "evidence": EV}, M10("fake_ids"))
    assert all(s["abstained"] for s in out["scores"])


async def test_scorer_down_retries_once_then_abstains():
    out, m10 = await run({"idea": IDEA, "profile": PROFILE, "evidence": EV}, M10("500"))
    assert all(s["abstained"] for s in out["scores"]) and len(m10.payloads) == 12
    assert all(c["retries"] == 1 and c["error"] for c in out["calls"])


async def test_only_rescores_changed_dimensions():
    out, m10 = await run({"idea": IDEA, "profile": PROFILE, "evidence": EV, "only": ["competition"]})
    assert [s["dimension"] for s in out["scores"]] == ["competition"] and len(m10.payloads) == 1


async def test_llm_effort_estimate_feeds_feasibility_gate():
    def handler(req):
        body = {"hours": 340, "components": ["extension", "sync"], "blockers": []}
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": json.dumps(body)}}],
                "usage": {"prompt_tokens": 300, "completion_tokens": 50},
            },
        )

    llm = LLMClient(base_url="https://llm", api_key="k", model="m", transport=httpx.MockTransport(handler))
    out, m10 = await run({"idea": IDEA, "profile": PROFILE, "evidence": EV}, llm=llm)
    assert out["estimate_by"] == "llm" and out["facts"]["estimated_hours"] == 340
    feas = next(p for p in m10.payloads if p["dimension"] == "feasibility")
    assert feas["features"]["estimated_hours"] == 340 and feas["features"]["hours_margin"] < 0
    assert out["llm_calls"][0]["prompt"] == "effort_estimator@v1" and out["cost_usd"] > 0


async def test_student_answer_overrides_estimate():
    out, _ = await run({"idea": IDEA, "profile": PROFILE, "evidence": EV, "hours_override": 60})
    assert out["facts"]["estimated_hours"] == 60 and out["estimate_by"] == "student"


async def test_rubrics_endpoint():
    app.state.llm = LLMClient(base_url="", model="", record_mode="off")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://m9") as c:
        r = (await c.get("/rubrics")).json()
    assert "complaint_count" in r["demand_pain"] and "hours_margin" in r["feasibility"]
