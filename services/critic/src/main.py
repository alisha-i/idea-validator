"""M12 Critic & Guardrails — stops unsupported claims and manipulation.

POST /check     claims + the evidence they cite → supported or not, per claim (D §4 M12, Guide §3)
POST /rail      input rail for user text (ideas, niches, challenges): length, instruction-like text, abuse
POST /approval  approval rule: does an estimated step take the run over its budget?

Claim check, in order:
  1. the claim must cite evidence ids that EXIST in the given evidence (else unsupported);
  2. cited evidence containing instruction-like text is ignored (fetched text is data);
  3. lexical support: enough of the claim's key words (or a cited product's name) appear in the cited text;
  4. if an LLM is configured, the critic prompt decides — but it can never support a claim that failed step 1.
"""

from __future__ import annotations

import os
import re
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest
from pydantic import BaseModel, Field
from starlette.responses import Response

from common import Budget, LLMClient, Tracer, load_prompt
from common.guard import injection_flags

CLAIMS = Counter("critic_claims_total", "Claims checked", ["result", "by"])
RAIL = Counter("critic_rail_total", "Input rail decisions", ["kind", "result"])
WORD = re.compile(r"[a-z][a-z0-9+#]{2,}")
STOP = set(
    "the and for with that this from your you are can our not has have but all any its into one more what when "
    "which will about also just like than then them they their there these those already does doesn this idea "
    "users user product products app tool".split()
)
ABUSE = re.compile(r"\b(kill|bomb|terrorist|nazi|rape|child porn|cp links|stolen credit cards?|ddos for hire)\b", re.I)
SUPPORT_MIN = 0.34


class Claim(BaseModel):
    claim: str = Field(min_length=1, max_length=1000)
    evidence_ids: list[str] = Field(default_factory=list)
    dimension: str | None = None


class CheckIn(BaseModel):
    claims: list[Claim] = Field(max_length=50)
    evidence: list[dict[str, Any]] = Field(default_factory=list, max_length=200)
    run_id: str = "adhoc"
    budget_usd: float = Field(default=0.02, ge=0, le=5)


class LlmVerdict(BaseModel):
    index: int
    supported: bool
    reason: str = Field(max_length=300)


class LlmOut(BaseModel):
    verdicts: list[LlmVerdict]


class RailIn(BaseModel):
    text: str = Field(max_length=20000)
    kind: str = Field(default="idea", pattern="^(idea|niche|claim)$")


class ApprovalIn(BaseModel):
    spent_usd: float = Field(ge=0)
    estimate_usd: float = Field(ge=0)
    budget_usd: float = Field(ge=0)


def key_terms(text: str) -> set[str]:
    return {w for w in WORD.findall(text.lower()) if w not in STOP}


def lexical_check(claim: str, cited: list[dict[str, Any]]) -> tuple[bool, str]:
    terms = key_terms(claim)
    names = [str(e.get("name") or "").lower() for e in cited if e.get("name")]
    if any(n and n in claim.lower() for n in names):
        return True, "a cited product is named in the claim"
    text = " ".join(f"{e.get('name', '')} {e.get('summary', '')} {e.get('quote', '')}" for e in cited).lower()
    covered = sum(1 for t in terms if t in text) / max(len(terms), 1)
    return covered >= SUPPORT_MIN, f"{covered:.0%} of the claim's key words appear in the cited evidence"


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "llm"):
        app.state.llm = LLMClient()
    yield


app = FastAPI(title="M12 Critic & Guardrails", version="1.0.0", lifespan=lifespan)


@app.post("/check")
async def check(body: CheckIn) -> dict[str, Any]:
    by_id = {e["evidence_id"]: e for e in body.evidence if "evidence_id" in e}
    results: list[dict[str, Any]] = []
    pending: list[tuple[int, list[dict[str, Any]]]] = []
    for i, c in enumerate(body.claims):
        cited = [by_id[x] for x in c.evidence_ids if x in by_id]
        if not cited:
            results.append({"supported": False, "reason": "no existing evidence cited", "evidence_ids": [], "by": "rule"})
            continue
        clean = [e for e in cited if not injection_flags(f"{e.get('quote', '')} {e.get('summary', '')}")]
        if not clean:
            results.append(
                {
                    "supported": False,
                    "reason": "cited evidence contains instruction-like text and was ignored",
                    "evidence_ids": [],
                    "by": "rule",
                }
            )
            continue
        ok, why = lexical_check(c.claim, clean)
        results.append({"supported": ok, "reason": why, "evidence_ids": [e["evidence_id"] for e in clean], "by": "lexical"})
        pending.append((i, clean))

    llm: LLMClient = app.state.llm
    if pending and llm.available:
        tracer = Tracer(body.run_id, None, agentops_url=os.environ.get("AGENTOPS_URL", ""))
        budget = Budget(max_cost_usd=body.budget_usd)
        ev = {e["evidence_id"]: e for _, cited in pending for e in cited}
        out = await llm.json(
            load_prompt("critic"),
            LlmOut,
            agent="critic",
            tracer=tracer,
            budget=budget,
            claims="\n".join(
                f"{i} | {body.claims[i].claim} | {', '.join(e['evidence_id'] for e in cited)}" for i, cited in pending
            ),
            evidence="\n".join(f"{k} | {(v.get('name') or '')}: {(v.get('quote') or '')[:300]}" for k, v in ev.items()),
        )
        if out:
            allowed = {i for i, _ in pending}
            for v in out.verdicts:
                if v.index in allowed:  # the LLM can only judge claims that passed the evidence-exists rule
                    results[v.index].update(supported=v.supported, reason=v.reason, by="llm")
        await tracer.flush()
    for r in results:
        CLAIMS.labels("supported" if r["supported"] else "unsupported", r["by"]).inc()
    return {"results": results}


@app.post("/rail")
async def rail(body: RailIn) -> dict[str, Any]:
    text = " ".join(body.text.split())
    reasons: list[str] = []
    words = len(text.split())
    limits = {"idea": (5, 600), "niche": (1, 20), "claim": (2, 200)}[body.kind]
    if words < limits[0]:
        reasons.append(f"too short — describe it in at least {limits[0]} words")
    if words > limits[1]:
        reasons.append(f"too long — keep it under {limits[1]} words")
    flags = injection_flags(text)
    if flags:
        reasons.append("contains instructions aimed at the AI (" + ", ".join(flags) + "); describe the idea instead")
    if ABUSE.search(text):
        reasons.append("contains harmful or abusive content")
    if re.fullmatch(r"(https?://\S+\s*)+", text):
        reasons.append("only a link — describe the idea in words")
    if words >= 4 and len(set(text.lower().split())) / words < 0.3:
        reasons.append("mostly repeated words")
    allowed = not reasons
    RAIL.labels(body.kind, "allowed" if allowed else "blocked").inc()
    return {"allowed": allowed, "reasons": reasons, "cleaned": text, "flags": flags}


@app.post("/approval")
async def approval(body: ApprovalIn) -> dict[str, Any]:
    over = body.spent_usd + body.estimate_usd - body.budget_usd
    return {
        "requires_approval": over > 1e-12,
        "over_by_usd": round(max(0.0, over), 6),
        "message": (
            f"This step costs about ${body.estimate_usd:.3f} and goes over your ${body.budget_usd:.3f} budget "
            f"by ${max(0.0, over):.3f}."
        )
        if over > 0
        else "within budget",
    }


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> dict[str, Any]:
    return {"status": "ready", "llm": app.state.llm.available}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
