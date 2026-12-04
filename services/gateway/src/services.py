"""Business logic. Routes call services; services call repositories and clients."""

from __future__ import annotations

import hashlib
import json
import time
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from contracts import StudentProfile

from .clients import get_orchestrator, input_rail
from .core.config import get_settings
from .core.errors import AppError
from .core.redis import get_redis
from .core.security import create_access_token, hash_password, verify_password
from .models import Idea, Profile, Run, User
from .repositories import ApprovalRepository, IdeaRepository, ProfileRepository, RunRepository, UserRepository
from .schemas import DiscoverIn, ProfileIn, ProfileOut, RunOut, ValidateIn

CACHE_TTL_S = 24 * 3600
EVENTS_KEY = "run:{run_id}:events"


# --------------------------------------------------------------------------- events
async def publish_event(run_id: str, type_: str, data: dict[str, Any] | None = None, agent: str | None = None) -> None:
    r = get_redis()
    await r.xadd(EVENTS_KEY.format(run_id=run_id),
                 {"type": type_, "agent": agent or "", "data": json.dumps(data or {}, default=str),
                  "ts": str(time.time())}, maxlen=2000)
    await r.expire(EVENTS_KEY.format(run_id=run_id), 7 * 24 * 3600)


# --------------------------------------------------------------------------- auth
class AuthService:
    def __init__(self, s: AsyncSession):
        self.s, self.users = s, UserRepository(s)

    async def register(self, email: str, password: str, name: str) -> tuple[User, str]:
        if await self.users.by_email(email):
            raise AppError(409, "email_taken", "An account with this email already exists")
        user = await self.users.create(email, hash_password(password), name)
        await self.s.commit()
        return user, create_access_token(user.id)

    async def login(self, email: str, password: str) -> tuple[User, str]:
        user = await self.users.by_email(email)
        if not user or not verify_password(user.hash, password):
            raise AppError(401, "invalid_credentials", "Email or password is incorrect")
        return user, create_access_token(user.id)


# --------------------------------------------------------------------------- profile
def profile_out(p: Profile) -> ProfileOut:
    return ProfileOut(user_id=p.user_id, skills=p.skills or [], hours_per_week=p.hours, weeks_available=p.weeks,
                      team_size=p.team, compute=p.compute, goal=p.goal, interests=p.interests or [],
                      profile_version=p.version, available_hours=p.hours * p.weeks * p.team)


def to_contract(p: Profile) -> StudentProfile:
    return StudentProfile(user_id=p.user_id, skills=p.skills or [], hours_per_week=p.hours,
                          weeks_available=p.weeks, team_size=p.team, compute=p.compute, goal=p.goal,
                          interests=p.interests or [], profile_version=p.version)


class ProfileService:
    def __init__(self, s: AsyncSession):
        self.s, self.repo = s, ProfileRepository(s)

    async def get(self, user_id: str) -> Profile | None:
        return await self.repo.get(user_id)

    async def require(self, user_id: str) -> Profile:
        p = await self.repo.get(user_id)
        if p is None:
            raise AppError(409, "profile_required", "Save your profile first (skills, hours, goal)")
        return p

    async def update(self, user_id: str, data: ProfileIn) -> Profile:
        p = await self.repo.upsert(
            user_id, skills=data.skills, hours=data.hours_per_week, weeks=data.weeks_available,
            team=data.team_size, compute=data.compute.value, goal=data.goal.value, interests=data.interests,
        )
        await self.s.commit()
        return p


# --------------------------------------------------------------------------- cache
def verdict_cache_key(idea_text: str, profile_version: int, user_id: str) -> str:
    """Cache key includes the profile version and the rubric + engine versions (Guide §12)."""
    s = get_settings()
    h = hashlib.sha256(" ".join(idea_text.lower().split()).encode()).hexdigest()[:16]
    return f"verdict:{h}:u={user_id}:p={profile_version}:r={s.rubric_set_version}:e={s.engine_version}"


# --------------------------------------------------------------------------- runs
def run_out(r: Run) -> RunOut:
    res = r.result or None
    return RunOut(run_id=r.run_id, kind=r.kind, status=r.status, idea_id=r.idea_id, cost_usd=r.cost,
                  budget_usd=r.budget, latency_ms=r.latency, cache_hit=bool(res and res.get("cache_hit")),
                  result=res, error=r.error, created_at=r.created_at)


