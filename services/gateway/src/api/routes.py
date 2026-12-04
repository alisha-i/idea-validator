"""HTTP layer only: parse input, call a service, shape the output. No SQL here."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator

import jwt
from fastapi import APIRouter, Cookie, Depends, Request, Response
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from contracts import DIMENSION_ORDER

from ..clients import analyst_get
from ..core.config import get_settings
from ..core.db import get_session
from ..core.errors import AppError
from ..core.ratelimit import limit_auth
from ..core.redis import get_redis
from ..core.security import create_access_token, create_refresh_token, decode_token
from ..models import User
from ..ops import summarize
from ..repositories import ApprovalRepository, IdeaRepository, ProfileRepository, RunRepository, UserRepository
from ..schemas import (
    AnswerIn,
    ApproveIn,
    ChallengeIn,
    DiscoverIn,
    IdeaSummary,
    IdeaVersionOut,
    LoginIn,
    ProfileIn,
    ProfileOut,
    RegisterIn,
    RunOut,
    RunResultIn,
    TokenOut,
    UserOut,
    ValidateIn,
    WhatIfIn,
)
from ..services import EVENTS_KEY, AuthService, ProfileService, RunService, profile_out, run_out
from .deps import current_user, internal_only

router = APIRouter()
REFRESH_COOKIE = "refresh_token"


def _set_refresh(resp: Response, user_id: str) -> None:
    s = get_settings()
    resp.set_cookie(REFRESH_COOKIE, create_refresh_token(user_id), httponly=True, secure=s.cookie_secure,
                    samesite="lax", max_age=s.refresh_token_days * 86400, path=s.cookie_path)


def _token_out(user: User, token: str) -> TokenOut:
    return TokenOut(access_token=token, user=UserOut(id=user.id, email=user.email, name=user.name))


# --------------------------------------------------------------------------- auth (U1)
@router.post("/auth/register", response_model=TokenOut, status_code=201, tags=["auth"],
             dependencies=[Depends(limit_auth)])
async def register(body: RegisterIn, resp: Response, s: AsyncSession = Depends(get_session)) -> TokenOut:
    user, token = await AuthService(s).register(body.email, body.password, body.name)
    _set_refresh(resp, user.id)
    return _token_out(user, token)


@router.post("/auth/login", response_model=TokenOut, tags=["auth"], dependencies=[Depends(limit_auth)])
async def login(body: LoginIn, resp: Response, s: AsyncSession = Depends(get_session)) -> TokenOut:
    user, token = await AuthService(s).login(body.email, body.password)
    _set_refresh(resp, user.id)
    return _token_out(user, token)


@router.post("/auth/refresh", response_model=TokenOut, tags=["auth"])
async def refresh(resp: Response, refresh_token: str | None = Cookie(default=None),
                  s: AsyncSession = Depends(get_session)) -> TokenOut:
    if not refresh_token:
        raise AppError(401, "unauthenticated", "No session")
    try:
        user_id = decode_token(refresh_token, "refresh")
    except jwt.InvalidTokenError as e:
        raise AppError(401, "invalid_token", "Session expired") from e
    user = await UserRepository(s).by_id(user_id)
    if not user:
        raise AppError(401, "invalid_token", "User no longer exists")
    _set_refresh(resp, user.id)
    return _token_out(user, create_access_token(user.id))


@router.post("/auth/logout", status_code=204, tags=["auth"])
async def logout(resp: Response) -> Response:
    resp.delete_cookie(REFRESH_COOKIE, path=get_settings().cookie_path)
    resp.status_code = 204
    return resp


@router.get("/auth/me", response_model=UserOut, tags=["auth"])
async def me(user: User = Depends(current_user)) -> UserOut:
    return UserOut(id=user.id, email=user.email, name=user.name)


# --------------------------------------------------------------------------- profile (U1)
@router.get("/profile", response_model=ProfileOut | None, tags=["profile"])
async def get_profile(user: User = Depends(current_user), s: AsyncSession = Depends(get_session)):
    p = await ProfileService(s).get(user.id)
    return profile_out(p) if p else None


@router.put("/profile", response_model=ProfileOut, tags=["profile"])
async def put_profile(body: ProfileIn, user: User = Depends(current_user),
                      s: AsyncSession = Depends(get_session)) -> ProfileOut:
    return profile_out(await ProfileService(s).update(user.id, body))


# --------------------------------------------------------------------------- runs (U2–U5)
@router.post("/validate", response_model=RunOut, status_code=202, tags=["runs"])
async def validate(body: ValidateIn, user: User = Depends(current_user),
                   s: AsyncSession = Depends(get_session)) -> RunOut:
    svc = RunService(s)
    run = await svc.start_validate(user, body)
    await s.refresh(run)
    return run_out(run)


@router.post("/discover", response_model=RunOut, status_code=202, tags=["runs"])
async def discover(body: DiscoverIn, user: User = Depends(current_user),
                   s: AsyncSession = Depends(get_session)) -> RunOut:
    run = await RunService(s).start_discover(user, body)
    await s.refresh(run)
    return run_out(run)


@router.get("/runs/{run_id}", response_model=RunOut, tags=["runs"])
async def get_run(run_id: str, user: User = Depends(current_user), s: AsyncSession = Depends(get_session)) -> RunOut:
    run = await RunRepository(s).get_for_user(run_id, user.id)
    if not run:
        raise AppError(404, "run_not_found", "Run not found")
    return run_out(run)


@router.get("/runs/{run_id}/events", tags=["runs"])
async def run_events(run_id: str, request: Request, user: User = Depends(current_user),
                     s: AsyncSession = Depends(get_session)) -> EventSourceResponse:
    """Live progress (U3) — Server-Sent Events replayed from the run's Redis stream."""
    if not await RunRepository(s).get_for_user(run_id, user.id):
        raise AppError(404, "run_not_found", "Run not found")
    key = EVENTS_KEY.format(run_id=run_id)
    last_id = request.headers.get("last-event-id", "0-0")

    async def stream() -> AsyncIterator[dict]:
        nonlocal last_id
        r = get_redis()
        idle = 0
        while True:
            if await request.is_disconnected():
                break
            batch = await r.xread({key: last_id}, block=1000, count=100)
            if not batch:
                idle += 1
                if idle % 15 == 0:
                    yield {"event": "ping", "data": "{}"}
                if idle > 600:  # 10 minutes without events
                    break
                continue
            idle = 0
            for _, entries in batch:
                for entry_id, fields in entries:
                    last_id = entry_id
                    payload = {"type": fields.get("type"), "agent": fields.get("agent") or None,
                               "data": json.loads(fields.get("data") or "{}"), "ts": fields.get("ts")}
                    yield {"id": entry_id, "event": fields.get("type", "message"), "data": json.dumps(payload)}
                    if fields.get("type") == "done":
                        return
            await asyncio.sleep(0)

    return EventSourceResponse(stream())


