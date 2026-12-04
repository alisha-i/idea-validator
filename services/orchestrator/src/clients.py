"""Clients for the services the orchestrator coordinates, with timeouts and retries."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from .config import get_settings


class ServiceError(Exception):
    pass


async def post_json(
    url: str, payload: dict[str, Any], timeout: float, retries: int, transport: httpx.AsyncBaseTransport | None = None
) -> tuple[Any, int]:
    """POST with exponential back-off. Returns (json, retries_used). 4xx errors are not retried."""
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            async with httpx.AsyncClient(timeout=timeout, transport=transport) as c:
                r = await c.post(url, json=payload, headers={"X-Internal-Token": get_settings().internal_token})
            if 400 <= r.status_code < 500:
                raise ServiceError(f"{url} → {r.status_code}: {r.text[:200]}")
            r.raise_for_status()
            return r.json(), attempt
        except ServiceError:
            raise
        except (httpx.TransportError, httpx.HTTPStatusError) as e:
            last = e
            if attempt < retries:
                await asyncio.sleep(min(4.0, 0.25 * 2**attempt))
    raise ServiceError(f"{url} failed after {retries + 1} attempts: {last}")


class Services:
    """All downstream calls go through here so tests can swap in fakes."""

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self.s = get_settings()
        self.transport = transport

    async def score(self, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
        return await post_json(f"{self.s.scorer_url}/score", payload, self.s.scorer_timeout_s, self.s.max_retries, self.transport)

    async def verdict(self, payload: dict[str, Any]) -> dict[str, Any]:
        out, _ = await post_json(
            f"{self.s.verdict_url}/verdict", payload, self.s.call_timeout_s, self.s.max_retries, self.transport
        )
        return out

    async def search(self, payload: dict[str, Any]) -> list[dict[str, Any]] | None:
        if not self.s.kb_url:
            return None
        out, _ = await post_json(f"{self.s.kb_url}/search", payload, self.s.call_timeout_s, self.s.max_retries, self.transport)
        return out.get("results", out) if isinstance(out, dict) else out

    async def scout(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        """M4 deep search: fetch new records for this query (through M5) and ingest them into M6 right away."""
        if not self.s.scouts_url:
            return None
        out, _ = await post_json(f"{self.s.scouts_url}/scout", payload, 240.0, 0, self.transport)
        return out

    # ---- M9 validators
    @property
    def has_validators(self) -> bool:
        return bool(self.s.validators_url)

    async def score_all(self, payload: dict[str, Any]) -> dict[str, Any]:
        out, _ = await post_json(f"{self.s.validators_url}/score", payload, 120.0, 1, self.transport)
        return out

    # ---- M7 analyst + M8 ideation
    @property
    def has_agents(self) -> bool:
        return bool(self.s.analyst_url and self.s.ideation_url and self.s.kb_url)

    async def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        async with httpx.AsyncClient(timeout=self.s.call_timeout_s, transport=self.transport) as c:
            r = await c.get(url, params=params)
        r.raise_for_status()
        return r.json()

    async def niches(self, interests: list[str]) -> list[dict[str, Any]]:
        return await self.get_json(f"{self.s.analyst_url}/niches", {"interests": ",".join(interests), "limit": 30})

    async def niche(self, niche_id: str) -> dict[str, Any]:
        return await self.get_json(f"{self.s.analyst_url}/niches/{niche_id}")

    async def match_niches(self, text: str, k: int = 3) -> list[dict[str, Any]]:
        if not self.s.analyst_url:
            return []
        out, _ = await post_json(f"{self.s.analyst_url}/match", {"text": text, "k": k}, self.s.call_timeout_s, 1, self.transport)
        return out

    async def agent(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        out, _ = await post_json(f"{self.s.ideation_url}{path}", payload, 120.0, 1, self.transport)
        return out

    async def check(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        if not self.s.critic_url:
            return None
        out, _ = await post_json(f"{self.s.critic_url}/check", payload, self.s.call_timeout_s, self.s.max_retries, self.transport)
        return out

    async def callback(self, url: str, payload: dict[str, Any]) -> None:
        await post_json(url, payload, self.s.call_timeout_s, self.s.max_retries, self.transport)
