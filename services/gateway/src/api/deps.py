"""Shared route dependencies: DB session, current user, per-user rate limit, internal auth."""

from __future__ import annotations

import jwt
from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.config import get_settings
from ..core.db import get_session
from ..core.errors import AppError
from ..core.ratelimit import check_rate_limit
from ..core.security import decode_token
from ..models import User
from ..repositories import UserRepository


async def current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    session: AsyncSession = Depends(get_session),
) -> User:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise AppError(401, "unauthenticated", "Log in to continue")
    try:
        user_id = decode_token(authorization.split(" ", 1)[1], "access")
    except jwt.InvalidTokenError as e:
        raise AppError(401, "invalid_token", "Session expired — log in again") from e
    user = await UserRepository(session).by_id(user_id)
    if not user:
        raise AppError(401, "invalid_token", "User no longer exists")
    await check_rate_limit(request, f"user:{user.id}", get_settings().rate_limit_per_minute)
    return user


async def internal_only(x_internal_token: str | None = Header(default=None)) -> None:
    if x_internal_token != get_settings().internal_token:
        raise AppError(403, "forbidden", "internal endpoint")
