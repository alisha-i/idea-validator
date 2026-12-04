"""Discover workflow (D §3.1, Fig. 2).

NICHES → IDEATE → GAPS → SKEPTIC → CRITIC → (repeat ≤ 3 rounds while ideas are dropped) → VALIDATE → RESULT → DONE

Baseline agents are deterministic and evidence-driven (every idea cites gap evidence; an idea the
Skeptic defeats with evidence is dropped). Phase 3 swaps in LLM agents (M7 analyst, M8 ideation)
behind the same state machine.
"""

from __future__ import annotations

from collections import Counter
from enum import Enum
from typing import Any

from contracts import StudentProfile, TraceKind

from ..clients import Services
from ..config import get_settings
from ..evidence import COMPLAINT, duplicate_of, load_snapshot, snapshot_search
from ..fsm import Context, RunControl, StateMachine
from .validate import ValidateWorkflow


class Dv(str, Enum):
    NICHES = "niches"
    IDEATE = "ideate"
    GAPS = "gaps"
    SKEPTIC = "skeptic"
    CRITIC = "critic"
    VALIDATE = "validate"
    RESULT = "result"
    DONE = "done"


TRANSITIONS: dict[Dv, set[Dv]] = {
    Dv.NICHES: {Dv.IDEATE},
    Dv.IDEATE: {Dv.GAPS},
    Dv.GAPS: {Dv.SKEPTIC},
    Dv.SKEPTIC: {Dv.CRITIC},
    Dv.CRITIC: {Dv.IDEATE, Dv.VALIDATE},
    Dv.VALIDATE: {Dv.RESULT},
    Dv.RESULT: {Dv.DONE},
}