class RunService:
    def __init__(self, s: AsyncSession):
        self.s = s
        self.runs, self.ideas, self.approvals = RunRepository(s), IdeaRepository(s), ApprovalRepository(s)
        self.profiles = ProfileService(s)

    def _budget(self, requested: float | None) -> float:
        return requested if requested is not None else get_settings().default_budget_usd

    async def _dispatch(self, run: Run, payload: dict[str, Any]) -> None:
        settings = get_settings()
        payload |= {"run_id": run.run_id, "budget_usd": run.budget,
                    "callback_url": f"{settings.self_url}/internal/runs/{run.run_id}/result"}
        try:
            await get_orchestrator().start_run(payload)
            run.status = "running"
        except AppError as e:
            run.status, run.error = "failed", e.message
            await publish_event(run.run_id, "error", {"message": e.message})
        await self.s.commit()

    async def start_validate(self, user: User, body: ValidateIn) -> Run:
        profile = await self.profiles.require(user.id)
        reasons = await input_rail(body.idea, "idea")
        if reasons:
            raise AppError(422, "idea_rejected", "This idea can't be validated as written", reasons)
        if body.idea_id:
            idea = await self.ideas.get(body.idea_id, user.id)
            if not idea:
                raise AppError(404, "idea_not_found", "Idea not found")
            version = idea.versions[-1].version + 1
            await self.ideas.add_version(idea.id, version, body.idea, change="re-validated with edited text")
        else:
            title = body.title or (body.idea[:80] + ("…" if len(body.idea) > 80 else ""))
            idea = await self.ideas.create(user.id, title, body.idea)
            version = 1

        run = await self.runs.create(user_id=user.id, kind="validate", idea_id=idea.id,
                                     budget=self._budget(body.budget_usd),
                                     request={"idea": body.idea, "version": version})
        await self.s.commit()

        # cache hit? (same idea text + same profile version + same rubric/engine versions)
        key = verdict_cache_key(body.idea, profile.version, user.id)
        cached = await get_redis().get(key)
        if cached:
            result = json.loads(cached) | {"cache_hit": True}
            await publish_event(run.run_id, "cache_hit", {"key": key})
            await self.record_result(run.run_id, "succeeded", result, cost=0.0, latency=0.0)
            return run

        await self._dispatch(run, {"kind": "validate", "user_id": user.id, "idea_id": idea.id, "version": version,
                                   "idea_text": body.idea, "profile": to_contract(profile).model_dump(mode="json")})
        return run

    async def start_discover(self, user: User, body: DiscoverIn) -> Run:
        profile = await self.profiles.require(user.id)
        run = await self.runs.create(user_id=user.id, kind="discover", budget=self._budget(body.budget_usd),
                                     request=body.model_dump())
        await self.s.commit()
        await self._dispatch(run, {"kind": "discover", "user_id": user.id, "niche": body.niche, "count": body.count,
                                   "profile": to_contract(profile).model_dump(mode="json")})
        return run

    async def start_followup(self, user: User, idea: Idea, kind: str, version: int, extra: dict[str, Any]) -> Run:
        """what-if (new version) or challenge (re-check a claim)."""
        profile = await self.profiles.require(user.id)
        if kind == "challenge":
            reasons = await input_rail(str(extra.get("claim", "")), "claim")
            if reasons:
                raise AppError(422, "claim_rejected", "This challenge can't be checked as written", reasons)
        base = next(v for v in idea.versions if v.version == version)
        if base.verdict is None:
            raise AppError(409, "no_verdict", "This version has no verdict yet")
        new_version = idea.versions[-1].version + 1
        change = extra.get("change", {}).get("change") if kind == "whatif" else f"challenge: {extra.get('claim')}"
        text = base.text if kind == "challenge" else f"{base.text}\n\nChange applied (v{new_version}): {change}"
        await self.ideas.add_version(idea.id, new_version, text, change=change or "")
        run = await self.runs.create(user_id=user.id, kind=kind, idea_id=idea.id, budget=self._budget(None),
                                     request={"version": new_version, "base_version": version, **extra})
        await self.s.commit()
        await self._dispatch(run, {"kind": kind, "user_id": user.id, "idea_id": idea.id, "version": new_version,
                                   "idea_text": text, "profile": to_contract(profile).model_dump(mode="json"),
                                   "previous_verdict": base.verdict.payload, **extra})
        return run

    async def record_result(self, run_id: str, status: str, result: dict[str, Any] | None,
                            cost: float = 0.0, latency: float = 0.0, error: str | None = None) -> Run:
        run = await self.runs.get(run_id)
        if run is None:
            raise AppError(404, "run_not_found", "Run not found")
        run.status, run.cost, run.latency, run.error, run.result = status, cost, latency, error, result
        if status == "succeeded" and result:
            if run.kind in ("validate", "whatif", "challenge") and run.idea_id and result.get("verdict"):
                version = (run.request or {}).get("version", 1)
                vrow = await self.ideas.version(run.idea_id, version)
                if vrow is not None:
                    # keep the cited evidence with the verdict so the card's source links work from History too
                    await self.ideas.save_verdict(vrow, run_id, result["verdict"] | {"evidence": result.get("evidence", [])})
                if run.kind == "validate" and not result.get("cache_hit"):
                    profile = await self.profiles.get(run.user_id)
                    if profile:
                        key = verdict_cache_key((run.request or {}).get("idea", ""), profile.version, run.user_id)
                        await get_redis().set(key, json.dumps(result, default=str), ex=CACHE_TTL_S)
            elif run.kind == "discover":
                for item in result.get("ideas", []):
                    idea = await self.ideas.create(run.user_id, item["title"], item.get("text", item["title"]),
                                                   source="generated")
                    item["idea_id"] = idea.id
                    if item.get("verdict"):
                        vrow = await self.ideas.version(idea.id, 1)
                        if vrow:
                            await self.ideas.save_verdict(vrow, run_id, item["verdict"])
                run.result = dict(result)
        await self.s.commit()
        await publish_event(run_id, "done", {"status": status, "cache_hit": bool(result and result.get("cache_hit"))})
        return run

    async def approve(self, user: User, run_id: str, approve: bool) -> Run:
        run = await self._own(user, run_id)
        await self.approvals.record(run_id, "deep_search", run.cost, "approved" if approve else "declined")
        await self.s.commit()
        await get_orchestrator().approve(run_id, approve)
        return run

    async def answer(self, user: User, run_id: str, question_id: str, answer: str) -> Run:
        run = await self._own(user, run_id)
        await get_orchestrator().answer(run_id, question_id, answer)
        return run

    async def _own(self, user: User, run_id: str) -> Run:
        run = await self.runs.get_for_user(run_id, user.id)
        if not run:
            raise AppError(404, "run_not_found", "Run not found")
        return run
