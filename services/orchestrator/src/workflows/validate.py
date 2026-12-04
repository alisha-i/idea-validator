"""Validate workflow (D §3.2, Fig. 3) as an explicit state machine.

INTAKE → [CLARIFY] → EVIDENCE → [APPROVAL → DEEP_SEARCH] → SCORING → VERDICT → CHALLENGE → STABILITY → CARD → DONE

Follow-up runs reuse the same machine and re-run only what changed:
  * whatif    → re-score only the dimensions the change touches, then VERDICT → STABILITY → CARD
  * challenge → no re-scoring; the critic checks the claim, then VERDICT → STABILITY → CARD
"""

from __future__ import annotations

import re
from enum import Enum
from typing import Any

from contracts import DIMENSION_ORDER, Dimension, DimensionScore, IdeaFacts, StudentProfile, TraceKind, VerdictRequest

from ..agents import critic_check, run_scorers, score_via_validators, skeptic_objections
from ..clients import ServiceError, Services
from ..config import get_settings
from ..evidence import compute_features, estimate_hours, snapshot_search
from ..fsm import Context, StateMachine


class V(str, Enum):
    INTAKE = "intake"
    CLARIFY = "clarify"
    EVIDENCE = "evidence"
    APPROVAL = "approval"
    DEEP_SEARCH = "deep_search"
    SCORING = "scoring"
    VERDICT = "verdict"
    CHALLENGE = "challenge"
    STABILITY = "stability"
    CARD = "card"
    DONE = "done"


TRANSITIONS: dict[V, set[V]] = {
    V.INTAKE: {V.CLARIFY, V.EVIDENCE},
    V.CLARIFY: {V.EVIDENCE},
    V.EVIDENCE: {V.APPROVAL, V.DEEP_SEARCH, V.SCORING},
    V.APPROVAL: {V.DEEP_SEARCH, V.SCORING},
    V.DEEP_SEARCH: {V.SCORING},
    V.SCORING: {V.VERDICT},
    V.VERDICT: {V.CHALLENGE, V.STABILITY},
    V.CHALLENGE: {V.VERDICT, V.STABILITY},
    V.STABILITY: {V.CARD},
    V.CARD: {V.DONE},
}

HOURS_Q = "q_hours"


