"""HTTP clients for internal services (timeouts + one retry on connection errors)."""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from .core.config import get_settings
from .core.errors import AppError


class OrchestratorClient:
    def __init__(self, base_url: str | None = None, transport: httpx.AsyncBaseTransport | None = None):
        self.base_url = base_url or get_settings().orchestrator_url
        self.transport = transport

    async def _post(self, path: str, json: dict[str, Any]) -> dict[str, Any]:
        last: Exception | None = None
        for attempt in range(2):
            try:
                async with httpx.AsyncClient(base_url=self.base_url, timeout=10.0, transport=self.transport) as c:
                    r = await c.post(path, json=json,
                                     headers={"X-Internal-Token": get_settings().internal_token})
                    r.raise_for_status()
                    return r.json()
            except httpx.HTTPStatusError as e:
                raise AppError(502, "orchestrator_error", f"orchestrator returned {e.response.status_code}") from e
            except httpx.TransportError as e:
                last = e
                await asyncio.sleep(0.3 * (attempt + 1))
        raise AppError(503, "orchestrator_unavailable", "orchestrator is not reachable") from last

    async def start_run(self, payload: dict[str, Any]) -> dict[str, Any]:
        return await self._post("/runs", payload)

    async def approve(self, run_id: str, approve: bool) -> dict[str, Any]:
        return await self._post(f"/runs/{run_id}/approve", {"approve": approve})

    async def answer(self, run_id: str, question_id: str, answer: str) -> dict[str, Any]:
        return await self._post(f"/runs/{run_id}/answer", {"question_id": question_id, "answer": answer})


_client: OrchestratorClient | None = None


def get_orchestrator() -> OrchestratorClient:
    global _client
    if _client is None:
        _client = OrchestratorClient()
    return _client


def set_orchestrator(client: OrchestratorClient | None) -> None:
    global _client
    _client = client


async def input_rail(text: str, kind: str, transport: httpx.AsyncBaseTransport | None = None) -> list[str]:
    """M12 input rail. Returns the reasons to reject (empty = allowed). If M12 is unreachable the request is allowed
    and the event is logged: availability wins here because M12 checks the same text again before any model sees it."""
    url = get_settings().critic_url
    if not url:
        return []
    try:
        async with httpx.AsyncClient(timeout=5.0, transport=transport or _rail_transport) as c:
            r = await c.post(f"{url}/rail", json={"text": text, "kind": kind})
        r.raise_for_status()
        body = r.json()
        return [] if body.get("allowed") else list(body.get("reasons", []))
    except httpx.HTTPError:
        import logging

        logging.getLogger("gateway").warning("input rail unreachable; request allowed")
        return []


_rail_transport: httpx.AsyncBaseTransport | None = None


def set_rail_transport(t: httpx.AsyncBaseTransport | None) -> None:
    global _rail_transport
    _rail_transport = t


_analyst_transport: httpx.AsyncBaseTransport | None = None


def set_analyst_transport(t: httpx.AsyncBaseTransport | None) -> None:
    global _analyst_transport
    _analyst_transport = t


async def analyst_get(path: str, params: dict[str, Any] | None = None) -> Any | None:
    """Read-only call to M7 (niches, trends, gaps). None = M7 not configured or unreachable (the UI says so)."""
    url = get_settings().analyst_url
    if not url:
        return None
    try:
        async with httpx.AsyncClient(timeout=8.0, transport=_analyst_transport) as c:
            r = await c.get(f"{url}{path}", params={k: v for k, v in (params or {}).items() if v is not None})
        if r.status_code == 404:
            raise AppError(404, "niche_not_found", "Niche not found")
        r.raise_for_status()
        return r.json()
    except httpx.HTTPError:
        import logging

        logging.getLogger("gateway").warning("analyst unreachable: %s", path)
        return None