@router.post("/runs/{run_id}/answer", response_model=RunOut, tags=["runs"])
async def answer(run_id: str, body: AnswerIn, user: User = Depends(current_user),
                 s: AsyncSession = Depends(get_session)) -> RunOut:
    return run_out(await RunService(s).answer(user, run_id, body.question_id, body.answer))


@router.post("/runs/{run_id}/approve", response_model=RunOut, tags=["runs"])
async def approve(run_id: str, body: ApproveIn, user: User = Depends(current_user),
                  s: AsyncSession = Depends(get_session)) -> RunOut:
    return run_out(await RunService(s).approve(user, run_id, body.approve))


# --------------------------------------------------------------------------- ideas (U6–U9)
def _summary(idea) -> IdeaSummary:
    latest = idea.versions[-1]
    with_verdict = next((v for v in reversed(idea.versions) if v.verdict), None)
    return IdeaSummary(id=idea.id, title=idea.title, source=idea.source, created_at=idea.created_at,
                       latest_version=latest.version,
                       verdict=with_verdict.verdict.verdict if with_verdict else None,
                       stability=with_verdict.verdict.stability if with_verdict else None,
                       score=with_verdict.verdict.score if with_verdict else None)


@router.get("/ideas", response_model=list[IdeaSummary], tags=["ideas"])
async def list_ideas(user: User = Depends(current_user), s: AsyncSession = Depends(get_session)):
    return [_summary(i) for i in await IdeaRepository(s).list_for_user(user.id)]


async def _idea(s: AsyncSession, idea_id: str, user: User):
    idea = await IdeaRepository(s).get(idea_id, user.id)
    if not idea:
        raise AppError(404, "idea_not_found", "Idea not found")
    return idea


@router.get("/ideas/{idea_id}/versions", response_model=list[IdeaVersionOut], tags=["ideas"])
async def versions(idea_id: str, user: User = Depends(current_user), s: AsyncSession = Depends(get_session)):
    idea = await _idea(s, idea_id, user)
    return [IdeaVersionOut(version=v.version, text=v.text, change=v.change, created_at=v.created_at,
                           verdict=v.verdict.payload if v.verdict else None) for v in idea.versions]