class ValidateWorkflow(StateMachine[V]):
    name = "validate"

    def __init__(self, services: Services):
        self.services = services
        super().__init__(
            V.INTAKE,
            {V.DONE},
            TRANSITIONS,
            {
                V.INTAKE: self.intake,
                V.CLARIFY: self.clarify,
                V.EVIDENCE: self.evidence,
                V.APPROVAL: self.approval,
                V.DEEP_SEARCH: self.deep_search,
                V.SCORING: self.scoring,
                V.VERDICT: self.verdict,
                V.CHALLENGE: self.challenge,
                V.STABILITY: self.stability,
                V.CARD: self.card,
            },
        )

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def profile(ctx: Context) -> StudentProfile:
        return StudentProfile.model_validate(ctx.payload["profile"])

    @staticmethod
    def kind(ctx: Context) -> str:
        return ctx.payload.get("kind", "validate")

    # ------------------------------------------------------------------ states
    async def intake(self, ctx: Context) -> V:
        idea = ctx.payload["idea_text"]
        ctx.data["idea"] = idea
        prev = ctx.payload.get("previous_verdict")
        if self.kind(ctx) in ("whatif", "challenge") and prev:
            # re-use evidence from the previous version; only what changed is recomputed
            ctx.data["prev_scores"] = {
                Dimension(s["dimension"]): DimensionScore.model_validate(s) for s in prev.get("scores", [])
            }
            return V.EVIDENCE
        # U5: ask only questions whose answer can change the result (value-of-information check)
        profile = self.profile(ctx)
        est = estimate_hours(idea)
        low, high = est * 0.6, est * 1.6
        avail = profile.available_hours
        changes_result = low <= avail < high  # the feasibility gate flips somewhere inside the plausible range
        explicit = re.search(r"\b\d{2,4}\s*(h|hrs|hours)\b", idea.lower())
        await ctx.tracer.record(
            "intake",
            TraceKind.DECISION,
            tool="question_value",
            input={"estimate_h": est, "range": [low, high], "available_h": avail},
            output={"ask_hours": bool(changes_result and not explicit)},
        )
        ctx.data["hours_estimate"] = est
        return V.CLARIFY if changes_result and not explicit else V.EVIDENCE

    async def clarify(self, ctx: Context) -> V:
        s = get_settings()
        profile = self.profile(ctx)
        q = {
            "question_id": HOURS_Q,
            "kind": "number",
            "text": "Roughly how many hours do you think the core version of this idea needs?",
            "why": (
                f"Your profile has {profile.available_hours:.0f} hours; our estimate is "
                f"{ctx.data['hours_estimate']:.0f} h, and the answer decides whether it fits."
            ),
            "options": [round(ctx.data["hours_estimate"] * f) for f in (0.6, 1.0, 1.6)],
        }
        fut = ctx.control.expect_answer(HOURS_Q)
        await ctx.emit("question", q, agent="intake")
        try:
            import asyncio

            answer = await asyncio.wait_for(fut, timeout=s.answer_timeout_s)
            m = re.search(r"\d+(\.\d+)?", answer)
            if m:
                ctx.data["hours_override"] = float(m.group())
            ctx.data.setdefault("qa", []).append({"q": q["text"], "a": answer})
        except TimeoutError:
            ctx.data.setdefault("qa", []).append({"q": q["text"], "a": None, "note": "no answer — estimate used"})
        await ctx.tracer.record("intake", TraceKind.DECISION, tool="answer", input=HOURS_Q, output=ctx.data.get("hours_override"))
        return V.EVIDENCE

    async def evidence(self, ctx: Context) -> V:
        idea, profile = ctx.data["idea"], self.profile(ctx)
        async with ctx.tracer.span("retriever", "search_kb", input={"query": idea[:200]}) as span:
            results = await self.services.search({"query": idea, "k": 12, "filters": {}})
            source = "kb"
            if results is None:
                results, source = snapshot_search(idea), "snapshot"
            span["output"] = {"n": len(results), "source": source}
            span["cache_hit"] = False
        ctx.data["evidence"], ctx.data["evidence_source"] = results, source
        self._features(ctx, profile)
        facts: IdeaFacts = ctx.data["facts"]
        await ctx.emit(
            "evidence",
            {"n_items": len(results), "n_sources": facts.n_sources, "n_platforms": facts.n_platforms, "source": source},
            agent="retriever",
        )
        if self.kind(ctx) != "validate":
            return V.SCORING
        thin = facts.n_sources < 3 or facts.n_platforms < 2
        if not thin:
            return V.SCORING
        if ctx.budget.would_exceed(get_settings().deep_search_cost_usd):
            return V.APPROVAL
        return V.DEEP_SEARCH

    def _features(self, ctx: Context, profile: StudentProfile) -> None:
        facts, feats = compute_features(
            ctx.data["idea"], profile, ctx.data["evidence"], hours_override=ctx.data.get("hours_override")
        )
        ctx.data["facts"], ctx.data["features"] = facts, feats

    async def approval(self, ctx: Context) -> V:
        """U4: state the cost and wait before going over budget."""
        import asyncio

        s = get_settings()
        cost = s.deep_search_cost_usd
        fut = ctx.control.expect_approval()
        await ctx.emit(
            "approval_required",
            {
                "action": "deep_search",
                "estimated_cost_usd": cost,
                **ctx.budget.snapshot(),
                "message": (
                    f"Evidence is thin. A deep search across sources costs about ${cost:.3f}, "
                    f"which goes over your ${ctx.budget.limit_usd:.3f} budget. Approve?"
                ),
            },
            agent="orchestrator",
        )
        try:
            ok = await asyncio.wait_for(fut, timeout=s.approval_timeout_s)
        except TimeoutError:
            ok = False
        await ctx.tracer.record(
            "orchestrator", TraceKind.DECISION, tool="approval", input={"cost_usd": cost}, output="approved" if ok else "declined"
        )
        if ok:
            ctx.budget.approve_extra(cost)
            return V.DEEP_SEARCH
        ctx.data.setdefault("notes", []).append("Deep search declined — verdict uses existing evidence only.")
        return V.SCORING

    async def deep_search(self, ctx: Context) -> V:
        """On-demand scouting: M4 fetches fresh records through M5, M6 ingests them, then we search again."""
        s = get_settings()
        idea = ctx.data["idea"]
        scouted: dict | None = None
        async with ctx.tracer.span("scouts", "deep_search", input={"query": idea[:200]}) as span:
            try:
                scouted = await self.services.scout(
                    {"query": _search_terms(idea), "limit": 30, "ingest_now": True, "run_id": ctx.run_id}
                )
            except ServiceError as e:
                ctx.data.setdefault("notes", []).append(f"Deep search unavailable ({e}); existing evidence used.")
            more = await self.services.search({"query": idea, "k": 30, "filters": {}})
            if more is None:
                more = snapshot_search(idea, k=30)
            known = {e["evidence_id"] for e in ctx.data["evidence"]}
            added = [e for e in more if e["evidence_id"] not in known]
            ctx.data["evidence"] = ctx.data["evidence"] + added
            span["output"] = {
                "added_evidence": len(added),
                "scouted": {k: scouted.get(k) for k in ("records", "requests", "sources")} if scouted else None,
            }
            span["cost_usd"] = s.deep_search_cost_usd
        pages = int((scouted or {}).get("requests", 10))
        ctx.budget.charge(cost_usd=s.deep_search_cost_usd, steps=0, pages=min(pages, s.max_pages))
        await ctx.cost_update()
        self._features(ctx, self.profile(ctx))
        return V.SCORING

    async def scoring(self, ctx: Context) -> V:
        profile = self.profile(ctx)
        prev: dict[Dimension, DimensionScore] | None = ctx.data.get("prev_scores")
        kind = self.kind(ctx)
        if kind == "challenge" and prev:
            ctx.data["scores"] = dict(prev)  # nothing re-scored
            return V.VERDICT
        only = None
        if kind == "whatif" and prev:
            change = ctx.payload.get("change", {})
            only = {Dimension(d) for d in change.get("apply_scores", {})}
        if self.services.has_validators:
            new, meta = await score_via_validators(
                ctx, self.services, ctx.data["idea"], profile, ctx.data["evidence"], only, ctx.data.get("hours_override")
            )
            if meta.get("facts") and kind != "whatif":  # M9's facts include the LLM effort estimate + blockers
                ctx.data["facts"] = IdeaFacts.model_validate(meta["facts"])
                ctx.data["features"] = meta.get("features") or ctx.data["features"]
                ctx.data["niche"] = meta.get("niche")
                ctx.data["estimate_by"] = meta.get("estimate_by")
        else:
            new = await run_scorers(
                ctx, self.services, ctx.data["idea"], profile, ctx.data["evidence"], ctx.data["features"], only=only
            )
        scores = dict(prev or {}) | new
        if kind == "whatif":
            # The change is applied to the idea text and the affected scorers re-run. If a re-run scorer does not
            # reach the engine's target, the engine's target stands only when the scorer abstained (no evidence).
            for d, target in ctx.payload.get("change", {}).get("apply_scores", {}).items():
                dim = Dimension(d)
                cur = scores.get(dim)
                if cur is None or cur.abstained:
                    base = (prev or {}).get(dim)
                    if base is not None:
                        scores[dim] = base.model_copy(
                            update={"score": float(target), "reason": f"target from applied change: {base.reason}"}
                        )
        ctx.data["scores"] = scores
        return V.VERDICT

    async def verdict(self, ctx: Context) -> V:
        profile = self.profile(ctx)
        facts: IdeaFacts = ctx.data["facts"]
        if self.kind(ctx) == "whatif":
            for k, v in ctx.payload.get("change", {}).get("apply_facts", {}).items():
                facts = facts.model_copy(update={k: v})
        scores = [ctx.data["scores"][d] for d in DIMENSION_ORDER]
        req = VerdictRequest(
            idea_id=ctx.payload.get("idea_id", "idea_tmp"),
            version=ctx.payload.get("version", 1),
            run_id=ctx.run_id,
            profile=profile,
            scores=scores,
            facts=facts,
            accepted_objections=[Dimension(o) for o in ctx.data.get("accepted", [])],
        )
        async with ctx.tracer.span(
            "verdict_engine", "verdict", input={"version": req.version, "accepted": ctx.data.get("accepted", [])}
        ) as span:
            v = await self.services.verdict(req.model_dump(mode="json"))
            span["output"] = {"verdict": v["verdict"], "score": v.get("score"), "stability": v.get("stability")}
        # the full engine input, unclipped: `scripts/replay.py <run_id>` feeds it to M11 again and must get the same verdict
        await ctx.tracer.record(
            "verdict_engine", TraceKind.DECISION, tool="verdict_request", input=req.model_dump(mode="json"),
            output={"verdict": v["verdict"], "score": v.get("score"), "stability": v.get("stability")}, clip=False,
        )
        ctx.data["verdict"] = v
        await ctx.emit(
            "verdict",
            {
                "verdict": v["verdict"],
                "score": v.get("score"),
                "stability": v.get("stability"),
                "preliminary": "challenged" not in ctx.data,
            },
            agent="verdict_engine",
        )
        if "challenged" in ctx.data or self.kind(ctx) == "whatif":
            return V.STABILITY  # what-if re-runs only the changed scorers + engine
        return V.CHALLENGE

    async def challenge(self, ctx: Context) -> V:
        """Skeptic objects; the critic keeps only evidence-backed objections (D §5.3)."""
        ctx.data["challenged"] = True
        evidence = ctx.data["evidence"]
        if self.kind(ctx) == "challenge":
            claim = {
                "dimension": ctx.payload["dimension"],
                "claim": ctx.payload["claim"],
                "evidence_ids": ctx.data["scores"][Dimension(ctx.payload["dimension"])].evidence_ids,
            }
            [res] = await critic_check(ctx, self.services, [claim], evidence)
            # the user challenges a claim behind a score: if its evidence does not back it, the claim is removed
            # and the score is penalised like an accepted objection; if it is backed, the critic defends it.
            decision = "defended" if res["supported"] else "removed"
            ctx.data["challenge_result"] = {**claim, "decision": decision, "reason": res["reason"]}
            if decision == "removed":
                ctx.data["accepted"] = [claim["dimension"]]
            await ctx.emit("challenge", ctx.data["challenge_result"], agent="critic")
            return V.VERDICT if decision == "removed" else V.STABILITY
        objections = skeptic_objections(ctx.data["scores"], evidence, ctx.data["features"])
        await ctx.tracer.record("skeptic", TraceKind.LLM_CALL, tool="object", output=objections)
        checked = await critic_check(ctx, self.services, objections, evidence) if objections else []
        accepted = [c["dimension"] for c in checked if c["supported"]]
        ctx.data["objections"] = checked
        ctx.data["accepted"] = accepted
        await ctx.emit("challenge", {"objections": checked, "accepted": accepted}, agent="critic")
        return V.VERDICT if accepted else V.STABILITY

    async def stability(self, ctx: Context) -> V:
        v = ctx.data["verdict"]
        await ctx.tracer.record(
            "verdict_engine",
            TraceKind.DECISION,
            tool="sensitivity",
            output={"stability": v.get("stability"), **v.get("sensitivity", {})},
        )
        return V.CARD

    async def card(self, ctx: Context) -> V:
        evidence = ctx.data["evidence"]
        cited = {i for s in ctx.data["verdict"].get("scores", []) for i in s.get("evidence_ids", [])}
        ctx.data["result"] = {
            "verdict": ctx.data["verdict"],
            "evidence": [e for e in evidence if e["evidence_id"] in cited] or evidence[:10],
            "evidence_source": ctx.data.get("evidence_source"),
            "features": ctx.data.get("features"),
            "niche": ctx.data.get("niche"),
            "estimate_by": ctx.data.get("estimate_by", "heuristic"),
            "facts": ctx.data["facts"].model_dump(mode="json"),
            "objections": ctx.data.get("objections", []),
            "challenge": ctx.data.get("challenge_result"),
            "qa": ctx.data.get("qa", []),
            "notes": ctx.data.get("notes", []) + ctx.data.get("warnings", []),
            "budget": ctx.budget.snapshot(),
            "path": list(ctx.path),
        }
        return V.DONE


def summarize_for_discover(result: dict[str, Any]) -> dict[str, Any]:
    v = result["verdict"]
    return {"verdict": v, "reason": v.get("reason", ""), "score": v.get("score")}


def _search_terms(idea: str, n: int = 6) -> str:
    """A short keyword query for the scouts (APIs search better with a few strong words than with a paragraph)."""
    from ..evidence import tokens

    words = [w for w in re.findall(r"[a-z0-9]+", idea.lower()) if w in tokens(idea)]
    seen: list[str] = []
    for w in words:
        if w not in seen:
            seen.append(w)
    return " ".join(seen[:n])
