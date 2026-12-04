"""Live run events → Redis stream ``run:{run_id}:events`` (read by the gateway's SSE endpoint)."""

from __future__ import annotations

import json
import time
from typing import Any, Protocol


class EventSink(Protocol):
    async def emit(self, run_id: str, type_: str, data: dict[str, Any] | None = None, agent: str | None = None) -> None: ...


class RedisEventSink:
    def __init__(self, redis: Any):
        self.redis = redis

    async def emit(self, run_id: str, type_: str, data: dict[str, Any] | None = None, agent: str | None = None) -> None:
        key = f"run:{run_id}:events"
        await self.redis.xadd(
            key,
            {"type": type_, "agent": agent or "", "data": json.dumps(data or {}, default=str), "ts": str(time.time())},
            maxlen=2000,
        )
        await self.redis.expire(key, 7 * 24 * 3600)


class MemoryEventSink:
    """Test double — keeps events in a list."""

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    async def emit(self, run_id: str, type_: str, data: dict[str, Any] | None = None, agent: str | None = None) -> None:
        self.events.append({"run_id": run_id, "type": type_, "agent": agent, "data": data or {}})

    def types(self) -> list[str]:
        return [e["type"] for e in self.events]
