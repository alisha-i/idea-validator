"""Repositories — the only layer that talks to the database."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from .models import Approval, DimensionScoreRow, Idea, IdeaVersion, Profile, Run, User, VerdictRow


class UserRepository:
    def __init__(self, s: AsyncSession):
        self.s = s

    async def by_email(self, email: str) -> User | None:
        return (await self.s.execute(select(User).where(User.email == email.lower()))).scalar_one_or_none()

    async def by_id(self, user_id: str) -> User | None:
        return await self.s.get(User, user_id)

    async def create(self, email: str, hashed: str, name: str) -> User:
        u = User(email=email.lower(), hash=hashed, name=name)
        self.s.add(u)
        await self.s.flush()
        return u


class ProfileRepository:
    def __init__(self, s: AsyncSession):
        self.s = s

    async def get(self, user_id: str) -> Profile | None:
        return await self.s.get(Profile, user_id)

    async def upsert(self, user_id: str, **fields: object) -> Profile:
        p = await self.get(user_id)
        if p is None:
            p = Profile(user_id=user_id, version=1, **fields)
            self.s.add(p)
        else:
            for k, v in fields.items():
                setattr(p, k, v)
            p.version = (p.version or 1) + 1
        await self.s.flush()
        return p


class IdeaRepository:
    def __init__(self, s: AsyncSession):
        self.s = s

    async def get(self, idea_id: str, user_id: str) -> Idea | None:
        q = (select(Idea).where(Idea.id == idea_id, Idea.user_id == user_id)
             .options(selectinload(Idea.versions).selectinload(IdeaVersion.verdict)))
        return (await self.s.execute(q)).scalar_one_or_none()

    async def list_for_user(self, user_id: str) -> list[Idea]:
        q = (select(Idea).where(Idea.user_id == user_id).order_by(Idea.created_at.desc())
             .options(selectinload(Idea.versions).selectinload(IdeaVersion.verdict)))
        return list((await self.s.execute(q)).scalars().all())

    async def create(self, user_id: str, title: str, text: str, source: str = "own") -> Idea:
        idea = Idea(user_id=user_id, title=title, source=source)
        self.s.add(idea)
        await self.s.flush()
        self.s.add(IdeaVersion(idea_id=idea.id, version=1, text=text))
        await self.s.flush()
        return idea

    async def add_version(self, idea_id: str, version: int, text: str, change: str = "") -> IdeaVersion:
        v = IdeaVersion(idea_id=idea_id, version=version, text=text, change=change)
        self.s.add(v)
        await self.s.flush()
        return v

    async def version(self, idea_id: str, version: int) -> IdeaVersion | None:
        q = (select(IdeaVersion).where(IdeaVersion.idea_id == idea_id, IdeaVersion.version == version)
             .options(selectinload(IdeaVersion.verdict)))
        return (await self.s.execute(q)).scalar_one_or_none()

    async def save_verdict(self, version_row: IdeaVersion, run_id: str, payload: dict) -> VerdictRow:
        if version_row.verdict is not None:  # idempotent: replace
            await self.s.delete(version_row.verdict)
            await self.s.flush()
        row = VerdictRow(version_id=version_row.id, run_id=run_id, verdict=payload["verdict"],
                         stability=payload.get("stability", "STABLE"), score=payload.get("score"),
                         confidence=payload.get("confidence", 0), payload=payload)
        row.dimension_scores = [
            DimensionScoreRow(dimension=s["dimension"], score=s["score"], conf=s["confidence"],
                              evidence=s.get("evidence_ids", []))
            for s in payload.get("scores", [])
        ]
        self.s.add(row)
        await self.s.flush()
        return row


class RunRepository:
    def __init__(self, s: AsyncSession):
        self.s = s

    async def create(self, **fields: object) -> Run:
        r = Run(**fields)
        self.s.add(r)
        await self.s.flush()
        return r

    async def get(self, run_id: str) -> Run | None:
        return await self.s.get(Run, run_id)

    async def get_for_user(self, run_id: str, user_id: str) -> Run | None:
        r = await self.get(run_id)
        return r if r and r.user_id == user_id else None

    async def list_for_user(self, user_id: str, limit: int = 500) -> list[Run]:
        q = select(Run).where(Run.user_id == user_id).order_by(Run.created_at.desc()).limit(limit)
        return list((await self.s.execute(q)).scalars())


class ApprovalRepository:
    def __init__(self, s: AsyncSession):
        self.s = s

    async def for_runs(self, run_ids: list[str]) -> list[Approval]:
        if not run_ids:
            return []
        return list((await self.s.execute(select(Approval).where(Approval.run_id.in_(run_ids)))).scalars())

    async def record(self, run_id: str, action: str, cost: float, decision: str) -> Approval:
        a = Approval(run_id=run_id, action=action, cost_usd=cost, decision=decision)
        self.s.add(a)
        await self.s.flush()
        return a
