"""M9 Validation agents — four scorers in parallel (D §4 M9).

    demand_scorer       → demand_pain
    competition_scorer  → competition, differentiation
    feasibility_scorer  → feasibility, learning        (both are "for this student")
    risk_scorer         → risk

Each scorer gets ONLY the computed features its rubric lists (``rubrics/<dimension>.yaml``: features), the evidence,
and calls M10 for the model judgment. Every score must cite evidence ids that were given, otherwise it abstains.
The effort estimate behind the feasibility gate comes from the LLM effort estimator when available (else a heuristic).
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Any

import httpx
import yaml
from fastapi import FastAPI
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field
from starlette.responses import Response

from common import Budget, LLMClient, Tracer, load_prompt
from common.features import COMPLAINT, compute_features
from contracts import DIMENSION_ORDER, Dimension, DimensionScore, StudentProfile


def _repo_root(levels: int) -> Path:
    """Repo root when running from a checkout; "/" inside the slim images, where the Dockerfile copies config,
    rubrics and prompts to /config, /rubrics and /prompts (/app/src/main.py has too few parents — Day 3b crash)."""
    parents = Path(__file__).resolve().parents
    return parents[levels] if len(parents) > levels else Path("/")


SCORER_URL = os.environ.get("SCORER_URL", "http://scorer:8000")
RUBRIC_DIR = Path(os.environ.get("RUBRIC_DIR", _repo_root(3) / "rubrics"))
RUBRIC_SET = os.environ.get("RUBRIC_SET_VERSION", "r1")
GROUPS: dict[str, list[Dimension]] = {
    "demand_scorer": [Dimension.DEMAND_PAIN],
    "competition_scorer": [Dimension.COMPETITION, Dimension.DIFFERENTIATION],
    "feasibility_scorer": [Dimension.FEASIBILITY, Dimension.LEARNING],
    "risk_scorer": [Dimension.RISK],
}
SENSITIVE = re.compile(r"\b(health|medical|children|kids|minors|payment|bank|personal data|location|biometric)", re.I)
PLATFORM = re.compile(r"\b(scrap\w*|instagram|tiktok|linkedin|whatsapp|twitter|x api|facebook|youtube api|reddit api)\b", re.I)
TECH = [
    "ai",
    "llm",
    "react",
    "kubernetes",
    "docker",
    "fastapi",
    "rag",
    "computer vision",
    "mobile",
    "flutter",
    "next.js",
    "graphql",
    "realtime",
    "websocket",
    "postgres",
    "machine learning",
    "chrome extension",
    "rust",
    "go",
]

SCORES = Counter("validators_scores_total", "Scores", ["dimension", "result"])
LAT = Histogram("validators_scorer_seconds", "Scorer latency", ["agent"])


class ScoreIn(BaseModel):
    run_id: str = "adhoc"
    idea: str = Field(min_length=5, max_length=6000)
    profile: dict[str, Any]
    evidence: list[dict[str, Any]] = Field(default_factory=list, max_length=200)
    only: list[Dimension] | None = None  # re-score only what changed (what-if)
    niche: dict[str, Any] | None = None  # from M7: status, growth, competition
    hours_override: float | None = None  # the student's own answer to the clarifying question
    budget_usd: float = Field(default=0.05, ge=0, le=5)


class EffortOut(BaseModel):
    hours: float = Field(ge=5, le=5000)
    components: list[str] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)


@lru_cache(maxsize=16)
def rubric_features(dim: str) -> list[str]:
    path = RUBRIC_DIR / f"{dim}.yaml"
    if not path.exists():
        return []
    return list(yaml.safe_load(path.read_text(encoding="utf-8")).get("features", []))


def all_features(
    idea: str, profile: StudentProfile, evidence: list[dict[str, Any]], base: dict[str, Any], niche: dict[str, Any] | None
) -> dict[str, Any]:
    related = [e for e in evidence if (e.get("relevance") or 0) >= 3]
    mature = {e["card_id"] for e in related if (e.get("stars") or 0) >= 500}
    text = idea.lower()
    skills = {s.lower() for s in profile.skills}
    new_skills = [t for t in TECH if re.search(rf"\b{re.escape(t)}\b", text) and t not in skills]
    interests = {i.lower() for i in profile.interests}
    return base | {
        "trend_growth": (niche or {}).get("growth", 0.0),
        "niche_status": (niche or {}).get("status"),
        "competitor_stage": len(mature),
        "competitor_funding": None,
        "gap_complaints": sum(1 for e in related if COMPLAINT.search(e.get("quote", ""))),
        "missing_features": sum(
            1 for e in evidence if re.search(r"please add|feature request|would be (great|nice)", e.get("quote", ""), re.I)
        ),
        "duplicate_similarity": 1.0 if base.get("duplicate_product") else 0.0,
        "compute_need": "gpu" if re.search(r"\b(train|fine-tun|computer vision|video)\b", text) else "cpu",
        "compute": profile.compute.value,
        "sensitive_data": sorted({m.lower() for m in SENSITIVE.findall(idea)}),
        "platform_dependency": sorted({m.lower() for m in PLATFORM.findall(idea)}),
        "new_skills": new_skills,
        "goal": profile.goal.value,
        "interest_match": sum(1 for i in interests if i in text),
    }


def features_for(dim: Dimension, feats: dict[str, Any]) -> dict[str, Any]:
    keep = set(rubric_features(dim.value)) | {"n_sources", "n_platforms"}  # evidence counts are always visible
    return {k: v for k, v in feats.items() if k in keep}


def abstain(dim: Dimension, reason: str) -> DimensionScore:
    return DimensionScore(
        dimension=dim,
        score=0,
        confidence=0,
        evidence_ids=[],
        abstained=True,
        reason=reason,
        rubric_version=f"{dim.value}@{RUBRIC_SET}",
        model="none",
    )


async def score_one(
    agent: str,
    dim: Dimension,
    body: ScoreIn,
    feats: dict[str, Any],
    calls: list[dict[str, Any]],
    transport: httpx.AsyncBaseTransport | None,
) -> DimensionScore:
    valid = {e["evidence_id"] for e in body.evidence}
    payload = {
        "dimension": dim.value,
        "rubric_version": f"{dim.value}@{RUBRIC_SET}",
        "idea": body.idea,
        "profile": body.profile,
        "features": features_for(dim, feats),
        "evidence": [
            {k: e[k] for k in ("evidence_id", "card_id", "quote", "source", "url", "name", "relevance") if k in e}
            for e in body.evidence[:20]
        ],
    }
    t0 = time.perf_counter()
    info: dict[str, Any] = {
        "agent": agent,
        "dimension": dim.value,
        "model": None,
        "cost_usd": 0.0,
        "tokens": 0,
        "retries": 0,
        "error": None,
    }
    try:
        async with httpx.AsyncClient(timeout=60, transport=transport) as c:
            r = await c.post(f"{SCORER_URL}/score", json=payload)
            if r.status_code >= 500:  # one retry on a server error
                info["retries"] = 1
                r = await c.post(f"{SCORER_URL}/score", json=payload)
        r.raise_for_status()
        raw = r.json()
        info.update(
            model=raw.get("model"),
            cost_usd=float(raw.get("cost_usd", 0)),
            tokens=int(raw.get("tokens_in", 0)) + int(raw.get("tokens_out", 0)),
        )
        s = DimensionScore.model_validate(
            {k: v for k, v in raw.items() if k not in ("cost_usd", "tokens_in", "tokens_out", "fallback_from", "retries")}
        )
        real = [i for i in s.evidence_ids if i in valid]
        if not s.abstained and not real:
            s = abstain(dim, "scorer cited evidence that does not exist")
        else:
            s = s.model_copy(update={"evidence_ids": real})
    except (httpx.HTTPError, ValueError) as e:
        info["error"] = f"{type(e).__name__}: {str(e)[:120]}"
        s = abstain(dim, "scorer unavailable or returned invalid output")
    info["latency_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    info["abstained"] = s.abstained
    calls.append(info)
    LAT.labels(agent).observe(info["latency_ms"] / 1000)
    SCORES.labels(dim.value, "abstained" if s.abstained else "scored").inc()
    return s


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "llm"):
        app.state.llm = LLMClient()
    if not hasattr(app.state, "transport"):
        app.state.transport = None
    yield


app = FastAPI(title="M9 Validation agents", version="1.0.0", lifespan=lifespan)


@app.post("/score")
async def score(body: ScoreIn) -> dict[str, Any]:
    profile = StudentProfile.model_validate(body.profile)
    tracer = Tracer(body.run_id, None, agentops_url=os.environ.get("AGENTOPS_URL", ""))
    budget = Budget(max_cost_usd=body.budget_usd)
    facts, base = compute_features(body.idea, profile, body.evidence, hours_override=body.hours_override)
    estimate_by = "heuristic" if body.hours_override is None else "student"
    if body.hours_override is None:
        effort = await app.state.llm.json(
            load_prompt("effort_estimator"),
            EffortOut,
            agent="feasibility_scorer",
            tracer=tracer,
            budget=budget,
            idea=body.idea,
            skills=", ".join(profile.skills),
            team=profile.team_size,
        )
        if effort:
            facts = facts.model_copy(
                update={"estimated_hours": effort.hours, "risk_blockers": sorted(set(facts.risk_blockers) | set(effort.blockers))}
            )
            base |= {
                "estimated_hours": effort.hours,
                "effort_components": effort.components,
                "hours_margin": round((profile.available_hours - effort.hours) / max(effort.hours, 1), 3),
                "risk_blockers": facts.risk_blockers,
            }
            estimate_by = "llm"
    feats = all_features(body.idea, profile, body.evidence, base | {"duplicate_product": facts.duplicate_product}, body.niche)
    calls: list[dict[str, Any]] = []

    async def group(agent: str, dims: list[Dimension]) -> list[DimensionScore]:
        out = []
        for d in dims:
            if body.only is None or d in body.only:
                out.append(await score_one(agent, d, body, feats, calls, app.state.transport))
        return out

    results = await asyncio.gather(*(group(a, ds) for a, ds in GROUPS.items()))
    scores = {s.dimension: s for batch in results for s in batch}
    await tracer.flush()
    return {
        "scores": [scores[d].model_dump(mode="json") for d in DIMENSION_ORDER if d in scores],
        "facts": facts.model_dump(mode="json"),
        "features": feats,
        "estimate_by": estimate_by,
        "calls": calls,
        "cost_usd": round(budget.cost_usd + sum(c["cost_usd"] for c in calls), 6),
        "llm_calls": [
            {"agent": r.agent, "prompt": r.tool, "model": r.model, "cost_usd": r.cost_usd, "error": r.error}
            for r in tracer.records
        ],
    }


@app.get("/rubrics")
async def rubrics() -> dict[str, list[str]]:
    return {d.value: rubric_features(d.value) for d in DIMENSION_ORDER}


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> dict[str, Any]:
    return {"status": "ready", "rubrics": len([d for d in DIMENSION_ORDER if rubric_features(d.value)])}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
