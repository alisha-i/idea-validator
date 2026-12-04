"""M5 Tool Layer — POST /fetch. The only service with a route to the internet (NetworkPolicy).

Every request passes: allow-list → robots.txt → per-domain rate limit → cache → fetch (size + time limits,
credentials injected here) → sanitiser. Each refusal has its own status code and metric.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field
from redis.asyncio import Redis
from starlette.responses import Response

from .policy import OAuthTokens, RateLimiter, RobotsCache, get_config
from .sanitize import SanitizeReport, clean_json, clean_text

log = logging.getLogger("tools")
FETCHES = Counter("tools_fetch_total", "Fetches", ["domain", "outcome"])
BLOCKED = Counter("tools_blocked_total", "Refused fetches", ["reason"])
INJECTIONS = Counter("tools_injections_blocked_total", "Instruction-like text removed", ["domain", "flag"])
LAT = Histogram("tools_fetch_seconds", "Upstream latency", ["domain"])
ALLOWED_HEADERS = {"accept", "accept-language"}


class FetchIn(BaseModel):
    url: str = Field(max_length=2000, pattern=r"^https://")
    method: str = Field(default="GET", pattern="^(GET|POST)$")
    json_body: dict[str, Any] | None = Field(default=None, alias="json")  # POST only (e.g. GraphQL)
    params: dict[str, Any] = Field(default_factory=dict)
    headers: dict[str, str] = Field(default_factory=dict)
    source: str = Field(default="unknown", max_length=40)  # which scout asked (for metrics / traces)
    run_id: str | None = None
    bypass_cache: bool = False

    model_config = {"populate_by_name": True}


class FetchOut(BaseModel):
    ok: bool
    status: int
    url: str
    domain: str
    cached: bool
    content_type: str
    json_body: Any | None = Field(default=None, alias="json")
    text: str | None = None
    bytes: int
    elapsed_ms: float
    sanitized: dict[str, Any]

    model_config = {"populate_by_name": True}


@asynccontextmanager
async def lifespan(app: FastAPI):
    cfg = get_config()
    if not hasattr(app.state, "redis"):
        app.state.redis = Redis.from_url(os.environ.get("REDIS_URL", "redis://redis:6379/1"), decode_responses=True)
    if not hasattr(app.state, "transport"):
        app.state.transport = None  # real network
    app.state.limiter = RateLimiter(app.state.redis)
    app.state.robots = RobotsCache(cfg.user_agent, cfg.robots_ttl_s, app.state.transport)
    app.state.oauth = OAuthTokens(cfg.user_agent, app.state.transport)
    yield


app = FastAPI(title="M5 Tool Layer", version="1.0.0", lifespan=lifespan)


def _cache_key(method: str, url: str, params: dict[str, Any], body: dict[str, Any] | None) -> str:
    raw = method + url + "?" + json.dumps(params, sort_keys=True, default=str) + json.dumps(body, sort_keys=True, default=str)
    return "fetch:" + hashlib.sha256(raw.encode()).hexdigest()[:32]


@app.post("/fetch", response_model=FetchOut, response_model_by_alias=True)
async def fetch(body: FetchIn) -> dict[str, Any]:
    cfg = get_config()
    host, dcfg = cfg.domain(body.url)
    if dcfg is None:
        BLOCKED.labels("not_allowed").inc()
        raise HTTPException(403, f"domain '{host}' is not on the allow-list")
    if body.method not in dcfg.methods:
        BLOCKED.labels("method").inc()
        raise HTTPException(405, f"{body.method} is not allowed for {host}")
    # robots.txt governs crawling of PAGES; an official, documented API used with its own keys is governed by the
    # API terms instead (Day 3: oauth.reddit.com serves "Disallow: /" for crawlers, yet the OAuth API is the
    # sanctioned way in). Every non-API domain is still checked.
    if not dcfg.official_api and not await app.state.robots.allowed(body.url):
        BLOCKED.labels("robots").inc()
        raise HTTPException(451, f"robots.txt disallows {body.url}")
    if dcfg.auth and dcfg.auth.kind == "oauth_client_credentials" and not cfg.has_credentials(dcfg):
        BLOCKED.labels("no_credentials").inc()
        raise HTTPException(
            401, f"credentials missing for {host}: set {dcfg.auth.client_id_env} and {dcfg.auth.client_secret_env} in .env"
        )

    key = _cache_key(body.method, body.url, body.params, body.json_body)
    r = app.state.redis
    if not body.bypass_cache:
        hit = await r.get(key)
        if hit:
            FETCHES.labels(host, "cache_hit").inc()
            return json.loads(hit) | {"cached": True}

    if not await app.state.limiter.acquire(host, dcfg.rate_per_min, cfg.max_wait_s):
        BLOCKED.labels("rate_limited").inc()
        raise HTTPException(429, f"rate limit for {host} ({dcfg.rate_per_min}/min) reached")

    oauth_token = ""
    if dcfg.auth and dcfg.auth.kind == "oauth_client_credentials":
        try:
            oauth_token = await app.state.oauth.get(dcfg.auth)
        except httpx.HTTPError as e:
            raise HTTPException(502, f"could not obtain OAuth token for {host}") from e
    headers = {
        "User-Agent": cfg.user_agent,
        **{k: v for k, v in body.headers.items() if k.lower() in ALLOWED_HEADERS},
        **cfg.auth_header(dcfg, oauth_token),
    }
    t0 = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=cfg.timeout_s, transport=app.state.transport, follow_redirects=False) as c:
            async with c.stream(
                body.method, body.url, params=body.params, headers=headers, json=body.json_body if body.method == "POST" else None
            ) as resp:
                chunks, size = [], 0
                async for chunk in resp.aiter_bytes():
                    size += len(chunk)
                    if size > cfg.max_bytes:
                        BLOCKED.labels("too_large").inc()
                        raise HTTPException(413, f"response larger than {cfg.max_bytes} bytes")
                    chunks.append(chunk)
                raw = b"".join(chunks)
                status, ctype = resp.status_code, resp.headers.get("content-type", "")
    except httpx.HTTPError as e:
        FETCHES.labels(host, "error").inc()
        raise HTTPException(502, f"upstream error: {type(e).__name__}") from e
    elapsed = (time.perf_counter() - t0) * 1000
    LAT.labels(host).observe(elapsed / 1000)

    report = SanitizeReport()
    json_body, text = None, None
    if "json" in ctype:
        try:
            json_body = clean_json(json.loads(raw), report)
        except json.JSONDecodeError:
            text = clean_text(raw.decode("utf-8", "replace"), report)
    else:
        text = clean_text(raw.decode("utf-8", "replace"), report)
    for flag in report.flags:
        INJECTIONS.labels(host, flag).inc()

    out = {
        "ok": 200 <= status < 300,
        "status": status,
        "url": body.url,
        "domain": host,
        "cached": False,
        "content_type": ctype,
        "json": json_body,
        "text": text,
        "bytes": len(raw),
        "elapsed_ms": round(elapsed, 1),
        "sanitized": {"removed": report.removed, "flags": report.flags},
    }
    FETCHES.labels(host, "ok" if out["ok"] else f"http_{status}").inc()
    if out["ok"]:
        await r.set(key, json.dumps(out, default=str), ex=dcfg.cache_ttl_s)
    if report.removed:
        log.warning(json.dumps({"event": "injection_removed", "domain": host, "flags": report.flags, "run_id": body.run_id}))
    return out


@app.get("/allowlist")
async def allowlist() -> dict[str, Any]:
    cfg = get_config()
    return {
        h: {
            "rate_per_min": d.rate_per_min,
            "cache_ttl_s": d.cache_ttl_s,
            "official_api": d.official_api,
            "methods": d.methods,
            "authenticated": cfg.has_credentials(d),
        }
        for h, d in cfg.domains.items()
    }


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> dict[str, str]:
    await app.state.redis.ping()
    return {"status": "ready"}


@app.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
