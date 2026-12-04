"""M8 agents: Ideator, Gap Analyst, Skeptic.

Each agent tries the LLM (versioned prompt, JSON schema, budget, trace) and falls back to a deterministic,
evidence-driven baseline. Whatever produced the output, the same post-checks apply:
  * an idea must cite at least one gap evidence id that was actually given to it (invented ids are removed);
  * an objection keeps only evidence ids that exist; with none left it is marked ``unsupported`` (the Critic drops it).
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import BaseModel, Field

from common import Budget, LLMClient, Tracer, load_prompt

WORD = re.compile(r"[a-z][a-z0-9+#]{2,}")
STOP = set(
    "the and for with that this from your you are can our not has have but all any its into one more what when "
    "which will about also just like than then them they their there these those using use used app tool tools "
    "simple easy open source free based built make made new get via way support feature request please add would "
    "great could should students student".split()
)


def toks(text: str) -> set[str]:
    return {w for w in WORD.findall(text.lower()) if w not in STOP}


# --------------------------------------------------------------------------- schemas
class Idea(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    pitch: str = Field(min_length=10, max_length=600)
    target_user: str = Field(default="", max_length=120)
    niche: str = Field(default="", max_length=80)
    gap_evidence: list[str] = Field(default_factory=list)
    differs_from: str = Field(default="", max_length=300)
    first_version_scope: str = Field(default="", max_length=400)
    est_hours: float = Field(default=0, ge=0, le=5000)


class IdeasOut(BaseModel):
    ideas: list[Idea]


class GapLink(BaseModel):
    idea_index: int
    evidence_ids: list[str] = Field(default_factory=list)
    complaints: list[str] = Field(default_factory=list)
    missing_features: list[str] = Field(default_factory=list)


class GapsOut(BaseModel):
    links: list[GapLink]


class Objection(BaseModel):
    idea_index: int
    kind: str = Field(pattern="^(duplicate|weak_demand|too_big|risk)$")
    claim: str = Field(min_length=5, max_length=400)
    evidence_ids: list[str] = Field(default_factory=list)


class ObjectionsOut(BaseModel):
    objections: list[Objection]


# --------------------------------------------------------------------------- helpers
def gaps_text(gaps: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"{g['id']} | {', '.join(g['evidence_ids'][:4])} | {g['title']} "
        f"(products: {', '.join(g.get('products', [])[:2])}; mentions: {g.get('mentions', 1)})"
        for g in gaps
    )


def evidence_text(ev: list[dict[str, Any]]) -> str:
    return "\n".join(
        f"{e['evidence_id']} | {e.get('source', '')} | {e.get('name', '')} | {e.get('quote', '')[:240]}" for e in ev[:40]
    )


def clip(text: str, n: int) -> str:
    """Cut at a word boundary so titles never exceed the contract limit."""
    text = text.strip()
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0].rstrip(" ,;:-–") + "…"


def short_name(product: str) -> str:
    """'owner/repo' → 'repo'; 'Show HN: Neui – Go web apps …' → 'Neui' (Hacker News titles are long)."""
    p = re.sub(r"^(show|ask|launch|tell) hn:\s*", "", product.strip(), flags=re.I)
    p = re.split(r"\s[–—-]\s|:\s|\s\(", p)[0].split("/")[-1].strip()
    return clip(p, 32) or "existing tools"


def available_hours(profile: dict[str, Any]) -> float:
    return (
        float(profile.get("hours_per_week", 10)) * float(profile.get("weeks_available", 12)) * float(profile.get("team_size", 1))
    )


# --------------------------------------------------------------------------- Ideator
def baseline_ideas(profile: dict[str, Any], gaps: list[dict[str, Any]], already: set[str], count: int) -> list[Idea]:
    hours = available_hours(profile)
    skills = ", ".join(profile.get("skills", [])[:3]) or "a web stack you know"
    out: list[Idea] = []
    used_cards: set[str] = set()  # one idea per source record: three ideas from one long issue is not variety
    for g in sorted(gaps, key=lambda g: -g.get("strength", 0)):
        cards = {e.split("#")[0] for e in g["evidence_ids"]}
        if cards and cards <= used_cards:
            continue
        products = g.get("products") or []
        product = short_name(products[0]) if products else ""
        need = clip(g["title"].rstrip(".!?"), 90)
        who = f"{product} users" if product else f"people in the {clip(g.get('niche') or 'same', 40)} niche"
        title = clip(f"{clip(need, 70)} (for {product} users)" if product else need, 120)
        if title.lower() in already:
            continue
        out.append(
            Idea(
                title=title,
                target_user=clip(who, 120),
                niche=g.get("niche", ""),
                pitch=(
                    f"{who.capitalize() if not product else who} asked for this {g.get('mentions', 1)} time(s): "
                    f"\"{need}\". Build a small companion tool or plugin that delivers it, using {skills}."
                ),
                gap_evidence=list(g["evidence_ids"][:3]),
                differs_from=(
                    f"{product} itself does not offer this yet (open request)."
                    if product
                    else "No product in the knowledge base answers this request yet."
                ),
                first_version_scope=(
                    f"One working flow for the request above, scoped to about {int(min(hours, 120) * 0.6)} hours."
                ),
                est_hours=round(min(hours, 120) * 0.6),
            )
        )
        used_cards |= cards
        if len(out) >= count:
            break
    return out


async def ideate(
    llm: LLMClient,
    *,
    profile: dict[str, Any],
    niches: list[dict[str, Any]],
    gaps: list[dict[str, Any]],
    existing: list[str],
    already: list[str],
    dropped: list[dict[str, Any]],
    count: int,
    tracer: Tracer | None,
    budget: Budget | None,
) -> tuple[list[Idea], str]:
    valid_ids = {i for g in gaps for i in g["evidence_ids"]}
    out = await llm.json(
        load_prompt("ideator"),
        IdeasOut,
        agent="ideator",
        tracer=tracer,
        budget=budget,
        max_tokens=1600,
        profile=json.dumps(profile),
        niches=", ".join(n["name"] for n in niches),
        gaps=gaps_text(gaps),
        existing=", ".join(existing[:25]),
        already="; ".join(already) or "none",
        dropped="; ".join(f"{d['title']} ({d.get('objection', '')})" for d in dropped) or "none",
        count=count,
        available_hours=round(available_hours(profile)),
    )
    ideas, by = (out.ideas, "llm") if out else ([], "baseline")
    cleaned = []
    seen = {a.lower() for a in already}
    for idea in ideas:
        idea.gap_evidence = [i for i in idea.gap_evidence if i in valid_ids]  # never trust invented ids
        if idea.gap_evidence and idea.title.lower() not in seen:
            cleaned.append(idea)
            seen.add(idea.title.lower())
    if not cleaned:  # LLM unavailable, over budget, or every idea failed the evidence rule
        cleaned, by = baseline_ideas(profile, gaps, seen, count), "baseline"
    return cleaned[:count], by


# --------------------------------------------------------------------------- Gap Analyst
def baseline_links(ideas: list[dict[str, Any]], evidence: list[dict[str, Any]]) -> list[GapLink]:
    complaint = re.compile(
        r"\b(wish|missing|please add|would be (great|nice)|can't|cannot|slow|annoying|broken|lack|"
        r"feature request|support for)\b",
        re.I,
    )
    links = []
    for i, idea in enumerate(ideas):
        it = toks(f"{idea['title']} {idea.get('pitch', '')}")
        hits = []
        for e in evidence:
            overlap = len(it & toks(e.get("quote", "")))
            if overlap >= 2 and complaint.search(e.get("quote", "")):
                hits.append((overlap, e))
        hits.sort(key=lambda h: -h[0])
        links.append(
            GapLink(
                idea_index=i,
                evidence_ids=[e["evidence_id"] for _, e in hits[:4]],
                complaints=[e["quote"][:160] for _, e in hits[:2]],
            )
        )
    return links


async def analyse_gaps(
    llm: LLMClient, *, ideas: list[dict[str, Any]], evidence: list[dict[str, Any]], tracer: Tracer | None, budget: Budget | None
) -> tuple[list[GapLink], str]:
    valid = {e["evidence_id"] for e in evidence}
    out = await llm.json(
        load_prompt("gap_analyst"),
        GapsOut,
        agent="gap_analyst",
        tracer=tracer,
        budget=budget,
        ideas="\n".join(f"{i}. {x['title']}: {x.get('pitch', '')}" for i, x in enumerate(ideas)),
        evidence=evidence_text(evidence),
    )
    if out:
        for link in out.links:
            link.evidence_ids = [i for i in link.evidence_ids if i in valid]
        return [lk for lk in out.links if 0 <= lk.idea_index < len(ideas)], "llm"
    return baseline_links(ideas, evidence), "baseline"


# --------------------------------------------------------------------------- Skeptic
def baseline_objections(ideas: list[dict[str, Any]], evidence: list[dict[str, Any]], hours: float) -> list[Objection]:
    obs: list[Objection] = []
    for i, idea in enumerate(ideas):
        it = toks(f"{idea['title']} {idea.get('pitch', '')}")
        extends = short_name(idea.get("target_user", "")).lower().replace(" users", "")
        best, best_sim = None, 0.0
        for e in evidence:
            if (e.get("relevance") or 0) < 2.5 or extends and extends in (e.get("name") or "").lower():
                continue
            et = toks(f"{e.get('name', '')} {e.get('summary', '')} {e.get('quote', '')}")
            sim = len(it & et) / max(len(it), 1)
            if sim > best_sim:
                best, best_sim = e, sim
        if best is not None and best_sim >= 0.6:
            obs.append(
                Objection(
                    idea_index=i,
                    kind="duplicate",
                    evidence_ids=[best["evidence_id"]],
                    claim=f"'{best.get('name')}' already covers most of this ({best_sim:.0%} of the idea's key words)",
                )
            )
        if idea.get("est_hours", 0) > hours > 0:
            obs.append(
                Objection(
                    idea_index=i,
                    kind="too_big",
                    evidence_ids=[],
                    claim=f"Needs about {idea['est_hours']:.0f} h but only {hours:.0f} h are available",
                )
            )
    return obs


async def object_to(
    llm: LLMClient,
    *,
    ideas: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    profile: dict[str, Any],
    tracer: Tracer | None,
    budget: Budget | None,
) -> tuple[list[Objection], str]:
    valid = {e["evidence_id"] for e in evidence}
    hours = available_hours(profile)
    out = await llm.json(
        load_prompt("skeptic"),
        ObjectionsOut,
        agent="skeptic",
        tracer=tracer,
        budget=budget,
        ideas="\n".join(f"{i}. {x['title']}: {x.get('pitch', '')}" for i, x in enumerate(ideas)),
        evidence=evidence_text(evidence),
        available_hours=round(hours),
    )
    if out:
        for o in out.objections:
            o.evidence_ids = [i for i in o.evidence_ids if i in valid]
        return [o for o in out.objections if 0 <= o.idea_index < len(ideas)], "llm"
    return baseline_objections(ideas, evidence, hours), "baseline"
