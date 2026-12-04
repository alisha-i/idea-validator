"""Allow-list, per-domain rate limits (Redis token windows shared by all replicas) and robots.txt."""

from __future__ import annotations

import asyncio
import os
import time
import urllib.robotparser
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import yaml
from pydantic import BaseModel, Field


def _repo_root(levels: int) -> Path:
    """Repo root when running from a checkout; "/" inside the slim images, where the Dockerfile copies config,
    rubrics and prompts to /config, /rubrics and /prompts (/app/src/main.py has too few parents — Day 3b crash)."""
    parents = Path(__file__).resolve().parents
    return parents[levels] if len(parents) > levels else Path("/")


class AuthCfg(BaseModel):
    header: str
    kind: str = "static"  # static | oauth_client_credentials
    env: str = ""  # static: env var holding the token
    format: str = "{token}"
    token_url: str = ""  # oauth_client_credentials
    client_id_env: str = ""
    client_secret_env: str = ""


class DomainCfg(BaseModel):
    rate_per_min: int = 30
    cache_ttl_s: int = 3600
    official_api: bool = False
    auth: AuthCfg | None = None
    methods: list[str] = Field(default_factory=lambda: ["GET"])


class ToolsConfig(BaseModel):
    user_agent: str
    max_bytes: int = 2_000_000
    timeout_s: float = 15
    max_wait_s: float = 20
    robots_ttl_s: int = 3600
    domains: dict[str, DomainCfg] = Field(default_factory=dict)

    def domain(self, url: str) -> tuple[str, DomainCfg | None]:
        host = (urlsplit(url).hostname or "").lower()
        return host, self.domains.get(host)

    def auth_header(self, cfg: DomainCfg, oauth_token: str = "") -> dict[str, str]:
        if not cfg.auth:
            return {}
        token = oauth_token if cfg.auth.kind == "oauth_client_credentials" else os.environ.get(cfg.auth.env, "")
        return {cfg.auth.header: cfg.auth.format.format(token=token)} if token else {}

    def has_credentials(self, cfg: DomainCfg) -> bool:
        if not cfg.auth:
            return False
        if cfg.auth.kind == "oauth_client_credentials":
            return bool(os.environ.get(cfg.auth.client_id_env) and os.environ.get(cfg.auth.client_secret_env))
        return bool(os.environ.get(cfg.auth.env))


class OAuthTokens:
    """App-only OAuth (client credentials). Tokens are cached until shortly before they expire."""

    def __init__(self, user_agent: str, transport: httpx.AsyncBaseTransport | None = None):
        self.ua, self.transport = user_agent, transport
        self._tokens: dict[str, tuple[str, float]] = {}

    async def get(self, auth: AuthCfg) -> str:
        cid, secret = os.environ.get(auth.client_id_env, ""), os.environ.get(auth.client_secret_env, "")
        if not (cid and secret):
            return ""
        tok = self._tokens.get(auth.token_url)
        if tok and tok[1] > time.time() + 60:
            return tok[0]
        async with httpx.AsyncClient(timeout=10, transport=self.transport, headers={"User-Agent": self.ua}) as c:
            r = await c.post(auth.token_url, data={"grant_type": "client_credentials"}, auth=(cid, secret))
        r.raise_for_status()
        body = r.json()
        self._tokens[auth.token_url] = (body["access_token"], time.time() + float(body.get("expires_in", 3600)))
        return body["access_token"]


DEFAULT = _repo_root(3) / "config" / "tools.yaml"


@lru_cache(maxsize=1)
def get_config() -> ToolsConfig:
    path = Path(os.environ.get("TOOLS_CONFIG", DEFAULT))
    return ToolsConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


class RateLimiter:
    """Sliding one-minute window per domain, stored in Redis so every M5 replica shares it."""

    def __init__(self, redis: Any):
        self.redis = redis

    async def try_acquire(self, host: str, per_min: int) -> bool:
        now = time.time()
        key = f"rl:tools:{host}"
        pipe = self.redis.pipeline()
        pipe.zremrangebyscore(key, 0, now - 60)
        pipe.zcard(key)
        _, count = await pipe.execute()
        if count >= per_min:
            return False
        await self.redis.zadd(key, {f"{now:.6f}": now})
        await self.redis.expire(key, 70)
        return True

    async def acquire(self, host: str, per_min: int, max_wait_s: float) -> bool:
        deadline = time.monotonic() + max_wait_s
        while True:
            if await self.try_acquire(host, per_min):
                return True
            if time.monotonic() >= deadline:
                return False
            await asyncio.sleep(min(1.0, max(0.05, 60 / max(per_min, 1) / 4)))


class RobotsCache:
    """robots.txt per host. 4xx → everything allowed (no rules); 5xx / network error → disallowed (be safe)."""

    def __init__(self, user_agent: str, ttl_s: int, transport: httpx.AsyncBaseTransport | None = None):
        self.ua, self.ttl, self.transport = user_agent, ttl_s, transport
        self._cache: dict[str, tuple[float, urllib.robotparser.RobotFileParser | None, bool]] = {}

    async def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        host = f"{parts.scheme}://{parts.netloc}"
        hit = self._cache.get(host)
        if not hit or time.time() - hit[0] > self.ttl:
            hit = (time.time(), *await self._load(host))
            self._cache[host] = hit
        _, parser, allow_all = hit
        if allow_all:
            return True
        if parser is None:
            return False
        return parser.can_fetch(self.ua, url)

    async def _load(self, host: str) -> tuple[urllib.robotparser.RobotFileParser | None, bool]:
        try:
            async with httpx.AsyncClient(timeout=8, transport=self.transport, headers={"User-Agent": self.ua}) as c:
                r = await c.get(f"{host}/robots.txt")
        except httpx.HTTPError:
            return None, False
        if 400 <= r.status_code < 500:
            return None, True
        if r.status_code >= 500:
            return None, False
        p = urllib.robotparser.RobotFileParser()
        p.parse(r.text.splitlines())
        return p, False