class DiscoverWorkflow(StateMachine[Dv]):
    """Two implementations behind ONE state machine: with M7 + M8 + KB configured the agents debate on the real
    knowledge base ("agents" mode); otherwise deterministic baseline agents run on the bundled snapshot."""

    name = "discover"

    def __init__(self, services: Services):
        self.services = services
        super().__init__(
            Dv.NICHES,
            {Dv.DONE},
            TRANSITIONS,
            {
                Dv.NICHES: self.niches,
                Dv.IDEATE: self.ideate,
                Dv.GAPS: self.gaps,
                Dv.SKEPTIC: self.skeptic,
                Dv.CRITIC: self.critic,
                Dv.VALIDATE: self.validate,
                Dv.RESULT: self.result,
            },
        )

    @staticmethod
    def profile(ctx: Context) -> StudentProfile:
        return StudentProfile.model_validate(ctx.payload["profile"])

    async def niches(self, ctx: Context) -> Dv:
        if self.services.has_agents:
            return await self._niches_agents(ctx)
        profile = self.profile(ctx)
        wish = (ctx.payload.get("niche") or "").lower().strip()
        counts = Counter(t for c in load_snapshot() for t in c.get("niche_tags", []))
        wanted = [wish] if wish else [i for i in profile.interests if i in counts] or [n for n, _ in counts.most_common(3)]
        picked = [n for n in wanted if n in counts] or [n for n, _ in counts.most_common(2)]
        ctx.data.update(niches=picked, round=0, ideas=[], dropped=[])
        await ctx.tracer.record(
            "niche_analyst",
            TraceKind.TOOL_CALL,
            tool="pick_niches",
            input={"wish": wish, "interests": profile.interests},
            output=picked,
        )
        await ctx.emit("niches", {"niches": [{"name": n, "cards": counts[n]} for n in picked]}, agent="niche_analyst")
        return Dv.IDEATE

    async def ideate(self, ctx: Context) -> Dv:
        if self.services.has_agents:
            return await self._ideate_agents(ctx)
        """Ideator: one idea per recurring complaint (a gap), citing that complaint as evidence."""
        ctx.data["round"] += 1
        profile = self.profile(ctx)
        used = {i["gap_evidence"][0] for i in ctx.data["ideas"] + ctx.data["dropped"]}
        new = []
        for niche in ctx.data["niches"]:
            for card in load_snapshot():
                if niche not in card.get("niche_tags", []):
                    continue
                for qi, quote in enumerate(card.get("quotes", [])):
                    eid = f"{card['id']}#c{qi}"
                    if eid in used or not COMPLAINT.search(quote):
                        continue
                    who = card.get("customer") or "users"
                    stack = ", ".join(profile.skills[:2]) or "a simple web stack"
                    new.append(
                        {
                            "title": f"{quote.rstrip('.').split(' is ')[0][:60].capitalize()} — fixed for {who}",
                            "text": (
                                f'A focused tool for {who} that removes this pain: "{quote}". '
                                f"Built with {stack}, starting with one core workflow."
                            ),
                            "niche": niche,
                            "gap_evidence": [eid],
                            "related_card": card["id"],
                            "related_name": card["name"],
                        }
                    )
                    used.add(eid)
        target = ctx.payload.get("count", 5)
        ctx.data["ideas"].extend(new[: max(0, target * 2 - len(ctx.data["ideas"]))])
        await ctx.tracer.record(
            "ideator",
            TraceKind.LLM_CALL,
            tool="propose",
            input={"round": ctx.data["round"]},
            output=[i["title"] for i in new[:10]],
        )
        await ctx.emit("ideas_proposed", {"round": ctx.data["round"], "count": len(ctx.data["ideas"])}, agent="ideator")
        return Dv.GAPS

    async def gaps(self, ctx: Context) -> Dv:
        if self.services.has_agents:
            return await self._gaps_agents(ctx)
        """Gap Analyst: attach complaints / missing features from related cards."""
        for idea in ctx.data["ideas"]:
            ev = snapshot_search(idea["text"], k=6)
            extra = [
                e["evidence_id"] for e in ev if COMPLAINT.search(e["quote"]) and e["evidence_id"] not in idea["gap_evidence"]
            ]
            idea["gap_evidence"] = idea["gap_evidence"] + extra[:3]
        await ctx.tracer.record("gap_analyst", TraceKind.TOOL_CALL, tool="search_kb", output={"ideas": len(ctx.data["ideas"])})
        return Dv.SKEPTIC

    async def skeptic(self, ctx: Context) -> Dv:
        if self.services.has_agents:
            return await self._skeptic_agents(ctx)
        objections = []
        for idea in ctx.data["ideas"]:
            ev = snapshot_search(idea["text"], k=8)
            dup = duplicate_of(idea["text"], [e for e in ev if e["card_id"] != idea["related_card"]], threshold=0.6)
            if dup:
                eid = next(e["evidence_id"] for e in ev if e.get("name") == dup)
                objections.append({"title": idea["title"], "claim": f"'{dup}' already does this", "evidence_ids": [eid]})
        ctx.data["objections"] = objections
        await ctx.tracer.record("skeptic", TraceKind.LLM_CALL, tool="object", output=objections)
        return Dv.CRITIC

    async def critic(self, ctx: Context) -> Dv:
        if self.services.has_agents:
            return await self._critic_agents(ctx)
        """Critic keeps only objections backed by evidence; defeated ideas are dropped."""
        defeated = {o["title"] for o in ctx.data["objections"] if o["evidence_ids"]}
        ctx.data["dropped"] += [i for i in ctx.data["ideas"] if i["title"] in defeated]
        ctx.data["ideas"] = [i for i in ctx.data["ideas"] if i["title"] not in defeated]
        await ctx.emit(
            "debate_round",
            {"round": ctx.data["round"], "dropped": len(defeated), "survivors": len(ctx.data["ideas"])},
            agent="critic",
        )
        need_more = len(ctx.data["ideas"]) < ctx.payload.get("count", 5)
        if defeated and need_more and ctx.data["round"] < get_settings().max_debate_rounds:
            return Dv.IDEATE
        return Dv.VALIDATE

    async def validate(self, ctx: Context) -> Dv:
        """Survivors go through the Validate workflow (non-interactive: no questions, no approvals)."""
        survivors = ctx.data["ideas"][: ctx.payload.get("count", 5)]
        results = []
        for idea in survivors:
            idea.setdefault("text", f"{idea['title']}. {idea.get('pitch', '')} {idea.get('first_version_scope', '')}".strip())
            sub_payload = {
                "kind": "discover_item",
                "idea_text": idea["text"],
                "profile": ctx.payload["profile"],
                "idea_id": "idea_tmp",
                "version": 1,
            }
            sub = Context(
                run_id=ctx.run_id, payload=sub_payload, tracer=ctx.tracer, sink=ctx.sink, budget=ctx.budget, control=RunControl()
            )
            wf = ValidateWorkflow(self.services)
            sub.data["idea"] = idea["text"]
            await wf.evidence(sub)
            await wf.scoring(sub)  # the Ideator's own hour estimate is a claim, not the student's answer: not used
            await wf.verdict(sub)
            await wf.challenge(sub)
            if sub.data.get("accepted"):
                await wf.verdict(sub)
            v = sub.data["verdict"]
            results.append(idea | {"verdict": v, "reason": v.get("reason", ""), "score": v.get("score")})
        rank = {"GO": 3, "PIVOT": 2, "INSUFFICIENT_EVIDENCE": 1, "NO-GO": 0}
        results.sort(key=lambda r: (rank.get(r["verdict"]["verdict"], 0), r.get("score") or 0), reverse=True)
        ctx.data["results"] = results
        return Dv.RESULT

    async def result(self, ctx: Context) -> Dv:
        ctx.data["result"] = {
            "ideas": ctx.data["results"],
            "niches": ctx.data["niches"],
            "dropped": [
                {"title": d["title"], "gap_evidence": d.get("gap_evidence", []), "objection": d.get("objection")}
                for d in ctx.data["dropped"]
            ],
            "rounds": ctx.data["round"],
            "budget": ctx.budget.snapshot(),
            "debate": ctx.data.get("debate", []),
            "mode": "agents" if self.services.has_agents else "baseline",
        }
        return Dv.DONE

    # ================================================================== agents mode (M7 + M8 + KB + M12)
    async def _record(self, ctx: Context, out: dict[str, Any], agent: str) -> None:
        for c in out.get("calls", []):
            await ctx.tracer.record(
                c.get("agent", agent), TraceKind.LLM_CALL, tool=c.get("prompt"), model=c.get("model"), error=c.get("error")
            )
        ctx.budget.charge(cost_usd=float(out.get("cost_usd", 0.0)), tokens=int(out.get("tokens", 0)), steps=0)
        await ctx.cost_update()

    async def _niches_agents(self, ctx: Context) -> Dv:
        profile = self.profile(ctx)
        wish = (ctx.payload.get("niche") or "").strip()
        async with ctx.tracer.span("niche_analyst", "pick_niches", input={"wish": wish, "interests": profile.interests}) as sp:
            if wish:
                matched = await self.services.match_niches(wish, k=3)
                ids = [m["id"] for m in matched]
            else:
                ranked = await self.services.niches(profile.interests + profile.skills)
                # prefer niches matching interests, then rising ones, then larger ones
                ranked.sort(key=lambda n: (-n.get("interest_match", 0), n["status"] != "rising", -n["size"]))
                ids = [n["id"] for n in ranked if n.get("gaps", 0) > 0][:3] or [n["id"] for n in ranked[:3]]
            details = [await self.services.niche(i) for i in ids]
            sp["output"] = [d["name"] for d in details]
        ctx.data.update(niches=[d["name"] for d in details], niche_details=details, round=0, ideas=[], dropped=[])
        await ctx.emit(
            "niches",
            {
                "niches": [
                    {"name": d["name"], "cards": d["size"], "status": d["status"], "growth": d["growth"], "gaps": len(d["gaps"])}
                    for d in details
                ]
            },
            agent="niche_analyst",
        )
        return Dv.IDEATE

    async def _ideate_agents(self, ctx: Context) -> Dv:
        ctx.data["round"] += 1
        details = ctx.data["niche_details"]
        gaps = [g | {"niche": d["name"]} for d in details for g in d["gaps"]]
        if not gaps:  # no complaints in these niches yet: use the strongest gaps anywhere
            gaps = [
                g | {"niche": g.get("niche", "")}
                for g in await self.services.get_json(f"{self.services.s.analyst_url}/gaps", {"limit": 10})
            ]
        need = max(0, ctx.payload.get("count", 5) * 2 - len(ctx.data["ideas"]))
        out = await self.services.agent(
            "/ideate",
            {
                "run_id": ctx.run_id,
                "budget_usd": round(ctx.budget.remaining_usd, 6),
                "profile": ctx.payload["profile"],
                "niches": [{"name": d["name"], "status": d["status"]} for d in details],
                "gaps": gaps,
                "existing": [e["name"] for d in details for e in d.get("examples", [])],
                "already": [i["title"] for i in ctx.data["ideas"]] + [d["title"] for d in ctx.data["dropped"]],
                "dropped": [{"title": d["title"], "objection": d.get("objection", "")} for d in ctx.data["dropped"]],
                "count": max(1, min(need, 8)),
            },
        )
        await self._record(ctx, out, "ideator")
        ctx.data["ideas"] += out["ideas"]
        await ctx.emit(
            "ideas_proposed",
            {
                "round": ctx.data["round"],
                "count": len(ctx.data["ideas"]),
                "by": out["by"],
                "titles": [i["title"] for i in out["ideas"]],
            },
            agent="ideator",
        )
        return Dv.GAPS

    async def _evidence_for(self, ideas: list[dict[str, Any]], k: int = 6) -> list[dict[str, Any]]:
        seen: dict[str, dict[str, Any]] = {}
        for idea in ideas:
            res = await self.services.search({"query": f"{idea['title']}. {idea.get('pitch', '')}", "k": k, "filters": {}})
            for e in res or []:
                seen.setdefault(e["evidence_id"], e)
        return list(seen.values())

    async def _gaps_agents(self, ctx: Context) -> Dv:
        ideas = ctx.data["ideas"]
        ctx.data["debate_evidence"] = await self._evidence_for(ideas)
        out = await self.services.agent(
            "/gap-analyst",
            {
                "run_id": ctx.run_id,
                "budget_usd": round(ctx.budget.remaining_usd, 6),
                "ideas": ideas,
                "evidence": ctx.data["debate_evidence"],
            },
        )
        await self._record(ctx, out, "gap_analyst")
        for link in out["links"]:
            idea = ideas[link["idea_index"]]
            idea["gap_evidence"] = list(dict.fromkeys(idea.get("gap_evidence", []) + link["evidence_ids"]))
            idea["complaints"] = link.get("complaints", [])
        return Dv.SKEPTIC

    async def _skeptic_agents(self, ctx: Context) -> Dv:
        out = await self.services.agent(
            "/skeptic",
            {
                "run_id": ctx.run_id,
                "budget_usd": round(ctx.budget.remaining_usd, 6),
                "ideas": ctx.data["ideas"],
                "evidence": ctx.data["debate_evidence"],
                "profile": ctx.payload["profile"],
            },
        )
        await self._record(ctx, out, "skeptic")
        ctx.data["objections"] = [o | {"title": ctx.data["ideas"][o["idea_index"]]["title"]} for o in out["objections"]]
        return Dv.CRITIC

    async def _critic_agents(self, ctx: Context) -> Dv:
        from ..agents import critic_check

        objections = ctx.data.get("objections", [])
        checked = await critic_check(
            ctx,
            self.services,
            [
                {"dimension": o["kind"], "claim": o["claim"], "evidence_ids": o["evidence_ids"], "title": o["title"]}
                for o in objections
            ],
            ctx.data["debate_evidence"],
        )
        # an idea is dropped only when an evidence-backed objection says it duplicates a product or has no demand
        defeated = {c["title"]: c["claim"] for c in checked if c["supported"] and c["dimension"] in ("duplicate", "weak_demand")}
        ctx.data["dropped"] += [i | {"objection": defeated[i["title"]]} for i in ctx.data["ideas"] if i["title"] in defeated]
        ctx.data["ideas"] = [i for i in ctx.data["ideas"] if i["title"] not in defeated]
        ctx.data.setdefault("debate", []).append({"round": ctx.data["round"], "objections": checked, "dropped": list(defeated)})
        await ctx.emit(
            "debate_round",
            {
                "round": ctx.data["round"],
                "dropped": len(defeated),
                "survivors": len(ctx.data["ideas"]),
                "objections": len(objections),
                "kept": sum(1 for c in checked if c["supported"]),
            },
            agent="critic",
        )
        need_more = len(ctx.data["ideas"]) < ctx.payload.get("count", 5)
        if defeated and need_more and ctx.data["round"] < get_settings().max_debate_rounds:
            return Dv.IDEATE
        return Dv.VALIDATE


__all__ = ["DiscoverWorkflow", "Dv", "TRANSITIONS"]