@router.get("/compare", tags=["ideas"])
async def compare(a: str, b: str, user: User = Depends(current_user), s: AsyncSession = Depends(get_session)) -> dict:
    """Compare the latest verdicts of two ideas on all six dimensions (U9)."""
    out = {}
    for key, idea_id in (("a", a), ("b", b)):
        idea = await _idea(s, idea_id, user)
        v = next((x for x in reversed(idea.versions) if x.verdict), None)
        if v is None:
            raise AppError(409, "no_verdict", f"Idea {idea_id} has no verdict yet")
        p = v.verdict.payload
        out[key] = {"idea_id": idea.id, "title": idea.title, "version": v.version, "verdict": p["verdict"],
                    "stability": p.get("stability"), "score": p.get("score"), "confidence": p.get("confidence"),
                    "scores": {sc["dimension"]: sc["score"] for sc in p.get("scores", [])}}
    out["dimensions"] = [d.value for d in DIMENSION_ORDER]
    out["better"] = {d.value: ("a" if out["a"]["scores"].get(d.value, 0) > out["b"]["scores"].get(d.value, 0)
                               else "b" if out["a"]["scores"].get(d.value, 0) < out["b"]["scores"].get(d.value, 0)
                               else "tie") for d in DIMENSION_ORDER}
    return out


@router.post("/ideas/{idea_id}/whatif", response_model=RunOut, status_code=202, tags=["ideas"])
async def whatif(idea_id: str, body: WhatIfIn, user: User = Depends(current_user),
                 s: AsyncSession = Depends(get_session)) -> RunOut:
    idea = await _idea(s, idea_id, user)
    version = body.version or max((v.version for v in idea.versions if v.verdict), default=0)
    base = next((v for v in idea.versions if v.version == version and v.verdict), None)
    if base is None:
        raise AppError(409, "no_verdict", "This idea has no verdict yet")
    changes = base.verdict.payload.get("what_would_make_go") or []
    if body.change_index >= len(changes):
        raise AppError(400, "no_such_change", "That change is not available for this version")
    run = await RunService(s).start_followup(user, idea, "whatif", version, {"change": changes[body.change_index]})
    await s.refresh(run)
    return run_out(run)


@router.post("/ideas/{idea_id}/challenge", response_model=RunOut, status_code=202, tags=["ideas"])
async def challenge(idea_id: str, body: ChallengeIn, user: User = Depends(current_user),
                    s: AsyncSession = Depends(get_session)) -> RunOut:
    idea = await _idea(s, idea_id, user)
    version = body.version or max((v.version for v in idea.versions if v.verdict), default=0)
    if not any(v.version == version and v.verdict for v in idea.versions):
        raise AppError(409, "no_verdict", "This idea has no verdict yet")
    run = await RunService(s).start_followup(user, idea, "challenge", version,
                                             {"dimension": body.dimension.value, "claim": body.claim})
    await s.refresh(run)
    return run_out(run)


# --------------------------------------------------------------------------- ops + niches (read-only views)
@router.get("/ops/summary", tags=["ops"])
async def ops_summary(user: User = Depends(current_user), s: AsyncSession = Depends(get_session)) -> dict:
    """Cost per verdict, latency, cache hits, scorer backends/fallbacks, approvals, blocked injections — for YOUR runs."""
    runs = await RunRepository(s).list_for_user(user.id)
    approvals = await ApprovalRepository(s).for_runs([r.run_id for r in runs])
    return summarize(runs, approvals)


@router.get("/niches", tags=["niches"])
async def niches(status: str | None = None, user: User = Depends(current_user), s: AsyncSession = Depends(get_session)) -> dict:
    """M7 niche map, ranked by the student's interests. available=false when M7 is not reachable."""
    profile = await ProfileRepository(s).get(user.id)
    interests = ",".join(profile.interests) if profile and profile.interests else None
    data = await analyst_get("/niches", {"status": status, "interests": interests, "limit": 60})
    return {"available": data is not None, "niches": data or []}


@router.get("/niches/{niche_id}", tags=["niches"])
async def niche_detail(niche_id: str, user: User = Depends(current_user)) -> dict:
    data = await analyst_get(f"/niches/{niche_id}")
    if data is None:
        raise AppError(503, "analyst_unavailable", "The niche analyst is not reachable right now")
    return data


# --------------------------------------------------------------------------- internal
@router.post("/internal/runs/{run_id}/result", dependencies=[Depends(internal_only)], tags=["internal"],
             include_in_schema=False)
async def run_result(run_id: str, body: RunResultIn, s: AsyncSession = Depends(get_session)) -> dict:
    run = await RunService(s).record_result(run_id, body.status, body.result, body.cost_usd, body.latency_ms,
                                            body.error)
    return {"ok": True, "status": run.status}
