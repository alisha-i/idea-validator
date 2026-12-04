"""Fixed-window rate limiting in Redis, per user (or per IP when anonymous)."""

import time

from fastapi import Request

from .config import get_settings
from .errors import AppError
from .redis import get_redis


async def check_rate_limit(request: Request, key: str, limit: int) -> None:
    window = int(time.time() // 60)
    rkey = f"rl:{key}:{window}"
    r = get_redis()
    count = await r.incr(rkey)
    if count == 1:
        await r.expire(rkey, 70)
    if count > limit:
        raise AppError(429, "rate_limited", f"Too many requests — limit is {limit} per minute")


def client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")


async def limit_auth(request: Request) -> None:
    await check_rate_limit(request, f"auth:{client_ip(request)}", get_settings().auth_rate_limit_per_minute)
